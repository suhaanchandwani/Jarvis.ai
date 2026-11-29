import numpy as np
import openwakeword
from openwakeword.model import Model
from . import config


class WakeWordDetector:
    def __init__(self):
        try:
            self.model = Model(wakeword_models=[config.WAKE_MODEL], inference_framework="onnx")
        except Exception:
            openwakeword.utils.download_models()
            self.model = Model(wakeword_models=[config.WAKE_MODEL], inference_framework="onnx")

    def detect(self, chunk: np.ndarray) -> bool:
        scores = self.model.predict(chunk)
        return any(s >= config.WAKE_THRESHOLD for s in scores.values())

    def reset(self):
        self.model.reset()
