import queue
import runpy
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from jarvis import tts


class VoiceTests(unittest.TestCase):
    def test_next_reply_restarts_an_exited_kokoro_worker(self):
        exited = Mock(failed=True)
        exited.proc.poll.return_value = 1
        healthy = Mock(failed=False)
        with patch.object(tts._Kokoro, "available", return_value=True), \
             patch.object(tts._Kokoro, "start"), \
             patch.object(tts.config, "TTS_USE_KOKORO", True):
            speaker = tts.Speaker()
        speaker.kokoro = exited
        with patch.object(tts, "_Kokoro", return_value=healthy), \
             patch.object(speaker, "_say") as daniel:
            speaker.speak("Hello.")
        healthy.start.assert_called_once()
        healthy.say.assert_called_once()
        daniel.assert_not_called()

    def test_kokoro_mode_does_not_switch_to_daniel_on_failure(self):
        with patch.object(tts._Kokoro, "available", return_value=True), \
             patch.object(tts._Kokoro, "start"), \
             patch.object(tts._Kokoro, "say", return_value=False), \
             patch.object(tts.config, "TTS_USE_KOKORO", True):
            speaker = tts.Speaker()
            with patch.object(speaker, "_say") as daniel:
                speaker.speak("Hello.")
        daniel.assert_not_called()


class VoiceOutputTests(unittest.TestCase):
    def test_speech_keeps_the_opening_sentence_and_its_clause_together(self):
        with patch.dict(sys.modules, {"sounddevice": Mock(), "numpy": Mock(), "kokoro_onnx": Mock()}):
            module = runpy.run_path(str(Path(tts.__file__).with_name("tts_server.py")))
        sentence = "If you leave now, you can make it there before the weather turns and the evening traffic picks up."
        self.assertEqual(module["_split"](sentence + " Take a jacket."), [sentence + " Take a jacket."])
        self.assertEqual(module["_split"](f"{sentence} {sentence}"), [sentence, sentence])

    def test_failed_audio_job_is_not_played_in_pieces_and_next_job_recovers(self):
        class AudioError(Exception):
            pass

        sounddevice = Mock(PortAudioError=AudioError)
        with patch.dict(sys.modules, {"sounddevice": sounddevice, "numpy": Mock(), "kokoro_onnx": Mock()}):
            module = runpy.run_path(str(Path(tts.__file__).with_name("tts_server.py")))
        player_class = module["Player"]
        broken = Mock()
        broken.write.side_effect = AudioError("device disconnected")
        healthy = Mock()
        healthy.active = False
        sounddevice.OutputStream.side_effect = [broken, healthy]
        with patch("threading.Thread"):
            player = player_class(24000, device="test output")

        def queued_events():
            yield ("audio", 0, ([0], 1))
            yield ("audio", 0, ([1], 1))
            yield ("done", 0, 1)
            player.stop()
            yield ("audio", 1, ([2], 2))
            yield ("done", 1, 2)
            player.stop()
            yield ("audio", 2, ([3], 3))
            yield ("done", 2, 3)
        with patch.object(player.q, "get_nowait", side_effect=queue.Empty), \
             patch.object(player.q, "get", side_effect=queued_events()), \
             patch.dict(player_class._loop.__globals__, {"emit": Mock()}) as globals_:
            with self.assertRaises(StopIteration):
                player._loop()
            self.assertEqual(globals_["emit"].call_args_list,
                             [call(ev="chunk_failed", id=1), call(ev="done", id=1),
                              call(ev="done", id=2), call(ev="done", id=3)])
        broken.close.assert_called_once()
        self.assertEqual(healthy.write.call_args_list, [call([2]), call([3])])
        self.assertEqual(healthy.start.call_count, 2)
        self.assertEqual(healthy.stop.call_count, 2)
        self.assertEqual(sounddevice.OutputStream.call_count, 2)

    def test_worker_exits_without_finalizing_active_audio_threads(self):
        import io
        server = str(Path(tts.__file__).with_name("tts_server.py"))
        for shutdown in ('{"cmd":"quit"}\n', ""):
            with self.subTest(shutdown=shutdown), patch.dict(sys.modules, {
                "sounddevice": Mock(), "numpy": Mock(), "kokoro_onnx": Mock(),
            }), patch.object(sys, "argv", [server, "model", "voices"]), \
                 patch.object(sys, "stdin", io.StringIO(shutdown)), \
                 patch.object(sys, "stdout", io.StringIO()), patch("threading.Thread"), \
                 patch("os._exit", side_effect=SystemExit(0)) as finish:
                with self.assertRaises(SystemExit):
                    runpy.run_path(server, run_name="__main__")
                finish.assert_called_once_with(0)

    def test_stalled_kokoro_job_cannot_block_command_processing(self):
        voice = tts._Kokoro()
        voice.ready.set()
        voice.proc = Mock()
        with patch.object(voice, "_send", return_value=True), \
             patch.object(tts.time, "monotonic", side_effect=[0, 12]), \
             patch.object(tts.sys, "stderr", Mock()):
            self.assertFalse(voice.say("Jarvis initialised."))
        voice.proc.kill.assert_called_once()
        self.assertTrue(voice.failed)
        self.assertEqual(voice._events, {})

    def test_parent_detects_partial_playback_as_failure(self):
        voice = tts._Kokoro()
        voice.ready.set()

        def send(msg):
            job = voice._events[msg["id"]]
            for event in ("start", "chunk_failed", "done"):
                job[event].set()
            return True

        with patch.object(voice, "_send", side_effect=send):
            self.assertFalse(voice.say("Long reply."))


if __name__ == "__main__":
    unittest.main()
