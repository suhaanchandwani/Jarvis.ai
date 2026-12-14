import unittest
from unittest.mock import Mock, patch

from jarvis import wa_access, whatsapp


class ChatWindow:
    app = "whatsapp"

    def __init__(self, visible):
        self.visible = visible

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def elements(self):
        return ("window", "heading", "chat", "composer") if self.visible else ()

    def text(self, element, attribute):
        return {
            ("heading", "AXRole"): "AXHeading",
            ("heading", "AXDescription"): "Chats",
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

    def test_incoming_preview_accepts_metadata_after_the_sender(self):
        tree = Mock()
        tree.__enter__ = Mock(return_value=tree)
        tree.__exit__ = Mock(return_value=False)
        tree.elements.return_value = ["incoming", "outgoing"]
        values = {
            "incoming": ("Alex", "See you tomorrow, 9:02 am, Received from Alex, Disappearing message"),
            "outgoing": ("Sam", "See you today, 9:04 am, Sent to Sam, Read"),
        }
        tree.text.side_effect = lambda row, key: {
            "AXRole": "AXButton", "AXDescription": values[row][0], "AXValue": values[row][1],
        }.get(key, "")
        with patch.object(wa_access, "Tree", return_value=tree), \
             patch.object(wa_access.subprocess, "check_output", return_value=b"42"):
            self.assertEqual(wa_access.incoming_previews(), {"Alex": "See you tomorrow"})

    def test_summary_falls_back_to_native_when_system_events_lacks_access(self):
        with patch.object(whatsapp, "_open_app"), patch.object(whatsapp.time, "sleep"), \
             patch.object(whatsapp, "_scrape_chats", return_value="NO_ACCESS"), \
             patch.object(whatsapp.keys, "ax_trusted", side_effect=[True, False]), \
             patch.object(whatsapp, "briefing", return_value="Incoming previews") as briefing:
            self.assertEqual(whatsapp._summarize(""), "Incoming previews")
            self.assertEqual(whatsapp._summarize(""), whatsapp._AX_HELP)
        briefing.assert_called_once_with()

    def test_verified_call_button_can_prepare_chat_with_no_composer(self):
        class CallWindow(ChatWindow):
            def elements(self, *, skip_messages):
                assert skip_messages
                return ("window", "heading", "chat", "call")

            def text(self, element, attribute):
                if element == "call":
                    return {"AXRole": "AXButton", "AXIdentifier": "NavigationBar_CallButton",
                            "AXDescription": "Start voice call with Example"}.get(attribute, "")
                return super().text(element, attribute)

        with patch.object(wa_access, "Tree", return_value=CallWindow(True)), \
             patch.object(wa_access.subprocess, "check_output", return_value=b"42"):
            self.assertEqual(wa_access.send("Example", "", Mock(), for_call=True), "ready Example")

    def test_quit_whatsapp_is_launched_before_chat_preparation(self):
        with patch.object(whatsapp, "_whatsapp_pid", side_effect=[0, 42]), \
             patch.object(whatsapp, "mac_run", return_value=Mock(returncode=0)) as open_app, \
             patch.object(whatsapp.keys, "ensure_poster", return_value="python"), \
             patch.object(wa_access, "send", return_value="ready") as prepare:
            self.assertEqual(whatsapp._named_chat("Example", ""), "ready")
        open_app.assert_called_once_with(["open", "-g", "-a", "WhatsApp"], timeout=12)
        prepare.assert_called_once()

    def test_same_contact_uses_saved_number_after_missing_chat(self):
        person = {"name": "Example"}
        with patch.object(whatsapp, "_named_chat", return_value="missing"), \
             patch.object(whatsapp, "_expand_recipients", return_value=([person], [], [])), \
             patch.object(whatsapp, "_send_to", return_value="sent") as send:
            self.assertEqual(whatsapp._send_phrase("Example", "Test"), "sent")
        send.assert_called_once_with("Example", "Test", person=person, search_first=False)

    def test_updates_search_is_never_written_before_chats_appears(self):
        updates = Mock()
        updates.__enter__ = Mock(return_value=updates)
        updates.__exit__ = Mock(return_value=False)
        updates.elements.return_value = ("window", "menu", "search", "contact")
        updates.text.side_effect = lambda el, key: {
            ("window", "AXRole"): "AXWindow",
            ("menu", "AXRole"): "AXMenuItem",
            ("menu", "AXIdentifier"): "chats",
            ("menu", "AXTitle"): "Chats",
            ("search", "AXRole"): "AXTextField",
            ("search", "AXDescription"): "Search updates",
            ("contact", "AXRole"): "AXButton",
            ("contact", "AXDescription"): "Example",
        }.get((el, key), "")
        post = Mock()
        with patch.object(wa_access.subprocess, "check_output", return_value=b"42"), \
             patch.object(wa_access.time, "sleep"), \
             patch.object(wa_access, "Tree", side_effect=[updates, updates, ChatWindow(True)]), \
             patch.object(wa_access, "_write_field") as write, \
             patch.object(wa_access, "press", return_value=0) as press:
            self.assertEqual(wa_access.send("Example", "", post), "ready")
        press.assert_called_once_with("menu", wa_access.attributes["AXPress"])
        write.assert_not_called()
        post.assert_not_called()

    def test_group_routing_preserves_article_and_never_uses_contacts(self):
        from jarvis import intent

        self.assertEqual(intent.parse("message the Four group chat Hello everyone"),
                         ("check_whatsapp", {"action": "send", "contact": "the Four group chat",
                                             "body": "Hello everyone"}))
        self.assertEqual(intent.parse("Tell the 4 group I am meeting Akash at 7.55 pm"),
                         ("check_whatsapp", {"action": "send", "contact": "the 4 group",
                                             "body": "I am meeting Akash at 7.55 pm"}))
        with patch.object(whatsapp, "_named_chat", return_value="sent") as named, \
             patch.object(whatsapp, "_resolve") as contacts:
            self.assertEqual(whatsapp._send_phrase("the Four group chat", "Hello"), "sent")
        named.assert_called_once_with("the Four", "Hello", require_group=True)
        contacts.assert_not_called()

    def test_group_requires_group_evidence_and_accepts_trailing_punctuation(self):
        class GroupWindow(ChatWindow):
            def elements(self):
                return (*super().elements(), "group_info")

            def attr(self, el, key):
                return 1 if (el, key) == ("group_info", "AXEnabled") else None

            def text(self, el, key):
                return {
                    ("group_info", "AXRole"): "AXMenuItem",
                    ("group_info", "AXIdentifier"): "group_info",
                    ("chat", "AXDescription"): "Messages in chat with Four.",
                }.get((el, key), super().text(el, key))

        with patch.object(wa_access, "Tree", return_value=GroupWindow(True)), \
             patch.object(wa_access.subprocess, "check_output", return_value=b"42"), \
             patch.object(wa_access, "_boolean_value", return_value=True) as enabled:
            self.assertEqual(wa_access.send("the Four", "", Mock(), require_group=True), "ready")
            self.assertEqual(wa_access.send("the 4", "", Mock(), require_group=True), "ready")
            enabled.return_value = False
            self.assertNotEqual(wa_access.send("the Four", "", Mock(), require_group=True), "ready")

    def test_search_belongs_to_chats_navigation_bar(self):
        tree = Mock()
        tree.attr.return_value = "bar"
        tree.children.return_value = ["heading"]
        for label in ["Chats", "Updates", "Communities"]:
            tree.text.side_effect = lambda el, key: {
                ("bar", "AXIdentifier"): "WDSNavigationBar",
                ("heading", "AXRole"): "AXHeading",
                ("heading", "AXDescription"): label,
            }.get((el, key), "")
            self.assertEqual(wa_access._is_chat_search(tree, "search"), label == "Chats")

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
                 patch.object(wa_access.time, "monotonic", side_effect=[0, 1, 2, 3, 3.1, 4, 16]), \
                 patch.object(wa_access.time, "sleep"), \
                 patch.object(wa_access, "Tree", side_effect=[Chat("", 1), Chat("hello", 1),
                                                             Chat("hello", 1), Chat("", copies)]), \
                 patch.object(wa_access, "_write_field", return_value=True) as write, \
                 patch.object(wa_access, "_field_focused", side_effect=[False, True]), \
                 patch.object(wa_access, "press", return_value=0) as press:
                self.assertEqual(wa_access.send("Example", "hello", Mock()), expected)
                write.assert_called_once()
                self.assertEqual([c.args[0] for c in press.call_args_list], ["composer", "send"])

    def test_retypes_ghost_draft_and_waits_for_the_real_send_button(self):
        class Chat(ChatWindow):
            def __init__(self, stage):
                super().__init__(True)
                self.stage = stage

            def elements(self):
                extra = {2: ("send",), 3: ("outgoing",)}.get(self.stage, ())
                return (*super().elements(), *extra)

            def text(self, el, key):
                return {
                    ("composer", "AXValue"): "hello" if self.stage in (1, 2) else "",
                    ("send", "AXRole"): "AXButton",
                    ("send", "AXIdentifier"): "ChatBar_SendButton",
                    ("outgoing", "AXRole"): "AXStaticText",
                    ("outgoing", "AXDescription"): "Your message, hello, 10:30 pm, Sent to Example, Sent",
                }.get((el, key), super().text(el, key))

        post = Mock()
        with patch.object(wa_access.subprocess, "check_output", return_value=b"42"), \
             patch.object(wa_access.time, "sleep"), \
             patch.object(wa_access, "Tree", side_effect=[Chat(i) for i in range(4)]), \
             patch.object(wa_access, "_write_field", return_value=True), \
             patch.object(wa_access, "_field_focused", return_value=True), \
             patch.object(wa_access, "press", return_value=0) as click:
            self.assertEqual(wa_access.send("Example", "hello", post), "sent")
        self.assertEqual([c.args for c in post.call_args_list], [(42, 0, True), (42, 0)])
        self.assertEqual(post.call_args.kwargs, {"text": "hello"})
        click.assert_called_once_with("send", wa_access.attributes["AXPress"])

    def test_background_send_can_use_targeted_return_once_for_a_stalled_draft(self):
        class Chat(ChatWindow):
            def __init__(self, draft):
                super().__init__(True)
                self.draft = draft

            def elements(self):
                return (*super().elements(), "send")

            def text(self, element, key):
                return {
                    ("composer", "AXValue"): self.draft,
                    ("send", "AXRole"): "AXButton",
                    ("send", "AXIdentifier"): "ChatBar_SendButton",
                }.get((element, key), super().text(element, key))

        post = Mock()
        with patch.object(wa_access.subprocess, "check_output", return_value=b"42"), \
             patch.object(wa_access.time, "monotonic", side_effect=[0, 1, 2, 2.1, 3, 3.1, 4, 16]), \
             patch.object(wa_access.time, "sleep"), \
             patch.object(wa_access, "Tree", side_effect=[Chat(""), Chat("hello"), Chat("hello"), Chat("hello")]), \
             patch.object(wa_access, "_write_field", return_value=True), \
             patch.object(wa_access, "_field_focused", return_value=True), \
             patch.object(wa_access, "press", return_value=0) as press:
            self.assertEqual(wa_access.send("Example", "hello", post), "unverified")
        press.assert_called_once_with("send", wa_access.attributes["AXPress"])
        post.assert_called_once_with(42, 36)

    def test_auto_reply_rechecks_history_even_when_sidebar_becomes_draft(self):
        class Chat(ChatWindow):
            def __init__(self, stage, changed):
                super().__init__(True)
                self.stage = stage
                self.changed = changed

            def elements(self):
                extra = {0: (), 1: ("send",), 2: ("outgoing",)}[self.stage]
                return (*super().elements(), "incoming", *extra)

            def text(self, el, key):
                incoming = "different" if self.stage == 1 and self.changed else "later"
                return {
                    ("composer", "AXValue"): "okay" if self.stage == 1 else "",
                    ("send", "AXRole"): "AXButton",
                    ("send", "AXIdentifier"): "ChatBar_SendButton",
                    ("incoming", "AXRole"): "AXStaticText",
                    ("incoming", "AXDescription"): f"{incoming}, 10:30 pm, Received from Example",
                    ("outgoing", "AXRole"): "AXStaticText",
                    ("outgoing", "AXDescription"): "Your message, okay, 10:31 pm, Sent to Example, Sent",
                }.get((el, key), super().text(el, key))

        incoming = ["later", "preview token"]
        for changed, expected in [(False, "sent"), (True, "message changed")]:
            with self.subTest(changed=changed), \
                 patch.object(wa_access.subprocess, "check_output", return_value=b"42"), \
                 patch.object(wa_access.time, "sleep"), \
                 patch.object(wa_access, "Tree", side_effect=[Chat(i, changed) for i in range(3)]), \
                 patch.object(wa_access, "incoming_previews", return_value={"Example": incoming}), \
                 patch.object(wa_access, "preview", return_value="them: later") as preview, \
                 patch.object(wa_access, "_write_field", return_value=True), \
                 patch.object(wa_access, "_field_focused", return_value=True), \
                 patch.object(wa_access, "press", return_value=0) as click:
                self.assertEqual(wa_access.send("Example", "okay", Mock(), incoming=incoming), expected)
                self.assertEqual(click.call_count, int(not changed))
                preview.assert_called_once_with("Example")

    def test_delegation_closes_the_chat_without_closing_its_window(self):
        tree = Mock(app="whatsapp")
        tree.elements.return_value = ("window_close", "chat_close")
        tree.attr.side_effect = lambda el, key: {"AXMenuBar": "menu", "AXEnabled": "enabled"}.get(key)
        tree.text.side_effect = lambda el, key: {
            ("window_close", "AXRole"): "AXMenuItem",
            ("window_close", "AXTitle"): "Close",
            ("chat_close", "AXRole"): "AXMenuItem",
            ("chat_close", "AXTitle"): "Close Chat",
            ("chat_close", "AXIdentifier"): "close_chat",
        }.get((el, key), "")
        with patch.object(wa_access, "_boolean_value", return_value=True), \
             patch.object(wa_access, "press", return_value=0) as press:
            self.assertTrue(wa_access._close_chat(tree))
        press.assert_called_once_with("chat_close", wa_access.attributes["AXPress"])

    def test_single_line_composer_uses_native_edit_events(self):
        post = Mock()
        with patch.object(wa_access, "set_attr") as set_value, \
             patch.object(wa_access, "_field_focused", return_value=True):
            self.assertTrue(wa_access._write_field(Mock(), 42, 99, "hello", post))
        set_value.assert_not_called()
        post.assert_called_once_with(99, 0, text="hello")

    def test_existing_draft_is_never_reused(self):
        chat = ChatWindow(True)
        with patch.object(chat, "text", side_effect=lambda e, k: "hello" if (e, k) == ("composer", "AXValue") else ChatWindow.text(chat, e, k)), \
             patch.object(wa_access.subprocess, "check_output", return_value=b"42"), \
             patch.object(wa_access, "Tree", return_value=chat), \
             patch.object(wa_access, "press") as press:
            post = Mock()
            self.assertEqual(wa_access.send("Example", "hello", post), "another draft is open")
        post.assert_not_called()
        press.assert_not_called()

    def test_followup_in_existing_chat_skips_contacts(self):
        with patch("jarvis.routines.focus_active", return_value=False), \
             patch("jarvis.messages._load_saved", return_value={}), \
             patch("jarvis.auto_reply.excluded", return_value=False), \
             patch("jarvis.auto_reply.watch") as watch, \
             patch.object(whatsapp, "_resolve") as contacts, \
             patch.object(whatsapp, "_named_chat", return_value="WhatsApp message sent to Example.") as send:
            self.assertEqual(whatsapp.check_whatsapp("send", "Example", "hello", follow_up=True),
                             "WhatsApp message sent to Example.")
        contacts.assert_not_called()
        send.assert_called_once_with("Example", "hello", leave=True)
        watch.assert_called_once_with("Example", "hello")

    def test_named_send_uses_one_request(self):
        with patch.object(whatsapp, "_launch_app"), \
             patch.object(whatsapp.keys, "ensure_poster", return_value="python"), \
             patch.object(wa_access, "send", return_value="sent") as send:
            self.assertEqual(whatsapp._named_chat("Example", "hello"), "WhatsApp message sent to Example.")
        send.assert_called_once()
        self.assertEqual(send.call_args.args[:2], ("Example", "hello"))

    def test_focuses_verified_composer_before_retrying_write(self):
        chat = ChatWindow(True)
        with patch.object(wa_access.subprocess, "check_output", return_value=b"42"), \
             patch.object(wa_access.time, "monotonic", side_effect=[0, 1, 2, 16]), \
             patch.object(wa_access.time, "sleep"), \
             patch.object(wa_access, "Tree", return_value=chat), \
             patch.object(wa_access, "_write_field", side_effect=[False, True]) as write, \
             patch.object(wa_access, "press", return_value=0) as press:
            self.assertEqual(wa_access.send("Example", "Test", Mock()), "draft could not be sent")
        self.assertEqual(write.call_count, 2)
        press.assert_called_once_with("composer", wa_access.attributes["AXPress"])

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
