import re
import threading
from pathlib import Path
from functools import lru_cache
from huggingface_hub import snapshot_download
from huggingface_hub.errors import LocalEntryNotFoundError
import numpy as np
import mlx_whisper
from . import config
from . import vocab

_FILLERS = {
    "ah", "uh", "um", "hmm", "hm", "mm", "mhm", "oh", "huh", "eh", "er", "erm",
    "yeah", "yes", "no", "okay", "ok", "so", "the", "a", "and", "oh", "bye",
}

_HALLUCINATIONS = (
    "thanks for watching",
    "thank you for watching",
    "subscribe",
    "like and subscribe",
    "www.",
    "please subscribe",
)


def _use_metal():
    try:
        import mlx.core as mx
        mx.set_default_device(mx.gpu)
    except Exception:
        pass


@lru_cache(maxsize=1)
def _model_path(model):
    if Path(model).is_dir():
        return model
    try:
        cached = Path(snapshot_download(model, local_files_only=True))
    except LocalEntryNotFoundError:
        return model
    if (cached / "config.json").is_file() and any((cached / name).is_file() for name in ("weights.safetensors", "weights.npz")):
        return str(cached)
    return model


_transcribe_lock = threading.Lock()


def _transcribe(audio, **options):
    with _transcribe_lock:
        _use_metal()
        return mlx_whisper.transcribe(audio, **options)


def warmup():
    _transcribe(
        np.zeros(16000, dtype=np.float32),
        path_or_hf_repo=_model_path(config.WHISPER_MODEL),
        language="en",
        temperature=0.0,
        without_timestamps=True,
        fp16=True,
        condition_on_previous_text=False,
        initial_prompt=vocab.whisper_prompt(),
    )


def transcribe(audio_int16: np.ndarray, *, reply=False, followup=False) -> str:
    if audio_int16.size < config.SAMPLE_RATE * 0.25:
        return ""
    if float(np.max(np.abs(audio_int16.astype(np.int32)))) < 400:
        return ""
    audio = audio_int16.astype(np.float32) / 32768.0
    result = _transcribe(
        audio,
        path_or_hf_repo=_model_path(config.WHISPER_MODEL),
        language="en",
        temperature=(0.0, 0.2, 0.4),
        without_timestamps=True,
        fp16=True,
        condition_on_previous_text=False,
        initial_prompt=None if reply or followup else vocab.whisper_prompt(),
        no_speech_threshold=0.55,
        compression_ratio_threshold=2.4,
        logprob_threshold=-1.0,
    )
    text = (result.get("text") or "").strip()
    text = re.sub(r"\s+", " ", text)
    if not reply:
        text = re.sub(r"^(?:(?:hey|ok|okay|hi)[, .!?]+)?jarvis\b[, .!?]*", "", text, flags=re.I)
    low = text.lower().strip(" .!?")
    if not low or (not reply and not followup and low in {".", "you", "thank you", "thanks"}):
        return ""
    if any(h in low for h in _HALLUCINATIONS):
        return ""
    words = re.findall(r"[a-z']+", low)
    meaningful_short_reply = followup and low in {
        "yes", "yeah", "yep", "no", "nope", "okay", "ok", "thanks", "thank you",
    }
    if not words or (not reply and not meaningful_short_reply
                     and len(words) <= 3 and all(w in _FILLERS for w in words)):
        return ""  # "Ah, ah." from room noise must not reach the brain
    segments = result.get("segments") or []
    if segments:
        no_speech = float(np.mean([s.get("no_speech_prob", 0.0) for s in segments]))
        if no_speech > 0.85:
            return ""
        if reply and (
            no_speech > 0.6
            or any(s.get("avg_logprob", 0) < -1.0 for s in segments)
        ):
            return ""
    if reply:
        return text
    text = re.sub(r"\bapa music\b", "Apple Music", text, flags=re.I)
    return vocab.correct_spoken(text)


def transcribe_barge(audio_int16: np.ndarray) -> str:
    """Short clip heard while Jarvis is talking. Used only to catch 'stop'."""
    if audio_int16.size < int(config.SAMPLE_RATE * 0.2):
        return ""
    if float(np.max(np.abs(audio_int16))) < 500:
        return ""
    audio = audio_int16.astype(np.float32) / 32768.0
    result = _transcribe(
        audio,
        path_or_hf_repo=_model_path(config.WHISPER_MODEL),
        language="en",
        temperature=0.0,
        fp16=True,
        condition_on_previous_text=False,
        initial_prompt="stop. shut up. be quiet. cancel. enough.",
        no_speech_threshold=0.5,
    )
    text = re.sub(r"\s+", " ", (result.get("text") or "")).strip()
    segments = result.get("segments") or []
    if segments:
        no_speech = float(np.mean([s.get("no_speech_prob", 0.0) for s in segments]))
        if no_speech > 0.7:
            return ""
    return text
