import collections
import ctypes as ct
import queue
import re
import threading
import time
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


def input_devices():
    """Try the system input first, followed by other physical inputs."""
    try:
        devices = list(sd.query_devices())
    except Exception:
        return []
    real = []
    for index, device in enumerate(devices):
        if device.get("max_input_channels", 0) < 1:
            continue
        if _VIRTUAL_INPUT.search(device.get("name") or ""):
            continue
        real.append(index)
    preferred = sd.default.device[0]
    return sorted(real, key=lambda index: index != preferred)


class Mic:
    """Callback-based mic so Ctrl+C is not stuck inside PortAudio."""

    def __init__(self, stop_event=None):
        self.stop = stop_event if stop_event is not None else threading.Event()
        self._q = queue.Queue(maxsize=64)
        self._pre = collections.deque(maxlen=24)  # ~1.9s before the command
        self.stream = None
        self._paused = False
        self.missing = False
        self._last_frame = 0.0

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

    def start(self, *, allow_prompt=False):
        authorized = microphone_authorization()
        if authorized != 3 and not (allow_prompt and authorized == 0):
            raise RuntimeError("microphone permission is off")
        devices = input_devices()
        if not devices:
            self.missing = True
            raise RuntimeError("no physical input was found in macOS Sound settings")
        self.missing = False
        if self.stream is not None:
            self.stream.close()
            self.stream = None
        last = None
        for device in devices:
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
            except (sd.PortAudioError, RuntimeError) as error:
                last = error
                if stream is not None:
                    stream.close()
                continue
            self.stream = stream
            return
        raise last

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

    def take_preroll(self):
        chunks = list(self._pre)
        self._pre.clear()
        return chunks

    def record_utterance(self, preroll=None, on_level=None, cancel=None, *, followup=False) -> np.ndarray:
        frames = list(preroll or [])
        # Preroll is the wake-word tail — do not treat it as the command already started.
        started, silent = False, 0.0
        t0 = time.time()
        chunk_s = config.CHUNK / config.SAMPLE_RATE
        min_listen = getattr(config, "MIN_LISTEN_SECONDS", 2.4)
        noise_samples = []
        while time.time() - t0 < config.MAX_RECORD_SECONDS and not self.stop.is_set():
            if cancel is not None and cancel.is_set():
                return np.zeros(0, dtype=np.int16)
            data = self.read_chunk(0.25)
            if followup and not started and time.time() - t0 >= config.NO_SPEECH_TIMEOUT:
                break
            if data is None:
                continue
            frames.append(data)
            rms = float(np.sqrt(np.mean(data.astype(np.float32) ** 2)))
            if on_level is not None:
                on_level(_level(rms))
            if len(noise_samples) < 8 and (not followup or rms < config.SILENCE_RMS):
                noise_samples.append(rms)
            noise = float(np.median(noise_samples)) if noise_samples else 80.0
            threshold = max(config.SILENCE_RMS, noise * 2.2)
            elapsed = time.time() - t0
            if rms > threshold:
                started, silent = True, 0.0
            else:
                silent += chunk_s
                if elapsed < min_listen:
                    continue
                if started and silent >= config.SILENCE_SECONDS:
                    break
                if not started and elapsed > config.NO_SPEECH_TIMEOUT:
                    break
        if not frames or (followup and not started):
            return np.zeros(0, dtype=np.int16)
        return _trim_and_pad(np.concatenate(frames), threshold=max(config.SILENCE_RMS, 150))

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
