import unittest
from unittest.mock import Mock, patch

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


if __name__ == "__main__":
    unittest.main()
