import os

from . import config


class WakeWordDetector:
    def __init__(self):
        import openwakeword
        from openwakeword.model import Model

        self._soft_frames = 0
        try:
            self.model = Model(wakeword_models=[config.WAKE_MODEL], inference_framework="onnx")
        except Exception:
            if os.environ.get("JARVIS_LAUNCHER_PID"):
                raise
            openwakeword.utils.download_models()
            self.model = Model(wakeword_models=[config.WAKE_MODEL], inference_framework="onnx")

    def detect(self, chunk) -> bool:
        score = max(self.model.predict(chunk).values(), default=0.0)
        self._soft_frames = self._soft_frames + 1 if score >= config.WAKE_SOFT_THRESHOLD else 0
        return score >= config.WAKE_THRESHOLD or self._soft_frames >= 2

    def reset(self):
        self._soft_frames = 0
        self.model.reset()
