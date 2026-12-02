import unittest
from unittest.mock import Mock, patch

from jarvis import wa_access


class ChatWindow:
    app = "whatsapp"

    def __init__(self, visible):
        self.visible = visible

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def elements(self):
        return ("window", "chat", "composer") if self.visible else ()

    def text(self, element, attribute):
        return {
            ("window", "AXRole"): "AXWindow",
            ("chat", "AXRole"): "AXGroup",
            ("chat", "AXDescription"): "Messages in chat with Example",
            ("composer", "AXRole"): "AXTextArea",
            ("composer", "AXIdentifier"): "ChatBar_ComposerTextView",
        }.get((element, attribute), "")


class WhatsAppReopenTests(unittest.TestCase):
    def setUp(self):
        locked = patch.object(wa_access, "screen_locked", return_value=False)
        self.screen_locked = locked.start()
        self.addCleanup(locked.stop)

    def test_search_replaces_text_when_ax_silently_ignores_write(self):
        tree = Mock()
        tree.text.return_value = ""
        tree.attr.return_value = 42
        post = Mock()
        with patch.object(wa_access, "set_attr", return_value=0), \
             patch.object(wa_access, "equal", return_value=True):
            self.assertTrue(wa_access._write_field(tree, 42, 7, "Example", post, replace=True))
        self.assertEqual(post.call_args_list, [unittest.mock.call(7, 0, True),
                                               unittest.mock.call(7, 0, text="Example")])

    def test_locked_session_never_opens_or_types_into_a_chat(self):
        self.screen_locked.return_value = True
        post = Mock()
        with patch.object(wa_access.subprocess, "check_output", return_value=b"42"), \
             patch.object(wa_access, "Tree") as tree:
            self.assertEqual(wa_access.send("Example", "test", post), "screen locked")
        tree.assert_not_called()
        post.assert_not_called()

    def test_unread_badge_preserves_exact_chat_identity(self):
        self.assertEqual(wa_access._chat_label("Example, 2 unread messages"), "Example")
        self.assertNotEqual(wa_access._chat_label("Example Two, 2 unread messages"), "Example")

    def test_send_requires_new_outgoing_evidence_and_cleared_draft(self):
        class Chat(ChatWindow):
            def __init__(self, draft, copies):
                super().__init__(True)
                self.draft = draft
                self.bubbles = ["bubble%d" % i for i in range(copies)]

            def elements(self):
                return (*super().elements(), "send", *self.bubbles)

            def text(self, el, key):
                if el in self.bubbles:
                    return {"AXRole": "AXStaticText",
                            "AXDescription": "Your message, hello, 10:30 pm, Sent to Example, Sent"}.get(key, "")
                return {("composer", "AXValue"): self.draft,
                        ("send", "AXRole"): "AXButton",
                        ("send", "AXIdentifier"): "ChatBar_SendButton"}.get((el, key), super().text(el, key))

        for copies, expected in [(1, "unverified"), (2, "sent")]:
            with self.subTest(copies=copies), \
                 patch.object(wa_access.subprocess, "check_output", return_value=b"42"), \
                 patch.object(wa_access.time, "monotonic", side_effect=[0, 1, 2, 3, 16]), \
                 patch.object(wa_access.time, "sleep"), \
                 patch.object(wa_access, "Tree", side_effect=[Chat("", 1), Chat("hello", 1), Chat("", copies)]), \
                 patch.object(wa_access, "_write_field", return_value=True) as write, \
                 patch.object(wa_access, "press", return_value=0) as press:
                self.assertEqual(wa_access.send("Example", "hello", Mock()), expected)
                write.assert_called_once()
                press.assert_called_once()

    def test_reopens_running_app_with_no_window_before_preparing_chat(self):
        post = Mock()
        with patch.object(wa_access.subprocess, "check_output", return_value=b"42"), \
             patch.object(wa_access.subprocess, "run") as reopen, \
             patch.object(wa_access.time, "monotonic", side_effect=[0, 0, 1.1, 1.4]), \
             patch.object(wa_access.time, "sleep"), \
             patch.object(wa_access, "Tree", side_effect=[ChatWindow(False), ChatWindow(True)]):
            self.assertEqual(wa_access.send("Example", "", post), "ready")
        reopen.assert_called_once()
        self.assertEqual(reopen.call_args.args[0], ["open", "-g", "-a", "WhatsApp"])
        post.assert_not_called()

    def test_prepares_existing_window_without_reopening(self):
        with patch.object(wa_access.subprocess, "check_output", return_value=b"42"), \
             patch.object(wa_access.subprocess, "run") as reopen, \
             patch.object(wa_access, "Tree", return_value=ChatWindow(True)):
            self.assertEqual(wa_access.send("Example", "", Mock()), "ready")
        reopen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
