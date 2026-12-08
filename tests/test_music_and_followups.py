import unittest
from unittest.mock import Mock, call, patch

from jarvis import auto_reply, intent, music, vocab, wa_access


class CommandTests(unittest.TestCase):
    def test_sleeping_is_a_message_and_ping_is_an_easter_egg(self):
        with patch.object(intent, "call_tool", return_value="WhatsApp message sent to Alex.") as call:
            self.assertEqual(intent.handle("ask Alex if he is sleeping"), "Ok.")
        self.assertEqual(call.call_args.args[0], "check_whatsapp")
        self.assertEqual(intent.handle("ping"), "Pong.")

    def test_saved_speech_names_require_no_contacts_automation(self):
        with patch("jarvis.messages._load_saved", return_value={"alex": "Alex Example"}), \
             patch("jarvis.mac.osascript", side_effect=AssertionError("Contacts automation")):
            self.assertIn("Alex Example", vocab.contact_names())
            self.assertEqual(vocab.correct("What is the weather?"), "What is the weather?")

    def test_previous_song_skips_title_correction(self):
        with patch.object(music, "closest_title", side_effect=AssertionError("title search")):
            self.assertEqual(vocab.correct("play the previous song"), "play the previous song")
        self.assertEqual(intent.parse("play the previous song"), ("control_music", {"action": "previous"}))

    def test_cold_title_correction_does_not_query_music(self):
        with patch.object(music, "_SONG_CACHE", []), patch.object(music, "osascript") as script:
            self.assertIsNone(music.closest_title("Example"))
        script.assert_not_called()


class FollowUpTests(unittest.TestCase):
    def test_vague_answer_to_time_question_gets_a_relevant_followup(self):
        with patch.object(auto_reply.requests, "post") as model:
            self.assertEqual(
                auto_reply._draft([("me", "when are you coming back?")], "later"),
                ("reply", "roughly what time?"),
            )
        model.assert_not_called()

    def test_activity_in_another_app_does_not_take_over_whatsapp(self):
        with patch.object(wa_access, "_idle", return_value=0), \
             patch("jarvis.mac.osascript", return_value=(True, "com.apple.Music")) as script:
            self.assertFalse(wa_access.owner_returned(wa_access.time.monotonic() - 1))
            script.return_value = (True, "net.whatsapp.WhatsApp")
            self.assertTrue(wa_access.owner_returned(wa_access.time.monotonic() - 1))

    def test_draft_stays_pending_and_continues_after_verified_send(self):
        session = {"started": 1, "history": [("me", "when are you back?")], "seen": set()}
        preview = ["later", "token"]
        with patch.object(auto_reply, "_chats", {"Alex": session}), \
             patch.object(auto_reply, "_next_poll", 0), \
             patch.object(auto_reply, "owner_returned", return_value=False), \
             patch.object(auto_reply, "_unread", return_value=preview), \
             patch.object(auto_reply, "_answer", return_value=None), \
             patch.object(auto_reply.threading, "Thread"), \
             patch("jarvis.routines.focus_active", return_value=False), \
             patch("jarvis.whatsapp._whatsapp_pid", return_value=42), \
             patch("jarvis.whatsapp._named_chat", return_value="WhatsApp message sent to Alex.") as send:
            auto_reply.poll()
            _, future = session["drafting"]
            self.assertFalse(future.done())
            send.assert_not_called()
            future.set_result(("reply", "roughly what time?"))
            auto_reply._next_poll = 0
            auto_reply.poll()
            send.assert_called_once()
        self.assertEqual(session["history"][-2:], [("them", "later"), ("me", "roughly what time?")])


class MusicVerificationTests(unittest.TestCase):
    def test_play_peaches_uses_feature_credit_in_favourites_before_other_sources(self):
        name = "Peaches (feat. Daniel Caesar & GIVĒON)"
        rows = f"1\t{name}\tJustin Bieber"
        with patch.object(music, "_open_music", return_value=True), \
             patch.object(music, "_favourite_names", return_value=["Favourite Songs"]), \
             patch.object(music, "osascript", return_value=(True, rows)), \
             patch.object(music, "_playing_line", return_value=""), \
             patch.object(music, "_current_playlist", side_effect=AssertionError("another playlist")), \
             patch.object(music, "_catalog_play", side_effect=AssertionError("catalog fallback")), \
             patch.object(music, "_start_playlist_row", return_value="Playing Peaches") as start:
            self.assertEqual(intent.handle("play Peaches"), "Playing Peaches.")
        start.assert_called_once_with("Favourite Songs", 1, name, "Justin Bieber", "from your favourite songs")

    def test_named_track_is_not_rewritten_to_a_cached_title_or_contact(self):
        with patch.object(vocab, "contact_names", side_effect=AssertionError("contacts lookup")), \
             patch.object(music, "_SONG_CACHE", ["Peaches Remix"]):
            self.assertEqual(vocab.correct("Play Peaches"), "Play Peaches")

    def test_unreadable_favourites_prevents_speculative_playback(self):
        with patch.object(music, "_open_music", return_value=True), \
             patch.object(music, "_favourite_names", return_value=["Favourite Songs"]), \
             patch.object(music, "osascript", return_value=(False, "timed out")), \
             patch.object(music, "_catalog_play", side_effect=AssertionError("catalog fallback")):
            self.assertIn("couldn't read Favourite Songs", music.control_music("play", "Peaches"))

    def test_missing_favourite_can_still_play_a_catalog_track(self):
        with patch.object(music, "_favourite_names", return_value=["Favourite Songs"]), \
             patch.object(music, "_play_in_favourites", return_value=""), \
             patch.object(music, "_current_playlist", return_value=""), \
             patch.object(music, "_play_library_search", return_value=""), \
             patch.object(music, "_catalog_play", return_value="Playing Example by Artist") as catalog:
            self.assertEqual(music._play_search("Example by Artist"), "Playing Example by Artist")
            catalog.assert_called_once_with("Example by Artist", "Example", "Artist")

    def test_queue_commands_use_distinct_music_controls(self):
        from jarvis import keys

        with patch.object(music, "_open_music", return_value=True), \
             patch.object(music, "_favourite_names", return_value=["Favourite Songs"]), \
             patch.object(music, "_current_playlist", return_value="Favourite Songs"), \
             patch.object(music, "_best_in_playlist", return_value=(12, "Princess", "Drake")), \
             patch.object(music, "_reveal_for_queue", return_value=True), \
             patch.object(music, "_selection_is", return_value=True), \
             patch.object(music, "_front_app", side_effect=AssertionError("background command")), \
             patch.object(keys, "ask", return_value="ok") as press:
            self.assertIn("to the queue", intent.handle("add Princess to the queue"))
            self.assertIn("to Play Next", intent.handle("play Princess next"))
        self.assertEqual(press.call_args_list, [call("add-queue", timeout=12), call("play-next", timeout=12)])

    def test_explicit_foreground_queue_restores_previous_app(self):
        with patch.object(music, "_open_music", return_value=True), \
             patch.object(music, "_front_app", side_effect=["com.apple.Safari", "com.apple.Music", "com.apple.Music"]), \
             patch.object(music, "mac_run", return_value=Mock(returncode=0)) as launch, \
             patch.object(music, "_add_to_queue", return_value="Added Princess") as queue:
            self.assertEqual(intent.handle("add Princess to the queue with Music in front"), "Added Princess")
        queue.assert_called_once_with("princess", prefer_next=False)
        self.assertEqual(launch.call_args_list, [
            call(["open", "-a", "Music"], timeout=5),
            call(["open", "-b", "com.apple.Safari"], timeout=5),
        ])

    def test_music_row_matches_album_and_artist_label(self):
        from jarvis.key_helper import _music_row_has_artist

        tree = Mock()
        tree.text.side_effect = lambda _, key: {
            "AXIdentifier": "secondaryLine", "AXValue": "MAID OF HONOUR – Drake"
        }.get(key, "")
        self.assertTrue(_music_row_has_artist(tree, ["field"], "Drake"))
        self.assertFalse(_music_row_has_artist(tree, ["field"], "Another Drake"))
        self.assertFalse(_music_row_has_artist(tree, ["field"], "MAID OF HONOUR"))

    def test_queue_retries_reveal_when_now_playing_obstructs_track_list(self):
        from jarvis import keys

        with patch.object(music, "_favourite_names", return_value=["Favourite Songs"]), \
             patch.object(music, "_current_playlist", return_value="Favourite Songs"), \
             patch.object(music, "_best_in_playlist", return_value=(12, "Princess", "Drake")), \
             patch.object(music, "_reveal_for_queue", side_effect=[False, True]) as reveal, \
             patch.object(music, "_queue_named", return_value="Added Princess") as queue, \
             patch.object(keys, "ask", return_value="ok") as press:
            self.assertEqual(music._add_to_queue("Princess", prefer_next=False), "Added Princess")
        self.assertEqual(reveal.call_count, 2)
        press.assert_called_once_with("music-browser", timeout=8)
        queue.assert_called_once_with("Princess", "Drake", prefer_next=False)

    def test_disabled_song_menu_retries_with_verified_track_context(self):
        from jarvis import keys
        import json

        with patch.object(music, "_selection_is", return_value=True), \
             patch.object(keys, "ask", side_effect=["disabled", "ok"]) as queue:
            self.assertEqual(music._queue_named("Too Good", "Drake", prefer_next=False),
                             "Added Too Good by Drake to the queue.")
        command = queue.call_args.args[0]
        self.assertEqual(json.loads(command.removeprefix("queue-catalog ")),
                         ["Too Good", None, False, "Drake"])

    def test_favourites_restarts_at_first_playlist_row(self):
        with patch.object(music, "_open_music", return_value=True), \
             patch.object(music, "_favourite_names", return_value=["Favorite Songs"]), \
             patch.object(music, "osascript", return_value=(True, "Top Song\tArtist")), \
             patch.object(music, "_start_playlist_row", return_value="Playing Top Song") as start:
            self.assertEqual(music.control_music("favourites"), "Playing Top Song")
        start.assert_called_once_with("Favorite Songs", 1, "Top Song", "Artist",
                                      "from your favourite songs")

    def test_play_waits_for_music_window_after_opening(self):
        with patch.object(music, "osascript", side_effect=[(True, "false"), (True, "true")]), \
             patch.object(music, "mac_run") as open_app, \
             patch.object(music, "_play_search", return_value="Playing Example") as play:
            open_app.return_value.returncode = 0
            self.assertEqual(music.control_music("play_song", "Example"), "Playing Example")
        open_app.assert_called_once_with(["open", "-g", "-a", "Music"], timeout=8)
        play.assert_called_once_with("Example", "song")

    def test_same_title_by_wrong_artist_is_rejected(self):
        self.assertEqual(music._track_score("Nightcrawler", "Duke Dumont", "Nightcrawler", "Travis Scott"), -1)
        self.assertFalse(music._playing_matches("Playing Nightcrawler by Duke Dumont", "Nightcrawler", "Travis Scott"))
        self.assertTrue(music._playing_matches("Playing Nightcrawler by Travis Scott", "Nightcrawler", "Travis Scott"))

    def test_queue_rejects_same_title_by_another_artist(self):
        with patch.object(music, "osascript", return_value=(True, "Peaches\tOther Artist")), \
             patch.object(music.time, "sleep"), patch("jarvis.keys.ask") as queue:
            self.assertIn("couldn't select", music._queue_named("Peaches", "Justin Bieber"))
            queue.assert_not_called()

    def test_title_in_artist_name_does_not_confirm_playback(self):
        self.assertFalse(music._playing_matches("Playing Another Track by A-ha", "A-ha"))

    def test_favourites_only_search_does_not_fall_back_to_catalog(self):
        with patch.object(music, "_open_music", return_value=True), \
             patch.object(music, "_favourite_names", return_value=["Favorite Songs"]), \
             patch.object(music, "_play_in_favourites", return_value=""), \
             patch.object(music, "_catalog_play") as catalog:
            self.assertIn("in your favourite songs", music.control_music("play_song", "Example from my favourites"))
        catalog.assert_not_called()


class PhoneQueueTests(unittest.TestCase):
    def test_expired_request_is_discarded(self):
        from jarvis import phone
        import queue

        with patch.object(phone, "_inbox", queue.Queue()):
            self.assertIn("expired", phone.submit("send a message", timeout=0))
            self.assertIsNone(phone.poll())


if __name__ == "__main__":
    unittest.main()
