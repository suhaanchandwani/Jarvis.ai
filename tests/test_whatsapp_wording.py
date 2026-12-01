import unittest
from unittest.mock import patch

from jarvis import compose, intent, whatsapp


class WhatsAppWordingTests(unittest.TestCase):
    def test_preserves_question_type_tense_and_point_of_view(self):
        cases = {
            "ask Alex if he was called by the tutor": "Did the tutor call you?",
            "ask Alex when he came back": "When did you come back?",
            "ask Alex if he got home": "Did you get home?",
            "ask Alex if his agent was working well": "Was your agent working well?",
            "ask Alex if he had already left when Jordan arrived": "Had you already left when Jordan arrived?",
        }
        with patch.object(compose.chat_style, "profile", return_value={}), \
             patch.object(compose.requests, "post") as model:
            for request, expected in cases.items():
                with self.subTest(request=request):
                    _, args = intent.parse(request)
                    self.assertTrue(args["style_question"])
                    self.assertEqual(compose.write_message(args["body"], short=True), expected)
            model.assert_not_called()

    def test_explicit_message_keeps_wording_and_question_mark(self):
        _, args = intent.parse("message Alex saying where are you?")
        self.assertEqual(args["body"], "where are you?")
        self.assertNotIn("style_question", args)

    def test_failed_question_draft_does_not_send(self):
        with patch("jarvis.routines.focus_active", return_value=False), \
             patch.object(compose, "write_message", return_value=""), \
             patch.object(whatsapp, "_send_phrase") as send:
            result = whatsapp.check_whatsapp("send", "Alex", "if he got home", style_question=True)
        self.assertIn("couldn't turn that into a clear question", result)
        send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
