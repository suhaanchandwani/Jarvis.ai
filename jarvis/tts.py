"""Text to speech. Kokoro neural voice (via venv-tts server) with `say` as the fallback."""
from contextlib import contextmanager
import json
import os
import re
import subprocess
import sys
import threading
import time
from . import config

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TTS_PY = os.path.join(_ROOT, "venv-tts", "bin", "python")
_BUNDLED_TTS_PY = os.path.join(_ROOT, "runtime-venv", "bin", "Jarvis Voice")
_SERVER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tts_server.py")
_MODELS = os.path.join(_ROOT, "models")


def _run(cmd, stop_event=None):
    env = os.environ.copy()
    env["MallocStackLogging"] = "0"
    env["MallocNanoZone"] = "0"
    p = subprocess.Popen(
        cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env=env, start_new_session=True, close_fds=True,
    )
    while p.poll() is None:
        if stop_event is not None and stop_event.is_set():
            p.terminate()
            try:
                p.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                p.kill()
            return
        time.sleep(0.04)


def clean_text(text: str) -> str:
    """Human-readable, speakable text: no markdown, links, URLs, or system noise."""
    t = (text or "").strip()
    t = "\n".join(
        ln for ln in t.splitlines()
        if "MallocStackLogging" not in ln and "no_footprint" not in ln
    )
    t = re.sub(r"<think>.*?</think>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<think>.*", " ", t, flags=re.S | re.I)
    t = re.sub(r"\[\[.*?\]\]", "", t)
    t = re.sub(r"\s*State:\s*\w+\.?", "", t, flags=re.I)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)          # [text](url) -> text
    t = re.sub(r"https?://\S+|www\.\S+", "", t)             # bare URLs
    t = re.sub(r"[*_`#>]+", "", t)                          # markdown remnants
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"\(\s*\)", "", t)
    return re.sub(r"\s+", " ", t).strip()


_clean = clean_text


class _Kokoro:
    """Keeps one tts_server.py process alive and talks JSON lines to it."""

    def __init__(self, output_device=None):
        self.output_device = output_device
        self.python = _BUNDLED_TTS_PY if os.path.isfile(_BUNDLED_TTS_PY) else _TTS_PY
        self.proc = None
        self.ready = threading.Event()
        self.failed = False
        self._lock = threading.Lock()
        self._next_id = 0
        self._events = {}  # id -> {"start": Event, "done": Event}
        self.voice = getattr(config, "KOKORO_VOICE", "bm_fable")

    def available(self) -> bool:
        return (
            os.path.isfile(self.python)
            and os.path.isfile(os.path.join(_MODELS, getattr(config, "KOKORO_MODEL", "kokoro-v1.0.onnx")))
            and os.path.isfile(os.path.join(_MODELS, getattr(config, "KOKORO_VOICES", "voices-v1.0.bin")))
        )

    def start(self):
        if self.proc is not None or self.failed:
            return
        env = os.environ.copy()
        env["MallocStackLogging"] = "0"
        env["MallocNanoZone"] = "0"
        env["PYTHONUNBUFFERED"] = "1"
        cmd = [
            self.python, _SERVER,
            os.path.join(_MODELS, getattr(config, "KOKORO_MODEL", "kokoro-v1.0.onnx")),
            os.path.join(_MODELS, getattr(config, "KOKORO_VOICES", "voices-v1.0.bin")),
            self.voice,
            str(getattr(config, "KOKORO_SPEED", 1.0)),
            getattr(config, "KOKORO_LANG", "en-gb"),
        ]
        if self.output_device is not None:
            cmd.append(self.output_device)
        env["JARVIS_PITCH"] = str(getattr(config, "KOKORO_PITCH_SEMITONES", 0))
        try:
            self.proc = subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=None, env=env, text=True, bufsize=1, close_fds=True,
            )
        except OSError as error:
            print(f"Kokoro could not start: {error}", file=sys.stderr)
            self.failed = True
            return
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        try:
            for line in self.proc.stdout:
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                ev = msg.get("ev")
                if ev == "ready":
                    self.ready.set()
                    if self.output_device is None:
                        print(f"Voice: Kokoro ready ({self.voice}).", flush=True)
                elif ev in ("start", "done", "chunk_failed"):
                    slot = self._events.get(msg.get("id"))
                    if slot:
                        slot[ev].set()
                elif ev == "error":
                    print(f"Voice: {msg.get('text')}", file=sys.stderr)
                    if not self.ready.is_set():
                        self.failed = True
                        self.ready.set()
        finally:
            self.proc.wait()
            self.failed = True
            self.ready.set()
            for slot in list(self._events.values()):
                slot["done"].set()

    def _send(self, obj) -> bool:
        with self._lock:
            try:
                self.proc.stdin.write(json.dumps(obj) + "\n")
                self.proc.stdin.flush()
                return True
            except Exception:
                self.failed = True
                return False

    def say(self, text: str, stop_event=None, on_start=None, warm_wait=4.0, *, should_stop=None) -> bool:
        """Blocks until spoken. Returns False if Kokoro could not be used (caller falls back)."""
        if self.failed:
            return False
        if not self.ready.wait(warm_wait) or self.failed:
            return False
        with self._lock:
            self._next_id += 1
            jid = self._next_id
            self._events[jid] = {kind: threading.Event() for kind in ("start", "done", "chunk_failed")}
        slot = self._events[jid]
        if not self._send({"cmd": "say", "id": jid, "text": text}):
            self._events.pop(jid, None)
            return False
        started = False
        # A blocked CoreAudio write can leave the worker alive without a
        # completion event. Bound the wait and allow the next reply to restart it.
        deadline = time.monotonic() + max(10.0, 6.0 + len(text) / 9.0)
        try:
            while not slot["done"].wait(0.04):
                if time.monotonic() >= deadline:
                    print("Voice: Kokoro playback timed out.", file=sys.stderr)
                    self.failed = True
                    if self.proc is not None:
                        try:
                            self.proc.kill()
                        except ProcessLookupError:
                            pass
                    return False
                if not started and slot["start"].is_set():
                    started = True
                    if on_start:
                        on_start()
                if should_stop is not None and should_stop():
                    self._send({"cmd": "stop"})
                    slot["done"].wait(0.5)
                    return False
                if stop_event is not None and stop_event.is_set():
                    self._send({"cmd": "stop"})
                    slot["done"].wait(0.5)
                    break
                if self.failed:
                    return False
            if not started and on_start and slot["start"].is_set():
                on_start()
        finally:
            self._events.pop(jid, None)
        return slot["start"].is_set() and not (slot["chunk_failed"].is_set() or self.failed)

    def stop(self):
        if self.proc is not None and not self.failed:
            self._send({"cmd": "stop"})

    def close(self):
        if self.proc is None:
            return
        if self.proc.poll() is None:
            self._send({"cmd": "quit"})
        try:
            self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()


@contextmanager
def kokoro_output(device):
    """Keep call audio on its own stream and close it when the alert ends."""
    voice = _Kokoro(output_device=device)
    if voice.available():
        voice.start()
    if voice.proc is None:
        voice.failed = True
        voice.ready.set()
    try:
        yield voice
    finally:
        voice.close()


class Speaker:
    def __init__(self):
        self.fallback = getattr(config, "TTS_FALLBACK_VOICE", "Daniel")
        self.kokoro = _Kokoro()
        self.use_kokoro = getattr(config, "TTS_USE_KOKORO", True)
        self._interrupt = threading.Event()
        self._speech_lock = threading.Lock()
        self._last_spoken = None
        if self.use_kokoro and self.kokoro.available():
            self.kokoro.start()
            print(f"Voice: Kokoro {self.kokoro.voice} (neural, local) — warming up")
        else:
            self.kokoro.failed = True
            if self.use_kokoro:
                print("Voice: Kokoro files missing. Run setup_voice.sh to restore speech.")
            else:
                print(f"Voice: {self.fallback} (macOS say).")

    @property
    def backend(self) -> str:
        if self.use_kokoro and not self.kokoro.failed:
            return f"kokoro:{self.kokoro.voice}"
        return f"say:{self.fallback}"

    def interrupt(self):
        """Stop talking right now (Esc in the overlay, or a new command)."""
        self._interrupt.set()
        self.kokoro.stop()

    def _say(self, spoken: str, stop_event):
        _run(
            ["say", "-v", self.fallback, "-r", str(int(getattr(config, "TTS_RATE", 220))), spoken],
            stop_event,
        )

    def _speak_kokoro(self, text, stop_event=None, on_start=None):
        with self._speech_lock:
            if stop_event is not None and stop_event.is_set():
                return False
            if self.kokoro.failed:
                if self.kokoro.available() and (self.kokoro.proc is None or self.kokoro.proc.poll() is not None):
                    self.kokoro = _Kokoro()
                    self.kokoro.start()
            elif self.kokoro.proc is None:
                self.kokoro.start()
            try:
                return self.kokoro.say(text, stop_event, on_start=on_start, warm_wait=15)
            finally:
                self._last_spoken = time.monotonic()

    def release_idle(self):
        if not self._speech_lock.acquire(blocking=False):
            return
        try:
            if (self._last_spoken is None
                    or time.monotonic() - self._last_spoken < config.KOKORO_IDLE_SECONDS):
                return
            self.kokoro.close()
            if self.use_kokoro and self.kokoro.available():
                self.kokoro = _Kokoro()
            self._last_spoken = None
        finally:
            self._speech_lock.release()

    def announce(self, line: str):
        """Speak lifecycle phrases in the configured voice, allowing for a cold start."""
        print(f"Jarvis: {line}", flush=True)
        if self.use_kokoro:
            if not self._speak_kokoro(line):
                print("Kokoro unavailable for the Jarvis announcement.", flush=True)
        else:
            self._say(line, None)

    def speak(self, text: str, stop_event=None, on_start=None):
        spoken = _clean(text)
        if not spoken:
            return
        self._interrupt.clear()
        combined = _Either(stop_event, self._interrupt)
        if self.use_kokoro:
            if not self._speak_kokoro(spoken, combined, on_start) and not combined.is_set():
                print("Voice: Kokoro could not speak this reply.", flush=True)
        else:
            if on_start:
                on_start()
            self._say(spoken, combined)


class _Either:
    """Looks like a threading.Event; set if either underlying event is set."""

    def __init__(self, *events):
        self._events = [e for e in events if e is not None]

    def is_set(self) -> bool:
        return any(e.is_set() for e in self._events)
