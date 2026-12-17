import importlib
from pathlib import Path
import sys
import threading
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

    def test_failed_core_audio_close_does_not_block_the_next_input(self):
        class AudioError(Exception):
            pass

        with patch.dict(sys.modules, {"sounddevice": Mock(PortAudioError=AudioError)}):
            audio = importlib.import_module("jarvis.audio")
        with patch.object(audio, "_MIC_PREFERENCE", Mock(**{"read_text.return_value": ""})), \
             patch.object(audio, "microphone_authorization", return_value=3), \
             patch.object(audio, "input_devices", return_value={1: "Unavailable", 2: "Built-in"}):
            mic = audio.Mic()
            mic.stream = Mock(**{"close.side_effect": audio.sd.PortAudioError("device unplugged")})
            failed_stream = Mock(**{
                "start.side_effect": audio.sd.PortAudioError("cannot start"),
                "close.side_effect": audio.sd.PortAudioError("invalid stream"),
            })
            available_stream = Mock(active=True)
            available_stream.start.side_effect = lambda: setattr(mic, "_last_frame", time.monotonic())
            with patch.object(audio.sd, "InputStream", side_effect=[failed_stream, available_stream]):
                mic.start()
            self.assertTrue(mic.active)
            self.assertEqual(mic.device_name, "Built-in")
            failed_stream.close.assert_called_once()

    def load_app(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("jarvis_test_main", Path(__file__).parents[1] / "main.py")
        app = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"jarvis.stt": Mock(), "sounddevice": Mock()}), \
             patch.object(sys, "stdout", Mock()), patch.object(sys, "stderr", Mock()):
            spec.loader.exec_module(app)
        return app

    def test_spoken_mic_selection_allows_a_unique_partial_name(self):
        app = self.load_app()
        jarvis = app.Jarvis.__new__(app.Jarvis)
        jarvis.select_microphone = Mock(return_value="selected")
        jarvis.mic_starting = threading.Lock()
        with patch.object(app.audio, "input_devices", return_value={1: "Mac mini Microphone", 2: "USB Input"}):
            self.assertEqual(jarvis.microphone_command("switch my mic to USB"), "selected")
            jarvis.select_microphone.assert_called_once_with("USB")
            self.assertIsNone(jarvis.microphone_command("switch to Safari"))

    def test_mic_selection_returns_while_core_audio_is_busy(self):
        app = self.load_app()
        jarvis = app.Jarvis.__new__(app.Jarvis)
        jarvis.mic_starting = threading.Lock()
        jarvis.mic = Mock()
        with jarvis.mic_starting, patch.object(app.audio, "input_devices") as devices:
            self.assertIn("still opening", jarvis.microphone_command("switch my mic to USB"))
            self.assertIn("still opening", jarvis.select_microphone(""))
            devices.assert_not_called()
            jarvis.mic.select.assert_not_called()

    def test_hold_during_startup_records_only_if_still_held(self):
        app = self.load_app()

        for release_before_connection in (False, True):
            with self.subTest(release_before_connection=release_before_connection):
                jarvis = app.Jarvis.__new__(app.Jarvis)
                jarvis.brain = Mock()
                jarvis.speaker = Mock()
                jarvis.ui = Mock(enabled=False)
                jarvis.ui.ptt_down = threading.Event()
                jarvis.mic = Mock(active=False)
                jarvis.mic.start.side_effect = lambda **_: setattr(jarvis.mic, "active", True)
                jarvis.mic_starting = threading.Lock()
                app.stop = threading.Event()
                jarvis.on_ptt = Mock(side_effect=app.stop.set)
                background_jobs = []

                def defer(*, target, daemon):
                    return Mock(**{"start.side_effect": lambda: background_jobs.append(target)})

                def command(timeout):
                    if jarvis.ui.next_command.call_count == 1:
                        jarvis.ui.ptt_down.set()
                        return {"type": "ptt"}
                    if jarvis.ui.next_command.call_count == 2:
                        if release_before_connection:
                            jarvis.ui.ptt_down.clear()
                        background_jobs[-1]()
                        return None
                    self.fail("The pending push-to-talk request was not completed")

                jarvis.ui.next_command.side_effect = command
                with patch.object(app.threading, "Thread", side_effect=defer), \
                     patch.object(app.os.path, "isfile", return_value=False), \
                     patch.object(app.audio, "microphone_authorization", return_value=3), \
                     patch.object(app.phone_mod, "start"), patch.object(app.phone_mod, "poll", return_value=None), \
                     patch("jarvis.auto_reply.poll", side_effect=app.stop.set), \
                     patch.object(jarvis, "emit_microphones"), patch("builtins.print"):
                    jarvis.run()

                self.assertEqual(jarvis.on_ptt.call_count, 0 if release_before_connection else 1)
                jarvis.mic.start.assert_called_once()

    def test_empty_capture_exits_listening_and_clears_wake_buffer(self):
        app = self.load_app()
        jarvis = app.Jarvis.__new__(app.Jarvis)
        jarvis.abort = threading.Event()
        jarvis.ui, jarvis.mic, jarvis.wake = Mock(), Mock(), Mock()
        jarvis.wake_preroll = [1]
        jarvis.from_audio(app.np.zeros(0), "voice")
        jarvis.ui.state.assert_called_once_with("idle")
        jarvis.ui.emit.assert_any_call(
            type="reply", text="I didn't capture any speech. Try again.", final=True,
        )
        jarvis.ui.emit.assert_any_call(type="done", source="voice")
        self.assertEqual(jarvis.wake_preroll, [])
        jarvis.mic.flush.assert_called_once()

    def test_transcription_error_returns_to_idle(self):
        app = self.load_app()
        jarvis = app.Jarvis.__new__(app.Jarvis)
        jarvis.abort = threading.Event()
        jarvis.ui, jarvis.mic, jarvis.wake = Mock(), Mock(), Mock()
        jarvis.wake_preroll = []
        with patch.object(app, "_call", side_effect=RuntimeError), patch("builtins.print"):
            jarvis.from_audio(app.np.zeros(1280), "ptt")
        self.assertEqual(jarvis.ui.state.call_args.args, ("idle",))
        jarvis.ui.emit.assert_any_call(
            type="reply", text="I couldn't transcribe that. Try again.", final=True,
        )

    def test_followup_thanks_keeps_the_original_result_visible(self):
        app = self.load_app()
        jarvis = app.Jarvis.__new__(app.Jarvis)
        jarvis.abort = threading.Event()
        jarvis.ui, jarvis.mic = Mock(), Mock()
        jarvis.mic.record_utterance.return_value = app.np.zeros(1280)
        jarvis.think = Mock(return_value="Playing MILLION DOLLAR BABY by Tommy Richman.")
        jarvis.deliver = Mock(return_value=True)
        with patch.object(app, "_call", side_effect=["Play Million Dollar Baby.", "Thank you."]), \
             patch("builtins.print"):
            jarvis.from_audio(app.np.zeros(1280), "voice")
        jarvis.deliver.assert_called_once_with("Playing MILLION DOLLAR BABY by Tommy Richman.", "voice")
        jarvis.ui.emit.assert_any_call(type="done", source="voice")
