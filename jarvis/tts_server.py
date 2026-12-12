"""Kokoro voice server. Runs under venv-tts (Python 3.12), driven over stdin/stdout.

Protocol (one JSON object per line):
  in : {"cmd": "say", "id": 3, "text": "..."}     speak text (sentence-pipelined)
  in : {"cmd": "stop"}                            abort current speech now
  out: {"ev": "ready", "voice": "...", "sr": 24000}
  out: {"ev": "start", "id": 3}                   first audio is playing
  out: {"ev": "done", "id": 3}                    finished (or stopped)
  out: {"ev": "error", "text": "..."}
Exits when stdin closes, so the parent dying (os._exit) takes it down too.
"""
import json
import os
import queue
import re
import sys
import threading
import time

os.environ.setdefault("ONNX_PROVIDER", "CPUExecutionProvider")

import numpy as np  # noqa: E402
import sounddevice as sd  # noqa: E402
from kokoro_onnx import Kokoro  # noqa: E402

_OUT_LOCK = threading.Lock()


def emit(**obj):
    with _OUT_LOCK:
        try:
            sys.stdout.write(json.dumps(obj) + "\n")
            sys.stdout.flush()
        except BrokenPipeError:
            # The parent closed its side of the protocol. No further audio is useful.
            os._exit(0)


def _split(text: str):
    """Short first chunk so speech starts fast; then full sentences."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    parts = re.split(r"(?<=[.!?;:])\s+(?=\S)", text)
    # A long opening sentence delays the first sound: break it at a clause boundary.
    if parts and len(parts[0]) > 70:
        m = re.search(r"^(.{25,70}?[,;:—])\s+(.+)$", parts[0])
        if m:
            parts[0:1] = [m.group(1), m.group(2)]
    out, buf = [], ""
    for p in parts:
        if not buf:
            buf = p
        elif len(buf) < 60 and out:  # keep the very first chunk short
            buf = f"{buf} {p}"
        else:
            out.append(buf)
            buf = p
    if buf:
        out.append(buf)
    return out


class Player:
    """Serial playback queue. Items carry a generation; stop() bumps it so stale audio is dropped."""

    def __init__(self, sr: int, device=None):
        self.sr = sr
        self.device = device
        self.q: "queue.Queue" = queue.Queue()
        self.gen = 0
        self.playing = False
        self.stream = self._open_stream()
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()

    def _open_stream(self):
        stream = sd.OutputStream(device=self.device, samplerate=self.sr, channels=1,
                                 dtype="float32", blocksize=1024)
        try:
            stream.start()
        except sd.PortAudioError:
            stream.close()
            raise
        return stream

    def _discard_stream(self):
        stream, self.stream = self.stream, None
        if stream is not None:
            try:
                stream.close()
            except sd.PortAudioError:
                pass

    def _play(self, samples, gen):
        self.playing = True
        try:
            if self.stream is None:
                self.stream = self._open_stream()
            elif not self.stream.active:
                self.stream.start()
            for i in range(0, len(samples), 2048):
                if gen != self.gen:
                    break
                self.stream.write(samples[i:i + 2048])
        finally:
            self.playing = False

    def _loop(self):
        failed_generation = None
        while True:
            kind, gen, payload = self.q.get()
            if gen != self.gen:
                continue
            if kind == "audio":
                if gen == failed_generation:
                    continue
                samples, job_id = payload
                try:
                    self._play(samples, gen)
                except sd.PortAudioError:
                    if gen == self.gen:
                        self._discard_stream()
                        failed_generation = gen
                        emit(ev="chunk_failed", id=job_id)
            elif kind == "done":
                if self.device is not None and self.stream is not None and gen != failed_generation:
                    try:
                        self.stream.stop()  # Wait for queued samples before hanging up.
                    except sd.PortAudioError:
                        self._discard_stream()
                        emit(ev="chunk_failed", id=payload)
                emit(ev="done", id=payload)

    def stop(self):
        self.gen += 1
        try:
            while True:
                self.q.get_nowait()
        except queue.Empty:
            pass
        stream = self.stream
        if self.playing and stream is not None:
            try:
                stream.abort()
            except sd.PortAudioError:
                pass


def _voice(kokoro, spec: str):
    """A voice name, or a blend like 'bm_george*0.64+bm_daniel*0.36'."""
    spec = (spec or "bm_george").strip()
    if "*" not in spec and "+" not in spec:
        return spec
    mixed = None
    weight = 0.0
    for part in spec.split("+"):
        name, _, raw = part.partition("*")
        name = name.strip()
        w = float(raw) if raw else 1.0
        style = np.asarray(kokoro.get_voice_style(name), dtype=np.float32)
        mixed = style * w if mixed is None else mixed + style * w
        weight += w
    if mixed is None or weight <= 0:
        return "bm_george"
    return mixed / np.float32(weight)


def _deepen(pcm, semitones: float):
    """Lower the pitch by stretching playback. Negative semitones go deeper."""
    if not semitones or len(pcm) < 8:
        return pcm
    ratio = 2 ** (-semitones / 12.0)
    if abs(ratio - 1.0) < 0.01:
        return pcm
    src = np.arange(len(pcm), dtype=np.float32)
    dst = np.linspace(0, len(pcm) - 1, int(len(pcm) * ratio), dtype=np.float32)
    return np.interp(dst, src, pcm).astype(np.float32)


def main():
    model = sys.argv[1]
    voices = sys.argv[2]
    voice_spec = sys.argv[3] if len(sys.argv) > 3 else "bm_daniel"
    speed = float(sys.argv[4]) if len(sys.argv) > 4 else 1.0
    lang = sys.argv[5] if len(sys.argv) > 5 else "en-gb"
    semitones = float(os.environ.get("JARVIS_PITCH", "0"))
    try:
        kokoro = Kokoro(model, voices)
    except Exception as e:
        emit(ev="error", text=f"kokoro failed to load: {e}")
        return
    try:
        voice = _voice(kokoro, voice_spec)
    except Exception as e:
        emit(ev="error", text=f"kokoro voice '{voice_spec}' failed: {e}")
        return
    sr = 24000
    for attempt in range(3):
        try:
            player = Player(sr, sys.argv[6] if len(sys.argv) > 6 else None)
            break
        except sd.PortAudioError as error:
            if attempt == 2:
                emit(ev="error", text=f"could not open Kokoro output: {error}")
                return
            time.sleep(0.25 * (attempt + 1))
    try:  # first inference is slow; take the hit now, not on the first reply
        kokoro.create(
            "Ready.", voice=voice, speed=speed, lang=lang,
            sentence_pause=0.2, clause_pause=0.1,
        )
    except Exception as e:
        emit(ev="error", text=f"kokoro voice '{voice_spec}' failed: {e}")
        return
    emit(ev="ready", voice=voice_spec, sr=sr)

    current = {"id": None}

    def synth(job_id, text: str, gen: int):
        started = False
        for chunk in _split(text):
            if player.gen != gen:
                return
            try:
                samples, _ = kokoro.create(
                    chunk, voice=voice, speed=speed, lang=lang,
                    sentence_pause=0.2, clause_pause=0.1,
                )
            except Exception:
                emit(ev="chunk_failed", id=job_id)
                break
            if player.gen != gen:
                return
            if not started:
                started = True
                emit(ev="start", id=job_id)
            pcm = _deepen(np.asarray(samples, dtype=np.float32), semitones)
            # tiny tail so sentences do not butt against each other
            pcm = np.concatenate([pcm, np.zeros(int(sr * 0.08), dtype=np.float32)])
            player.q.put(("audio", gen, (pcm, job_id)))
        if player.gen == gen:
            player.q.put(("done", gen, job_id))

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        cmd = msg.get("cmd")
        if cmd == "stop":
            player.stop()
            jid, current["id"] = current["id"], None
            if jid is not None:
                emit(ev="done", id=jid)
        elif cmd == "say":
            player.stop()
            current["id"] = msg.get("id")
            threading.Thread(
                target=synth, args=(msg.get("id"), msg.get("text") or "", player.gen), daemon=True
            ).start()
        elif cmd == "quit":
            break


if __name__ == "__main__":
    main()
    # This disposable worker owns daemon threads in native synthesis and audio
    # calls. Its protocol writes are flushed by emit(). On quit or stdin EOF,
    # let macOS reclaim the process before Python tears down their CFFI modules.
    os._exit(0)
