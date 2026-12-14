import importlib
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch


class MicrophoneSelectionTests(unittest.TestCase):
    def test_selection_persists_and_failed_input_restores_preference(self):
        class AudioError(Exception):
            pass

        sound = Mock(PortAudioError=AudioError)
        with patch.dict(sys.modules, {"sounddevice": sound}):
            audio = importlib.import_module("jarvis.audio")
            with tempfile.TemporaryDirectory() as folder, \
                 patch.object(audio, "_MIC_PREFERENCE", Path(folder) / "microphone"), \
                 patch.object(audio, "microphone_authorization", return_value=3), \
                 patch.object(audio, "input_devices", return_value={1: "Built-in", 2: "USB", 3: "Broken"}):
                mic = audio.Mic()

                def open_stream(device, **kwargs):
                    if device == 3:
                        raise AudioError("unavailable")
                    stream = Mock(active=True)
                    stream.start.side_effect = lambda: setattr(mic, "_last_frame", time.monotonic())
                    return stream

                with patch.object(audio.sd, "InputStream", side_effect=open_stream):
                    mic.select("USB")
                    self.assertEqual(audio.Mic().preferred, "USB")
                    self.assertEqual(mic.device_name, "USB")
                    with self.assertRaises(RuntimeError):
                        mic.select("Broken")
                    self.assertEqual(mic.device_name, "USB")
                    self.assertEqual(audio.Mic().preferred, "USB")
                    mic.select("")
                    self.assertEqual(mic.device_name, "Built-in")
                    self.assertEqual(audio.Mic().preferred, "")
