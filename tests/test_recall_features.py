import unittest
from unittest.mock import patch

from jarvis import auto_reply, intent, remind


class RecallTests(unittest.TestCase):
    def test_music_correction_expires(self):
        with patch.object(intent, "_last_track", ("", 0)), patch.object(intent, "call_tool", return_value="Playing Example.") as tool:
            intent.handle("play Example")
            intent.handle("Actually, queue it after this")
            tool.assert_called_with("control_music", {"action": "play_next", "query": "Example"})
            with patch.object(intent.time, "monotonic", return_value=intent._last_track[1] + 121):
                self.assertIn("Which song", intent.handle("Actually, queue it after this"))

    def test_verified_message_revision_waits_for_send_it(self):
        with patch.dict(intent._last_send), patch.object(intent, "_recent_recipient", ("", 0)), patch("jarvis.whatsapp._named_chat", return_value="WhatsApp message sent to Example.") as send:
            intent.remember_send("Example", "five minutes")
            intent.note_send_result("WhatsApp message sent to Example.")
            self.assertIn("follow-up", intent.handle("Actually, say ten minutes"))
            send.assert_not_called()
            intent.handle("send it")
            intent.handle("send it")
            send.assert_called_once_with("Example", "ten minutes", expected_draft=None)

    def test_draft_change_needs_exact_previous_text(self):
        with patch.dict(intent._last_send), patch("jarvis.whatsapp._named_chat", return_value="draft changed") as chat:
            intent.remember_send("Example", "five")
            self.assertIn("couldn't verify", intent.handle("Actually, say ten"))
            chat.assert_called_once_with("Example", "ten", expected_draft="five", edit_only=True)
            self.assertEqual(intent._last_send["body"], "five")

    def test_recap_links_only_recent_delegated_chats(self):
        with patch.object(auto_reply, "_recap", {}), patch.object(auto_reply, "_notify") as emit, patch("jarvis.whatsapp._named_chat") as chat:
            auto_reply._record("Example", "Where are you?", "I left that for you.")
            self.assertIn("left that for you", intent.handle("catch me up"))
            self.assertEqual(emit.call_args.kwargs["rows"][0]["contact"], "Example")
            auto_reply.open_recap("Someone else")
            chat.assert_not_called()

    def test_page_link_and_dinner_time(self):
        with patch.object(remind, "osascript", side_effect=[(True, '["Study", "https://example.org/page"]'), (True, "saved")]) as script:
            self.assertIn("8:00 PM", intent.handle("remind me to finish this after dinner"))
            self.assertEqual(script.call_args.args[1][:2], ["Revisit Study", "https://example.org/page"])

    def test_no_page_no_reminder(self):
        with patch.object(remind, "osascript", return_value=(False, "")) as script:
            self.assertIn("couldn't identify", intent.handle("remember this for later"))
            script.assert_called_once()
