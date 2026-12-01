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
