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
    @patch.object(calling, "_alert_devices", return_value=[])
    def test_alert_needs_audio_route_before_dial(self, *_):
        with patch.object(calling, "_control") as control:
            self.assertIn("Sokuji", calling.place("Example", "Please come downstairs"))
        control.assert_not_called()

    @patch.object(calling, "focus_active", return_value=False)
    @patch.object(calling, "_load_saved", return_value={})
    @patch.object(calling.whatsapp, "_named_chat", return_value="ready")
    @patch.object(calling, "_alert_devices", return_value=[("SokujiVirtualAudio", "SokujiVirtualAudio Output")])
    def test_unanswered_alert_restores_microphone_without_speaking(self, *_):
        with patch.object(calling, "_control", side_effect=[
                "device Original Mic", "selected", "pressed", "ended", "restored"]) as control, \
             patch.object(calling.time, "monotonic", side_effect=[0, 46]), \
             patch.object(calling.subprocess, "Popen") as speech:
            self.assertIn("wasn't spoken", calling.place("Example", "Please come downstairs"))
        speech.assert_not_called()
        control.assert_called_with("restore", ["SokujiVirtualAudio", "Original Mic"])

    def test_answered_alert_plays_once_into_virtual_device(self):
        process = Mock(returncode=0)
        process.poll.return_value = 0
        with patch.object(calling, "_control", side_effect=["connected", "selected", "ready", "ended"]), \
             patch.object(calling.subprocess, "Popen") as speak:
            speak.return_value.__enter__.return_value = process
            self.assertIn("Played", calling._announce("Example", "Please come downstairs",
                                                         "SokujiVirtualAudio", "SokujiVirtualAudio Output"))
            speak.assert_called_once_with(["/usr/bin/say", "-a", "SokujiVirtualAudio Output", "--",
                                          "This is Jarvis. Please come downstairs"])

    def test_detects_separate_sokuji_playback_endpoint(self):
        listing = Mock(stdout="  87 Internal Speakers\n  91 SokujiVirtualAudio Output\n  98 BlackHole 2ch\n")
        with patch.object(calling.subprocess, "run", return_value=listing):
            self.assertEqual(calling._alert_devices(), [
                ("SokujiVirtualAudio", "SokujiVirtualAudio Output"), ("BlackHole 2ch", "BlackHole 2ch")])

    @patch.object(calling, "focus_active", return_value=False)
    @patch.object(calling, "_load_saved", return_value={})
    @patch.object(calling.whatsapp, "_named_chat", return_value="ready")
    @patch.object(calling, "_alert_devices", return_value=[("BlackHole 2ch", "BlackHole 2ch")])
    def test_driver_visible_only_to_macos_does_not_dial(self, *_):
        with patch.object(calling, "_control", return_value="unavailable") as control:
            self.assertIn("WhatsApp cannot select", calling.place("Example", "Come downstairs"))
        control.assert_called_once_with("route", "BlackHole 2ch")

    def test_current_whatsapp_window_requires_remote_participant(self):
        from jarvis import wa_access

        values = {
            ("window", "AXTitle"): "Example - WhatsApp voice call",
            ("surface", "AXIdentifier"): "Calling_Window",
            ("leave", "AXRole"): "AXButton",
            ("leave", "AXDescription"): "leave call",
            ("mic", "AXRole"): "AXButton",
            ("mic", "AXDescription"): "mute on",
            ("participant", "AXIdentifier"): "CallUI_ParticipantAudioCell",
        }
        tree = Mock()
        tree.text.side_effect = lambda element, key: values.get((element, key), "")
        tree.children.side_effect = lambda element: (
            ["surface", "leave", "mic", "participant"] if element == "window" else []
        )
        self.assertEqual(wa_access._call_window(tree, "window", "example"), ("leave", "unknown", "mic"))
        values["participant", "AXDescription"] = "Example is speaking"
        self.assertEqual(wa_access._call_window(tree, "window", "example"), ("leave", "connected", "mic"))
        self.assertIsNone(wa_access._call_window(tree, "window", "different"))
