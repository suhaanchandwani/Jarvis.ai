import collections
import ctypes as ct
import queue
import re
import threading
import time
from pathlib import Path
import numpy as np
import sounddevice as sd
from . import config

_VIRTUAL_INPUT = re.compile(
    r"teams|zoom|blackhole|loopback|aggregate|soundflower|virtual|cable",
    re.I,
)


def microphone_authorization():
    """AVFoundation status for this process, without requesting access."""
    try:
        objc = ct.CDLL("/usr/lib/libobjc.A.dylib")
        av = ct.CDLL("/System/Library/Frameworks/AVFoundation.framework/AVFoundation")
        objc.objc_getClass.argtypes = objc.sel_registerName.argtypes = [ct.c_char_p]
        objc.objc_getClass.restype = objc.sel_registerName.restype = ct.c_void_p
        status = ct.CFUNCTYPE(ct.c_long, ct.c_void_p, ct.c_void_p, ct.c_void_p)(
            ("objc_msgSend", objc)
        )
        return status(
            objc.objc_getClass(b"AVCaptureDevice"),
            objc.sel_registerName(b"authorizationStatusForMediaType:"),
            ct.c_void_p.in_dll(av, "AVMediaTypeAudio"),
        )
    except (OSError, ValueError, AttributeError):
        return None


_MIC_PREFERENCE = Path.home() / "Library/Application Support/Jarvis/microphone"


def input_devices():
    """Return eligible inputs in automatic selection order."""
    try:
        devices = list(sd.query_devices())
        preferred = sd.default.device[0]
    except sd.PortAudioError:
        return {}
    real = {}
    for index, device in enumerate(devices):
        name = device.get("name") or ""
        if device.get("max_input_channels", 0) and name and not _VIRTUAL_INPUT.search(name):
            real[index] = name
    return dict(sorted(real.items(), key=lambda item: item[0] != preferred))


class Mic:
    """Callback-based mic so Ctrl+C is not stuck inside PortAudio."""

    def __init__(self, stop_event=None):
        self.stop = stop_event if stop_event is not None else threading.Event()
        self._q = queue.Queue(maxsize=64)
        self._pre = collections.deque(maxlen=24)  # ~1.9s before the command
        self.stream = None
        self._paused = False
        self.device_name = ""
        self.missing = False
        self._last_frame = 0.0
        try:
            self.preferred = _MIC_PREFERENCE.read_text().strip()
        except OSError:
            self.preferred = ""

    def select(self, name):
        previous = self.preferred
        self.preferred = name
        try:
            self.start(require_preferred=bool(name))
        except (RuntimeError, OSError, sd.PortAudioError) as exc:
            self.preferred = previous
            if not self.active:
                try:
                    self.start()
                except (RuntimeError, OSError, sd.PortAudioError):
                    raise RuntimeError("The selected microphone failed and no input could be restored") from exc
            raise RuntimeError(str(exc)) from exc
        _MIC_PREFERENCE.parent.mkdir(parents=True, exist_ok=True)
        temporary = _MIC_PREFERENCE.with_suffix(".tmp")
        temporary.write_text(name)
        temporary.replace(_MIC_PREFERENCE)

    def _callback(self, indata, frames, time_info, status):
        if self.stop.is_set() or self._paused:
            return
        self._last_frame = time.monotonic()
        chunk = indata[:, 0].copy()
        self._pre.append(chunk)
        try:
            self._q.put_nowait(chunk)
        except queue.Full:
            try:
                self._q.get_nowait()
            except queue.Empty:
                pass
            try:
                self._q.put_nowait(chunk)
            except queue.Full:
                pass

    def start(self, *, allow_prompt=False, require_preferred=False):
        authorized = microphone_authorization()
        if authorized != 3 and not (allow_prompt and authorized == 0):
            raise RuntimeError("microphone permission is off")
        devices = input_devices()
        if not devices:
            self.missing = True
            raise RuntimeError("no physical input was found in macOS Sound settings")
        self.missing = False
        ordered = sorted(devices, key=lambda index: devices[index] != self.preferred)
        if require_preferred:
            ordered = [index for index in ordered if devices[index] == self.preferred]
            if len(ordered) != 1:
                raise RuntimeError("the selected microphone is not uniquely available")
        previous_stream = self.stream
        self.stream = None
        self._close_for_retry(previous_stream)
        self.flush()
        self._pre.clear()
        last = None
        for device in ordered:
            stream = None
            self._last_frame = 0.0
            try:
                stream = sd.InputStream(
                    device=device,
                    samplerate=config.SAMPLE_RATE, channels=1, dtype="int16",
                    blocksize=config.CHUNK, callback=self._callback)
                stream.start()
                deadline = time.monotonic() + 1.5
                while not self._last_frame and not self.stop.is_set() and time.monotonic() < deadline:
                    time.sleep(0.025)
                if not self._last_frame:
                    raise RuntimeError("the microphone opened but supplied no audio frames")
            except (sd.PortAudioError, OSError, RuntimeError) as error:
                last = error
                self._close_for_retry(stream)
                continue
            self.device_name = devices[device]
            self.stream = stream
            return
        raise last

    @staticmethod
    def _close_for_retry(stream):
        if stream is None:
            return
        try:
            stream.close()
        except (OSError, sd.PortAudioError):
            # CoreAudio can invalidate the stream before PortAudio closes it.
            # Keep trying the other inputs when the old handle is already dead.
            pass

    @property
    def active(self):
        try:
            return self.stream is not None and self.stream.active and time.monotonic() - self._last_frame < 2.5
        except sd.PortAudioError:
            return False

    def close(self):
        self.stop.set()
        if self.stream is not None:
            try:
                self.stream.abort()
            except Exception:
                try:
                    self.stream.stop()
                except Exception:
                    pass
            try:
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        try:
            sd.stop()
        except Exception:
            pass

    def pause(self):
        """Fully drop the audio device so macOS `say` can use it."""
        self._paused = True
        self.flush()
        stream = self.stream
        self.stream = None
        if stream is not None:
            try:
                stream.abort()
            except Exception:
                try:
                    stream.stop()
                except Exception:
                    pass
            try:
                stream.close()
            except Exception:
                pass
        try:
            sd.stop()
        except Exception:
            pass
        time.sleep(0.08)

    def resume(self):
        self.flush()
        self._paused = False
        if self.stop.is_set() or self.missing:
            return
        try:
            self.start()
        except Exception as e:
            print(f"Mic did not come back ({e}); typed commands still work.")

    def flush(self):
        while True:
            try:
                self._q.get_nowait()
            except queue.Empty:
                break

    def read_chunk(self, timeout=0.25):
        if self.stop.is_set():
            return None
        try:
            return self._q.get(timeout=timeout)
        except queue.Empty:
            return None

    def record_utterance(self, preroll=None, on_level=None, cancel=None, *, followup=False) -> np.ndarray:
        frames = list(preroll or [])
        started, silent = False, 0.0
        last_frame_at = time.monotonic()
        t0 = time.monotonic()
        first_speech_timeout = config.FOLLOWUP_REPLY_TIMEOUT if followup else config.WAKE_REPLY_TIMEOUT
        chunk_s = config.CHUNK / config.SAMPLE_RATE
        min_listen = config.MIN_LISTEN_SECONDS
        noise_samples = []
        while time.monotonic() - t0 < config.MAX_RECORD_SECONDS and not self.stop.is_set():
            if cancel is not None and cancel.is_set():
                return np.zeros(0, dtype=np.int16)
            if not started and time.monotonic() - t0 >= first_speech_timeout:
                break
            data = self.read_chunk(0.25)
            if data is None:
                if time.monotonic() - last_frame_at >= config.SILENCE_SECONDS:
                    break
                continue
            last_frame_at = time.monotonic()
            frames.append(data)
            rms = float(np.sqrt(np.mean(data.astype(np.float32) ** 2)))
            if on_level is not None:
                on_level(_level(rms))
            # Speech immediately after the wake phrase is not ambient noise.
            if not started and rms < config.SILENCE_RMS and len(noise_samples) < 8:
                noise_samples.append(rms)
            noise = float(np.median(noise_samples)) if noise_samples else 60.0
            threshold = max(config.SILENCE_RMS, noise * 1.8)
            if rms >= threshold:
                started, silent = True, 0.0
            elif started:
                silent += chunk_s
                if time.monotonic() - t0 >= min_listen and silent >= config.SILENCE_SECONDS:
                    break
        if not frames or (followup and not started):
            return np.zeros(0, dtype=np.int16)
        return _trim_and_pad(np.concatenate(frames), threshold=config.SILENCE_RMS)

    def record_while(self, held, on_level=None, max_seconds=20.0) -> np.ndarray:
        """Push-to-talk: record while `held` (threading.Event) stays set."""
        frames = []
        t0 = time.time()
        # Grab a touch of preroll so the first syllable is not clipped.
        frames.extend(list(self._pre)[-2:])
        self._pre.clear()
        while time.time() - t0 < max_seconds and not self.stop.is_set():
            data = self.read_chunk(0.1)
            if data is None:
                if not held.is_set():
                    break
                continue
            frames.append(data)
            if on_level is not None:
                rms = float(np.sqrt(np.mean(data.astype(np.float32) ** 2)))
                on_level(_level(rms))
            if not held.is_set():
                # release: drain whatever is already buffered (~100ms) then stop
                tail = time.time() + 0.12
                while time.time() < tail:
                    d = self.read_chunk(0.05)
                    if d is not None:
                        frames.append(d)
                break
        if not frames:
            return np.zeros(0, dtype=np.int16)
        return _trim_and_pad(np.concatenate(frames), threshold=max(config.SILENCE_RMS, 150))


def _level(rms: float) -> float:
    """Map int16 RMS to a 0..1 meter that looks alive at speech volume."""
    if rms <= 60:
        return 0.0
    return float(min(1.0, (np.log10(rms) - 1.78) / 1.7))


def _trim_and_pad(audio: np.ndarray, threshold: float) -> np.ndarray:
    if audio.size == 0:
        return audio
    frame = config.CHUNK
    rms = []
    for i in range(0, len(audio), frame):
        sl = audio[i:i + frame].astype(np.float32)
        rms.append(float(np.sqrt(np.mean(sl ** 2))))
    loud = [i for i, v in enumerate(rms) if v > threshold]
    if not loud:
        return audio.astype(np.int16)
    pad = int(config.SPEECH_PAD_SECONDS / (frame / config.SAMPLE_RATE))
    start = max(0, loud[0] - pad) * frame
    end = min(len(rms), loud[-1] + 1 + pad) * frame
    clipped = audio[start:end]
    peak = np.max(np.abs(clipped.astype(np.float32)))
    if peak > 50:
        scaled = clipped.astype(np.float32) * min(0.85 * 32767.0 / peak, 4.0)
        clipped = np.clip(scaled, -32767, 32767).astype(np.int16)
    return clipped
