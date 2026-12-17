import unittest
from unittest.mock import Mock, patch

from jarvis import brain, config, stt, tts


class ModelMemoryTests(unittest.TestCase):
    def test_conversation_requests_use_short_ollama_retention(self):
        with patch.object(brain.requests, "post") as post:
            brain.Brain.__new__(brain.Brain)._chat([], messages=[])
            self.assertEqual(post.call_args.kwargs["json"]["keep_alive"], "20s")

    def test_whisper_releases_model_and_allocator_cache_only_when_idle(self):
        holder = Mock(model=object(), model_path="cached")
        backend = Mock(ModelHolder=holder)
        mlx = Mock()
        with patch.object(stt, "_last_transcription", 100), \
             patch.object(stt.time, "monotonic", side_effect=[101, 100 + config.WHISPER_IDLE_SECONDS]), \
             patch.object(stt, "import_module", side_effect=[backend, mlx]) as imports:
            stt.release_idle()
            imports.assert_not_called()
            stt.release_idle()
            self.assertIsNone(holder.model)
            self.assertIsNone(holder.model_path)
            mlx.clear_cache.assert_called_once()
            self.assertIsNone(stt._last_transcription)

    def test_idle_kokoro_releases_worker_and_loads_again_on_next_reply(self):
        old = Mock(failed=False)
        new = Mock(proc=None, failed=False)
        with patch.object(tts, "_Kokoro", side_effect=[old, new]), \
             patch.object(tts.config, "TTS_USE_KOKORO", True):
            speaker = tts.Speaker()
            speaker.speak("First reply.")
            with patch.object(tts.time, "monotonic", return_value=speaker._last_spoken + config.KOKORO_IDLE_SECONDS):
                with speaker._speech_lock:
                    speaker.release_idle()
                old.close.assert_not_called()
                speaker.release_idle()
            old.close.assert_called_once()
            speaker.speak("Second reply.")
            new.start.assert_called_once()
            new.say.assert_called_once()
