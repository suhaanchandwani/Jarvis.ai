import unittest
from unittest.mock import Mock, patch

from jarvis import calling, intent


class CallTests(unittest.TestCase):
    def test_dial_uses_verified_full_whatsapp_label(self):
        with patch.object(calling, "focus_active", return_value=False), \
             patch.object(calling, "_load_saved", return_value={}), \
             patch.object(calling.whatsapp, "_named_chat", return_value="ready Example 😘"), \
             patch.object(calling, "_control", return_value="pressed") as dial:
            calling.place("example")
        dial.assert_called_once_with("dial", "Example 😘")

    def test_failed_literal_chat_search_uses_only_exact_saved_contact(self):
        exact = {"name": "Example", "nickname": "", "phones": [], "emails": []}
        longer = {"name": "Example Longer"}
        with patch.object(calling, "focus_active", return_value=False), \
             patch.object(calling, "_load_saved", return_value={}), \
             patch.object(calling.whatsapp, "_named_chat", return_value="missing"), \
             patch.object(calling, "osascript", side_effect=[(True, longer["name"]), (True, longer["name"] + "\n" + exact["name"])]), \
             patch.object(calling.whatsapp, "_send_to", return_value="ready") as number, \
             patch.object(calling, "_control", return_value="pressed") as dial:
            self.assertIn("need a unique", calling.place("Example"))
            dial.assert_not_called()
            self.assertIn("Requested", calling.place("Example"))
            number.assert_called_once_with("Example", "", person=exact, search_first=False)
            dial.assert_called_once_with("dial", "Example")

    def test_missing_chat_bounds_contacts_lookup_before_dial(self):
        with patch.object(calling.whatsapp, "_named_chat", return_value="missing"), \
             patch.object(calling, "osascript", return_value=(False, "timed out")) as lookup:
            name, error = calling._prepare_chat("Example", "Example", ())
        self.assertIsNone(name)
        self.assertIn("Contacts did not respond", error)
        self.assertEqual(lookup.call_count, 1)
        self.assertEqual(lookup.call_args.kwargs["timeout"], 4)

    def test_alert_warms_voice_during_chat_lookup_and_closes_it_on_failure(self):
        events = []
        from contextlib import contextmanager

        @contextmanager
        def warm(output):
            events.append(("warm", output))
            try:
                yield Mock()
            finally:
                events.append(("close", output))

        def lookup(contact, name, family):
            events.append(("lookup", name))
            return None, "No verified chat"

        with patch.object(calling, "focus_active", return_value=False), \
             patch.object(calling, "_load_saved", return_value={}), \
             patch.object(calling, "_alert_devices", return_value=[("Mic", "Output")]), \
             patch.object(calling.tts, "kokoro_output", warm), \
             patch.object(calling, "_prepare_chat", lookup), \
             patch.object(calling, "_control", side_effect=AssertionError("unexpected dial")):
            self.assertEqual(calling.place("Example", "Hello"), "No verified chat")
        self.assertEqual(events, [("warm", "Output"), ("lookup", "Example"), ("close", "Output")])

    def test_natural_alert_question_and_instruction(self):
        for words in ("alert Example where is he", "alert Example and ask him where he is"):
            self.assertEqual(intent.parse(words),
                             ("_call", {"contact": "Example", "announcement": "Where are you?"}))
        self.assertEqual(intent.parse("alert Example and tell him to come downstairs"),
                         ("_call", {"contact": "Example", "announcement": "Please come downstairs"}))

    def test_alert_exits_early_if_whatsapp_never_opens_a_call_window(self):
        voice = Mock()
        with patch.object(calling, "_control", return_value="unavailable") as control, \
             patch.object(calling.time, "sleep"):
            self.assertIn("did not open", calling._announce("Example", "Test", "Mic", voice, output="Loopback"))
        self.assertEqual(control.call_count, 12)
        voice.say.assert_not_called()

    def test_verified_chat_prefers_voice_call_menu(self):
        from jarvis import wa_access

        tree = Mock()
        tree.__enter__ = Mock(return_value=tree)
        tree.__exit__ = Mock(return_value=False)
        tree.elements.return_value = ("toolbar", "chat", "menu")
        values = {
            ("toolbar", "AXIdentifier"): "NavigationBar_CallButton",
            ("toolbar", "AXDescription"): "Start voice call with Example",
            ("chat", "AXIdentifier"): "ChatMessagesTableView",
            ("chat", "AXDescription"): "Messages in chat with Example",
            ("menu", "AXIdentifier"): "voice_call",
            ("menu", "AXRole"): "AXMenuItem",
        }
        tree.text.side_effect = lambda element, key: values.get((element, key), "")
        with patch.object(wa_access, "Tree", return_value=tree), \
             patch.object(wa_access, "_boolean_value", return_value=True), \
             patch.object(wa_access, "screen_locked", return_value=False), \
             patch("jarvis.whatsapp._whatsapp_pid", return_value=42), \
             patch.object(wa_access, "press", return_value=0) as press:
            self.assertEqual(wa_access.call_control("dial", "Example"), "pressed")
        self.assertEqual(press.call_args.args[0], "menu")

    def test_disappearing_ringing_window_reports_ended_without_speech(self):
        voice = Mock()
        with patch.object(calling, "_control", side_effect=["waiting", "unavailable", "unavailable", "unavailable"]), \
             patch.object(calling.time, "sleep"):
            self.assertIsNone(calling._announce("Example", "Test", "Mic", voice, output="Loopback"))
        voice.say.assert_not_called()

    def test_explicit_commands(self):
        self.assertEqual(intent.parse("Hey Jarvis, call Mum on WhatsApp"), ("_call", {"contact": "Mum"}))
        self.assertEqual(intent.parse("alert Pops to come downstairs"),
                         ("_call", {"contact": "Pops", "announcement": "Please come downstairs"}))
        self.assertEqual(intent.parse("alert Mum")[0], "_say")
        for words in ("text Mum saying alert Pops to come downstairs", "don't alert Pops to come downstairs"):
            self.assertNotEqual((intent.parse(words) or (None,))[0], "_call")

    @patch.object(calling, "focus_active", return_value=False)
    @patch.object(calling, "_load_saved", return_value={"mum": "Mum"})
    @patch.object(calling.whatsapp, "_named_chat", return_value="ambiguous chat")
    def test_mom_uses_unique_saved_contact_when_chats_share_name(self, lookup, *_):
        person = {"name": "Mum", "nickname": "", "phones": [], "emails": []}
        with patch.object(calling.whatsapp, "_EXACT_CHATS", set()), \
             patch.object(calling, "osascript", return_value=(True, "Mum")), \
             patch.object(calling.whatsapp, "_send_to", return_value="ready") as open_number, \
             patch.object(calling, "_control", return_value="pressed") as dial:
            self.assertIn("to Mum", calling.place("Mom"))
        lookup.assert_called_once_with("Mum", "", for_call=True)
        open_number.assert_called_once_with("Mum", "", person=person, search_first=False)
        dial.assert_called_once_with("dial", "Mum")

    @patch.object(calling, "focus_active", return_value=False)
    @patch.object(calling, "_load_saved", return_value={})
    @patch.object(calling.whatsapp, "_named_chat", return_value="ready")
    @patch.object(calling, "_control", return_value="pressed")
    def test_plain_call_only_dials(self, control, *_):
        with patch.object(calling.tts, "kokoro_output") as speech:
            calling.place("Example")
        control.assert_called_once_with("dial", "Example")
        speech.assert_not_called()

    @patch.object(calling, "focus_active", return_value=False)
    @patch.object(calling, "_load_saved", return_value={})
    @patch.object(calling, "_alert_devices", return_value=[])
    def test_alert_needs_audio_route_before_dial(self, *_):
        with patch.object(calling, "_control") as control:
            self.assertIn("Sokuji", calling.place("Example", "Please come downstairs"))
        control.assert_not_called()

    @patch.object(calling, "focus_active", return_value=False)
    @patch.object(calling, "_load_saved", return_value={})
    @patch.object(calling, "_alert_devices", return_value=[("SokujiVirtualAudio", "SokujiVirtualAudio Output")])
    def test_timed_out_alert_sends_original_text_after_hanging_up_and_restoring_mic(self, *_):
        events = []

        def send(name, body, **options):
            events.append("message" if body else "prepare")
            if body:
                self.assertEqual((name, body, options),
                                 ("Example 😘", "Please come downstairs", {"direct_only": True}))
                return "WhatsApp message sent to Example 😘."
            return "ready Example 😘"

        statuses = iter(["device Original Mic", "selected", "pressed", "waiting", "waiting", "ended", "restored"])

        def control(action, target):
            events.append(action)
            return next(statuses)

        with patch.object(calling, "_control", side_effect=control), \
             patch.object(calling.whatsapp, "_named_chat", side_effect=send), \
             patch.object(calling.time, "monotonic", side_effect=[0, 1, 46]), \
             patch.object(calling.time, "sleep"), \
             patch.object(calling, "_keep_awake"), \
             patch.object(calling.tts, "kokoro_output") as speech:
            speech.return_value.__enter__.return_value.failed = False
            self.assertEqual(calling.place("Example", "Please come downstairs"),
                             "Example 😘 didn't answer, so I sent your alert on WhatsApp.")
        speech.return_value.__enter__.return_value.say.assert_not_called()
        self.assertEqual(events, ["prepare", "route", "microphone", "dial", "connected",
                                  "connected", "end", "restore", "message"])

    def test_last_poll_delivers_alert_if_the_recipient_just_answered(self):
        voice = Mock()
        with patch.object(calling, "_control", side_effect=["waiting", "connected", "selected", "ready", "ended"]) as control, \
             patch.object(calling.time, "monotonic", side_effect=[0, 44.9]), \
             patch.object(calling.time, "sleep"), patch.object(calling, "_listen_reply", return_value=None):
            self.assertIn("played your alert", calling._announce("Example", "Test", "Mic", voice, output="Loopback"))
        voice.say.assert_called_once()
        self.assertEqual([args.args[0] for args in control.call_args_list],
                         ["connected", "connected", "microphone", "unmute", "end"])

    def test_reconnecting_call_does_not_trigger_the_unanswered_text(self):
        voice = Mock()
        with patch.object(calling, "_control", side_effect=[
                "waiting", "interrupted", "unavailable", "unavailable", "unavailable", "ended"
             ]), patch.object(calling.time, "monotonic", side_effect=[0, 1, 2, 3, 4, 46]), \
             patch.object(calling.time, "sleep"):
            self.assertIn("wasn't spoken", calling._announce("Example", "Test", "Mic", voice, output="Loopback"))
        voice.say.assert_not_called()

    def test_missed_alert_does_not_claim_an_unverified_send(self):
        with patch.object(calling, "focus_active", return_value=False), \
             patch.object(calling.whatsapp, "_named_chat", return_value="ambiguous chat") as send:
            self.assertIn("didn't send", calling._message_unanswered_alert("Example", "Test"))
        send.assert_called_once_with("Example", "Test", direct_only=True)

    def test_alert_does_not_text_after_a_technical_call_failure(self):
        with patch.object(calling, "focus_active", return_value=False), \
             patch.object(calling, "_load_saved", return_value={}), \
             patch.object(calling, "_alert_devices", return_value=[("Mic", "Output")]), \
             patch.object(calling, "_keep_awake"), \
             patch.object(calling.time, "sleep"), \
             patch.object(calling.tts, "kokoro_output") as speech, \
             patch.object(calling.whatsapp, "_named_chat", return_value="ready Example") as chat, \
             patch.object(calling, "_control", side_effect=[
                 "device Original Mic", "selected", "pressed", "waiting", "failed", "restored"
             ]):
            speech.return_value.__enter__.return_value.failed = False
            self.assertIn("ended before", calling.place("Example", "Test"))
        chat.assert_called_once_with("Example", "", for_call=True)

    def test_answered_alert_plays_once_into_virtual_device(self):
        voice = Mock()
        audio = (b"audio", 48000)
        events = []
        statuses = iter(["connected", "selected", "ready", "ended"])

        def control(action, target):
            events.append(action)
            return next(statuses)

        def transcribe(*data):
            self.assertEqual(data, audio)
            events.append("transcribe")
            return "Yes."

        with patch.object(calling, "_control", side_effect=control), \
             patch.object(calling, "_listen_reply", return_value=audio), \
             patch.object(calling, "_save_reply"), \
             patch.object(calling, "_transcribe_reply", side_effect=transcribe):
            self.assertEqual(calling._announce("Example", "Please come downstairs",
                                              "SokujiVirtualAudio", voice, output="Loopback"),
                             "Example replied, “Yes.”")
        self.assertEqual(events, ["connected", "microphone", "unmute", "end", "transcribe"])
        voice.say.assert_called_once()
        self.assertEqual(voice.say.call_args.args, ("This is Jarvis. Please come downstairs",))
        self.assertTrue(callable(voice.say.call_args.kwargs["should_stop"]))

    @patch.object(calling, "focus_active", return_value=False)
    @patch.object(calling, "_load_saved", return_value={})
    @patch.object(calling.whatsapp, "_named_chat", return_value="ready")
    @patch.object(calling, "_alert_devices", return_value=[("BlackHole 2ch", "BlackHole 2ch")])
    def test_driver_visible_only_to_macos_does_not_dial(self, *_):
        with patch.object(calling.tts, "kokoro_output"), \
             patch.object(calling, "_control", return_value="unavailable") as control:
            self.assertIn("WhatsApp cannot select", calling.place("Example", "Come downstairs"))
        control.assert_called_once_with("route", "BlackHole 2ch")

    def test_current_whatsapp_window_requires_remote_participant(self):
        from jarvis import wa_access

        values = {
            ("window", "AXTitle"): "Example - WhatsApp voice call",
            ("surface", "AXIdentifier"): "Calling_Window",
            ("leave", "AXRole"): "AXButton",
            ("leave", "AXDescription"): "leave call",
            ("mic", "AXRole"): "AXButton",
            ("mic", "AXDescription"): "mute on",
            ("participant", "AXIdentifier"): "CallUI_ParticipantAudioCell",
        }
        tree = Mock()
        tree.text.side_effect = lambda element, key: values.get((element, key), "")
        tree.children.side_effect = lambda element: (
            ["surface", "leave", "mic", "participant"] if element == "window" else []
        )
        self.assertEqual(wa_access._call_window(tree, "window", "example"), ("leave", "unknown", "mic", None))
        values["participant", "AXDescription"] = "Example is speaking"
        self.assertEqual(wa_access._call_window(tree, "window", "example"), ("leave", "connected", "mic", None))
        self.assertEqual(wa_access._call_window(tree, "window", "example 😘")[1], "connected")
        values["participant", "AXDescription"] = ""
        values["surface", "AXIdentifier"] = "CallUI_HeaderViewSubtitle"
        values["surface", "AXValue"] = "Elapsed time 0:15"
        self.assertEqual(wa_access._call_window(tree, "window", "example 😘")[1], "connected")
        values["surface", "AXValue"] = "Call ended"
        self.assertEqual(wa_access._call_window(tree, "window", "example")[1], "ended")
        values["surface", "AXValue"] = "No answer"
        self.assertEqual(wa_access._call_window(tree, "window", "example")[1], "unanswered")
        values["surface", "AXValue"] = "Call failed"
        self.assertEqual(wa_access._call_window(tree, "window", "example")[1], "failed")
        values["surface", "AXValue"] = "No answer"
        tree.children.side_effect = lambda element: ["surface"] if element == "window" else []
        self.assertEqual(wa_access._call_window(tree, "window", "example"), (None, "unanswered", None, None))
        self.assertIsNone(wa_access._call_window(tree, "window", "different"))

    def test_unclear_reply_is_saved_in_original_format_and_replayed(self):
        import tempfile
        import wave
        from pathlib import Path

        audio = (b"\x01\x00" * 480, 48000)
        with tempfile.TemporaryDirectory() as temp:
            recording = Path(temp) / "last-alert-reply.wav"
            with patch.object(calling, "_REPLY_PATH", recording), \
                 patch.object(calling, "_control", side_effect=["connected", "selected", "ready", "ended"]), \
                 patch.object(calling, "_listen_reply", return_value=audio), \
                 patch.object(calling, "_transcribe_reply", side_effect=RuntimeError), \
                 patch.object(calling, "run", return_value=Mock(returncode=0)) as player:
                self.assertIn("played the recording", calling._announce("Example", "Hi", "Mic", Mock(), output="Loopback"))
                self.assertIn("latest recorded alert reply", intent.handle("play the last alert reply"))
            with wave.open(str(recording), "rb") as wav:
                self.assertEqual(wav.getframerate(), audio[1])
                self.assertEqual(wav.readframes(wav.getnframes()), audio[0])
            self.assertEqual(player.call_count, 2)
            player.assert_called_with(["/usr/bin/afplay", str(recording)], timeout=10)

    def test_mac_lock_while_ringing_reports_cause_and_skips_speech(self):
        voice = Mock()
        with patch.object(calling, "_control", return_value="locked"):
            self.assertIn("Mac locked", calling._announce("Example", "Test", "Mic", voice, output="Loopback"))
        voice.say.assert_not_called()


    def test_unavailable_capture_still_leaves_five_seconds(self):
        from types import SimpleNamespace

        device = SimpleNamespace(PortAudioError=OSError, RawInputStream=Mock())
        with patch.dict("sys.modules", {"sounddevice": device}), \
             patch.object(calling, "_control", return_value="unavailable"), \
             patch.object(calling.time, "monotonic", side_effect=[20, 20]), \
             patch.object(calling.time, "sleep") as sleep:
            self.assertIsNone(calling._listen_reply("Example", "Mic", "Loopback"))
        sleep.assert_called_once_with(5)
        device.RawInputStream.assert_not_called()
