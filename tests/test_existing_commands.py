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
        catalog.assert_not_called()


if __name__ == "__main__":
    unittest.main()
