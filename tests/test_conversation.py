import unittest
from unittest.mock import patch

from jarvis.brain import Brain


class ConversationTests(unittest.TestCase):
    def test_next_songs_uses_real_music_result_without_asking_the_model(self):
        with patch.object(Brain, "_load"), patch.object(Brain, "_save"):
            brain = Brain()
            reply = "Music couldn't queue Solar Eclipse by Drake & Don Toliver."
            with patch.object(brain, "_chat") as chat, \
                 patch("jarvis.intent.call_tool", return_value=reply) as music:
                self.assertEqual(brain.respond("Add Solar Eclipse to the next songs."), reply)
            music.assert_called_once_with("control_music", {"action": "play_next", "query": "solar eclipse"})
            chat.assert_not_called()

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
