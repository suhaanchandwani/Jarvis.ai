import unittest
from unittest.mock import patch

from jarvis.brain import Brain


class ConversationTests(unittest.TestCase):
    def test_spoken_correction_uses_prior_exchange(self):
        with patch.object(Brain, "_load"), patch.object(Brain, "_save"):
            brain = Brain()
            brain._remember("Name two moons.", "Ember and Luma.", "chat")
            with patch.object(brain, "_chat", return_value={"content": "Luma."}) as chat:
                self.assertEqual(brain.respond("Actually, I meant the second option."), "Luma.")
            self.assertEqual(chat.call_args.kwargs["messages"][-2]["content"], "Ember and Luma.")
            self.assertIsNone(chat.call_args.args[0])

    def test_new_topic_leaves_screen_context_and_records_one_reply(self):
        with patch.object(Brain, "_load"), patch.object(Brain, "_save"):
            brain = Brain()
            brain.set_screen("A spreadsheet.")
            with patch.object(brain, "_chat", return_value={"content": "Once upon a time."}):
                brain.respond("Tell me a story about a moon.")
            self.assertEqual(brain._last_kind, "chat")
            self.assertEqual([m["role"] for m in brain.history], ["system", "user", "assistant"])
