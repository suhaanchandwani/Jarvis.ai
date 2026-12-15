import unittest
from unittest.mock import patch

from jarvis import intent, music


class ExistingCommandTests(unittest.TestCase):
    def test_conversational_alert_and_signoff(self):
        self.assertEqual(
            intent.parse("Hey, could you alert Alex to lock in?"),
            ("_call", {"contact": "Alex", "announcement": "Please lock in"}),
        )
        self.assertTrue(intent.ends_conversation("That's all."))
        self.assertFalse(intent.ends_conversation("No, play my favourites instead."))

    def test_command_routes(self):
        cases = {
            "message Alex saying I am here": (
                "check_whatsapp", {"action": "send", "contact": "Alex", "body": "I am here"},
            ),
            "send an SMS to Alex saying I am here": ("send_message", {"to": "Alex", "body": "I am here"}),
            "give me my daily briefing": ("_daily_briefing", {}),
            "turn on focus mode": ("_focus_mode", {"enabled": True}),
            "turn off focus mode": ("_focus_mode", {"enabled": False}),
            "play the next song": ("control_music", {"action": "next"}),
            "play my favourite songs": ("control_music", {"action": "favourites"}),
            "play Example Song next": ("control_music", {"action": "play_next", "query": "example song"}),
            "add Example Song to my queue": ("control_music", {"action": "add_to_queue", "query": "example song"}),
            "pause music": ("control_music", {"action": "pause"}),
            "set a timer for 5 minutes": ("timer", {"action": "set", "seconds": 300}),
            "cancel the timer": ("timer", {"action": "cancel"}),
            "open Safari and search for weather": ("open_app", {"app": "safari", "query": "weather"}),
            "what chip does my Mac have": ("get_info", {"kind": "system"}),
            "lockdown": ("desk", {"action": "lockdown"}),
        }
        for command, expected in cases.items():
            with self.subTest(command=command):
                self.assertEqual(intent.parse(command), expected)

    def test_reminders_use_native_schedule(self):
        tool, args = intent.parse("remind me to feed the dog tomorrow at 9 am")
        self.assertEqual(tool, "schedule")
        self.assertEqual(args["kind"], "reminder")
        self.assertEqual(args["title"], "feed the dog")
        self.assertTrue(args["when"].endswith("T09:00"))

    def test_next_track_only_uses_music_transport(self):
        with patch.object(music, "osascript", return_value=(True, "Playing Example")) as script, \
             patch.object(music, "_itunes_songs") as catalog:
            self.assertEqual(music.control_music("next"), "Playing Example")
        script.assert_called_once()
        self.assertIn("next track", script.call_args.args[0])
        self.assertIn("current track", script.call_args.args[0])
        self.assertIn("Music didn't confirm a track change", script.call_args.args[0])
        catalog.assert_not_called()

    def test_natural_now_playing_request_uses_music_and_reports_pause(self):
        for phrase in ("what song is playing", "what's playing in Apple Music"):
            with self.subTest(phrase=phrase), \
                 patch.object(music, "osascript", return_value=(True, "Paused on Example")) as script:
                self.assertEqual(intent.handle(phrase), "Paused on Example")
                self.assertIn('if player state is paused then return "Paused on "', script.call_args.args[0])


if __name__ == "__main__":
    unittest.main()

class CombinedMusicTests(unittest.TestCase):
    def test_music_then_unread_briefing(self):
        with patch.object(intent, "call_tool", return_value="Playing Example.") as call, \
             patch("jarvis.whatsapp.briefing", return_value="No unread WhatsApp notifications were visible.") as briefing:
            reply = intent.handle("play my favorite songs and check my notifications")
        call.assert_called_once_with("control_music", {"action": "favourites"})
        briefing.assert_called_once_with(unread=True)
        self.assertIn("Playing Example.", reply)
        self.assertIn("No unread", reply)

    def test_jarvis_shortcut_and_title_with_and(self):
        self.assertEqual(intent.parse("play my Jarvis"), ("control_music", {"action": "favourites"}))
        self.assertEqual(intent.parse("play Come and Get It")[1]["query"], "Come and Get It")

    def test_resume_music_even_when_whatsapp_needs_permission(self):
        with patch.object(intent, "call_tool", return_value="Playing Example.") as call, \
             patch("jarvis.auto_reply.deal_with_chats", return_value="WhatsApp needs Accessibility permission.") as delegate:
            reply = intent.handle("Resume my music and handle my notifications.")
        call.assert_called_once_with("control_music", {"action": "resume"})
        delegate.assert_called_once_with()
        self.assertEqual(reply, "Playing Example. WhatsApp needs Accessibility permission.")

    def test_pause_my_music_verifies_player_state(self):
        with patch.object(music, "osascript", return_value=(True, "Paused.")) as script:
            self.assertEqual(intent.handle("Pause my music"), "Paused.")
        self.assertIn("if player state is paused", script.call_args.args[0])

    def test_handle_notifications_delegates(self):
        with patch("jarvis.auto_reply.deal_with_chats", return_value="Delegated.") as delegate:
            self.assertEqual(intent.handle("Handle my unread WhatsApp notifications."), "Delegated.")
        delegate.assert_called_once_with()

class ScreenMusicReplyTests(unittest.TestCase):
    def test_extracts_combined_spoken_request(self):
        self.assertEqual(intent.screen_music_reply("Read my screen, skip this track, and tell him I’ll call in ten minutes."),
                         ("skip this track", "I’ll call in ten minutes."))

    def test_reply_refuses_ambiguous_unread_senders(self):
        with patch("jarvis.routines.focus_active", return_value=False), \
             patch("jarvis.whatsapp._launch_app"), \
             patch("jarvis.auto_reply._unread", return_value={"A": ["Hi", "a"], "B": ["Hi", "b"]}), \
             patch("jarvis.whatsapp._named_chat") as send:
            self.assertIn("Who should I message?", intent.reply_to_unread("I'll call in ten minutes."))
        send.assert_not_called()

    def test_reply_passes_verified_unread_and_direct_chat_guard(self):
        preview = ["Hi", "token"]
        with patch("jarvis.routines.focus_active", return_value=False), \
             patch("jarvis.whatsapp._launch_app"), \
             patch("jarvis.auto_reply._unread", return_value={"Example": preview}), \
             patch("jarvis.whatsapp._named_chat", return_value="WhatsApp message sent to Example.") as send:
            intent.reply_to_unread("I'll call in ten minutes.")
        send.assert_called_once_with("Example", "I'll call in ten minutes.", incoming=preview, direct_only=True)
