import sys
import unittest
from unittest.mock import Mock, patch

from jarvis import auto_reply, intent


class FriendDMTests(unittest.TestCase):
    def test_busy_command_selects_exact_unread_friends(self):
        self.assertEqual(intent.parse("deal with my chats"), ("_deal_with_chats", {}))
        rows = dict.fromkeys(["Friend 😘", "Friends group", "Stranger", "Alex!", "Alex"])
        with patch.dict(auto_reply.config.LOCAL, delegation_friends=["friend", "alex"]), \
             patch.object(auto_reply, "_chats", {}), patch.object(auto_reply, "_unread", return_value=rows), \
             patch.object(auto_reply.whatsapp, "_launch_app"):
            auto_reply.deal_with_chats()
            self.assertEqual(list(auto_reply._chats), ["Friend 😘"])
            self.assertTrue(auto_reply._chats["Friend 😘"]["direct_only"])

    def test_spoken_delegation_homophones_route_from_whisper(self):
        import numpy as np
        with patch.dict(sys.modules, {
            "mlx_whisper": Mock(),
            "huggingface_hub": Mock(),
            "huggingface_hub.errors": Mock(),
        }):
            import importlib

            stt = importlib.import_module("jarvis.stt")
            clip = np.full(16000, 1800, dtype=np.int16)
            for raw in ("Hey Jarvis, deal with my chants.", "Can you please deal with my cats?",
                        "Deal with my chats.", "Dealwith my unread WhatsApp chats, please."):
                with self.subTest(raw=raw), patch.object(stt, "_model_path", return_value="mock-model"), \
                     patch.object(stt, "_transcribe", return_value={"text": raw}):
                    heard = stt.transcribe(clip, followup=True)
                    self.assertEqual(heard, "Deal with my chats.")
                    self.assertEqual(intent.parse(heard), ("_deal_with_chats", {}))
                    self.assertEqual(stt.transcribe(clip, reply=True), raw)

    def test_cat_language_outside_spoken_command_stays_literal(self):
        from jarvis import vocab
        for text in ("Tell Mum to deal with my cats.", "How should I deal with my cats?",
                     "Deal with my cats while I'm away."):
            self.assertEqual(vocab.correct_spoken(text), text)
        self.assertEqual(vocab.correct("Deal with my cats."), "Deal with my cats.")

    def test_owner_answer_is_bound_to_the_visible_question(self):
        from concurrent.futures import Future
        answer = Future()
        session = {"pending": (["incoming", "token"], answer), "request_id": "current"}
        with patch.object(auto_reply, "_chats", {"Friend": session}):
            auto_reply.owner_reply("old", "wrong")
            self.assertFalse(answer.done())
            auto_reply.owner_reply("current", "after school", True)
            self.assertEqual(answer.result()[1:], ("after school", True))

    def test_group_with_matching_name_cannot_receive_a_delegated_send(self):
        from jarvis import wa_access
        from test_whatsapp_reopen import ChatWindow
        class Group(ChatWindow):
            def text(self, element, attribute):
                if element == "chat" and attribute == "AXDescription":
                    return "Messages in group chat Example"
                return super().text(element, attribute)
        with patch.object(wa_access, "screen_locked", return_value=False), \
             patch.object(wa_access, "Tree", return_value=Group(True)), \
             patch.object(wa_access.subprocess, "check_output", return_value=b"42"), \
             patch.object(wa_access, "_write_field") as write:
            self.assertEqual(wa_access.send("Example", "hi", None, direct_only=True), "direct chat not verified")
            write.assert_not_called()
