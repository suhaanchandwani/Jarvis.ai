import unittest
from unittest.mock import patch

from jarvis import compose, intent, whatsapp


class WhatsAppWordingTests(unittest.TestCase):
    def test_indirect_instructions_and_tense_are_converted(self):
        cases = {
            "tell Alex to calm down": "calm down",
            "message Alex telling him quiet down": "quiet down",
            "tell Alex that he was too loud": "you were too loud",
            "tell Alex that she has to quiet down": "you have to quiet down",
            "tell Alex saying he needs to calm down": "he needs to calm down",
        }
        for request, expected in cases.items():
            with self.subTest(request=request):
                _, args = intent.parse(request)
                self.assertEqual(args["body"], expected)
        _, args = intent.parse("alert Alex to tell his mum to calm down")
        self.assertEqual(args["announcement"], "Please tell your mum to calm down")

    def test_pronoun_followup_requires_recent_verified_recipient(self):
        with patch.object(intent, "_recent_recipient", ("", 0)), \
             patch.object(intent, "call_tool", return_value="WhatsApp message sent to Alex.") as send:
            self.assertEqual(intent.handle("tell him to quiet down"), "Who should I send that to?")
            send.assert_not_called()
            self.assertEqual(intent.handle("tell Alex to calm down"), "Ok.")
            self.assertEqual(intent.handle("tell him quiet down"), "Ok.")
            send.assert_called_with("check_whatsapp",
                                    {"action": "send", "contact": "Alex", "body": "quiet down"})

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

    def test_picture_in_group_question_is_sent_as_text(self):
        command = "Ask the 4 group if they want to see a picture of Akash at 7.55pm because I'm meeting him at 7.55pm."
        tool, args = intent.parse(command)
        self.assertEqual(tool, "check_whatsapp")
        self.assertTrue(args["style_question"])
        self.assertNotIn("image", args)
        with patch("jarvis.routines.focus_active", return_value=False), \
             patch.object(compose.chat_style, "profile", return_value={}), \
             patch.object(whatsapp, "_send_image_to") as image, \
             patch.object(whatsapp, "_send_phrase", return_value="sent") as send:
            self.assertEqual(whatsapp.check_whatsapp(**args), "sent")
        send.assert_called_once_with(
            "the 4 group", "Do you want to see a picture of Akash at 7.55pm because I'm meeting him at 7.55pm?"
        )
        image.assert_not_called()

    def test_explicit_attachment_still_uses_image_path(self):
        name, args = intent.parse("send a picture of a cat to Alex")
        self.assertEqual(name, "check_whatsapp")
        self.assertEqual(args["image"], "cat")
        with patch("jarvis.routines.focus_active", return_value=False), \
             patch.object(whatsapp, "_send_image_to") as image:
            whatsapp.check_whatsapp(**args)
        image.assert_called_once_with("Alex", "cat", caption="")

    def test_failed_question_draft_does_not_send(self):
        with patch("jarvis.routines.focus_active", return_value=False), \
             patch.object(compose, "write_message", return_value=""), \
             patch.object(whatsapp, "_send_phrase") as send:
            result = whatsapp.check_whatsapp("send", "Alex", "if he got home", style_question=True)
        self.assertIn("couldn't turn that into a clear question", result)
        send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
