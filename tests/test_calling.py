import unittest
from unittest.mock import Mock, patch

from jarvis import calling, intent


class CallTests(unittest.TestCase):
    def test_explicit_commands(self):
        self.assertEqual(intent.parse("Hey Jarvis, call Mum on WhatsApp"), ("_call", {"contact": "Mum"}))
        self.assertEqual(intent.parse("alert Pops to come downstairs"),
                         ("_call", {"contact": "Pops", "announcement": "Please come downstairs"}))
        self.assertEqual(intent.parse("alert Mum")[0], "_say")
        for words in ("text Mum saying alert Pops to come downstairs", "don't alert Pops to come downstairs"):
            self.assertNotEqual((intent.parse(words) or (None,))[0], "_call")

    @patch.object(calling, "focus_active", return_value=False)
    @patch.object(calling, "_load_saved", return_value={})
    @patch.object(calling.whatsapp, "_named_chat", return_value="ready")
    @patch.object(calling, "_control", return_value="pressed")
    def test_plain_call_only_dials(self, control, *_):
        with patch.object(calling.subprocess, "Popen") as speech:
            calling.place("Example")
        control.assert_called_once_with("dial", "Example")
        speech.assert_not_called()

    @patch.object(calling, "focus_active", return_value=False)
    @patch.object(calling, "_load_saved", return_value={})
    @patch.object(calling, "_alert_device", return_value="")
    def test_alert_needs_audio_route_before_dial(self, *_):
        with patch.object(calling, "_control") as control:
            self.assertIn("BlackHole", calling.place("Example", "Please come downstairs"))
        control.assert_not_called()

    @patch.object(calling, "focus_active", return_value=False)
    @patch.object(calling, "_load_saved", return_value={})
    @patch.object(calling.whatsapp, "_named_chat", return_value="ready")
    @patch.object(calling, "_alert_device", return_value="BlackHole 2ch")
    def test_unanswered_alert_restores_microphone_without_speaking(self, *_):
        with patch.object(calling, "_control", side_effect=[
                "device Original Mic", "selected", "pressed", "ended", "restored"]) as control, \
             patch.object(calling.time, "monotonic", side_effect=[0, 46]), \
             patch.object(calling.subprocess, "Popen") as speech:
            self.assertIn("wasn't spoken", calling.place("Example", "Please come downstairs"))
        speech.assert_not_called()
        control.assert_called_with("restore", "Original Mic")

    def test_answered_alert_plays_once_into_virtual_device(self):
        process = Mock(returncode=0)
        process.poll.return_value = 0
        with patch.object(calling, "_control", side_effect=["connected", "selected", "ended"]), \
             patch.object(calling.subprocess, "Popen") as speak:
            speak.return_value.__enter__.return_value = process
            self.assertIn("Played", calling._announce("Example", "Please come downstairs"))
            speak.assert_called_once_with(["/usr/bin/say", "-a", "BlackHole 2ch", "--",
                                          "This is Jarvis. Please come downstairs"])
