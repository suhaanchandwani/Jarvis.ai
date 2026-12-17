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
    def test_conversation_instruction_is_not_message_text(self):
        self.assertEqual(intent.parse("tell Alex that I am not and keep on talking to him"),
                         ("check_whatsapp", {"action": "send", "contact": "Alex",
                                             "body": "I am not", "follow_up": True}))
        self.assertEqual(intent.parse("tell Alex that I am not")[1],
                         {"action": "send", "contact": "Alex", "body": "I am not"})
        self.assertEqual(intent.parse("message Alex saying stay and keep talking to him")[1]["body"],
                         "stay and keep talking to him")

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
             patch.object(music, "_front_app", side_effect=AssertionError("background command")), \
             patch.object(keys, "ask", return_value="ok") as press:
            self.assertIn("to the queue", intent.handle("add Princess to the queue"))
            self.assertIn("to Play Next", intent.handle("play Princess next"))
        self.assertEqual(press.call_args_list, [
            call('queue-catalog ["Princess", null, false, "Drake"]', timeout=25),
            call('queue-catalog ["Princess", null, true, "Drake"]', timeout=25),
        ])

    def test_play_next_accepts_transcribed_foreground_phrase(self):
        self.assertEqual(
            intent.parse("Play Solar Eclipse next with Music in the front."),
            ("control_music", {"action": "play_next", "query": "solar eclipse", "foreground": True}),
        )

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

    def test_add_two_songs_to_queue_in_requested_order(self):
        tracks = {
            "die trying": (1, "Die Trying", "Drake"),
            "prada dem": (2, "Prada Dem", "Gunna"),
        }
        with patch.object(music, "osascript", return_value=(True, "true")), \
             patch.object(music, "_favourite_names", return_value=["Favourite Songs"]), \
             patch.object(music, "_best_in_playlist",
                          side_effect=lambda plist, title, artist, **kwargs: tracks.get(title)), \
             patch.object(music, "_current_playlist", return_value=""), \
             patch.object(music, "_library_queue_hit", return_value=None), \
             patch.object(music, "_itunes_songs", return_value=[]), \
             patch.object(music, "_reveal_for_queue", return_value=True), \
             patch.object(music, "_queue_named", side_effect=["Added Die Trying.", "Added Prada Dem."]) as queue:
            self.assertEqual(intent.handle("add die trying and prada dem to queue"),
                             "Added Die Trying. Added Prada Dem.")
        self.assertEqual(queue.call_args_list, [
            call("Die Trying", "Drake", prefer_next=False),
            call("Prada Dem", "Gunna", prefer_next=False),
        ])

    def test_title_with_and_is_queued_as_a_single_song(self):
        with patch.object(music, "_favourite_names", return_value=["Favourite Songs"]), \
             patch.object(music, "_best_in_playlist", return_value=(4, "Peace and Quiet", "Artist")) as search, \
             patch.object(music, "_reveal_for_queue", return_value=True), \
             patch.object(music, "_queue_named", return_value="Music didn't accept the queue command.") as queue:
            self.assertEqual(music._add_to_queue("Peace and Quiet", prefer_next=False),
                             "Music didn't accept the queue command.")
        search.assert_called_once_with("Favourite Songs", "Peace and Quiet", "", exact=True)
        queue.assert_called_once_with("Peace and Quiet", "Artist", prefer_next=False)

    def test_queue_asks_for_artist_when_catalog_has_duplicate_titles(self):
        hits = [dict(trackName="Prada Dem", artistName=artist) for artist in ("Artist 1", "Artist 2")]
        with patch.object(music, "_favourite_names", return_value=[]), \
             patch.object(music, "_current_playlist", return_value=""), \
             patch.object(music, "_library_queue_hit", return_value=None), \
             patch.object(music, "_itunes_songs", return_value=hits), \
             patch.object(music, "mac_run") as launch:
            self.assertIn("Which artist?", music._add_to_queue("Prada Dem", prefer_next=False))
        launch.assert_not_called()

    def test_more_menu_must_belong_to_verified_song_row(self):
        from jarvis import key_helper, wa_access

        tree = Mock()
        tree.__enter__ = Mock(return_value=tree)
        tree.__exit__ = Mock(return_value=False)
        tree.elements.return_value = ["wrong_title", "right_title", "other_menu_item"]
        children = {
            "wrong_row": ["wrong_cell"], "right_row": ["right_cell"],
            "wrong_cell": ["wrong_title", "wrong_artist", "wrong_more"],
            "right_cell": ["right_title", "right_artist", "right_more"],
            "right_menu": ["append", "next"],
        }
        values = {
            ("wrong_title", "AXRole"): "AXStaticText", ("right_title", "AXRole"): "AXStaticText",
            ("wrong_title", "AXValue"): "Princess", ("right_title", "AXValue"): "Princess",
            ("wrong_row", "AXRole"): "AXRow", ("right_row", "AXRole"): "AXRow",
            ("table", "AXIdentifier"): "trackTable",
            ("wrong_artist", "AXIdentifier"): "secondaryLine", ("right_artist", "AXIdentifier"): "secondaryLine",
            ("wrong_artist", "AXValue"): "Album – Another Singer",
            ("right_artist", "AXValue"): "MAID OF HONOUR – Drake",
            ("right_more", "AXRole"): "AXButton", ("right_more", "AXDescription"): "More",
            ("right_more", "AXIdentifier"): "actionButton", ("right_menu", "AXRole"): "AXMenu",
            ("append", "AXRole"): "AXMenuItem", ("append", "AXTitle"): "Add to Queue",
            ("next", "AXRole"): "AXMenuItem", ("next", "AXTitle"): "Play Next",
            ("other_menu_item", "AXRole"): "AXMenuItem", ("other_menu_item", "AXTitle"): "Play Next",
        }
        parents = {"wrong_title": "wrong_cell", "right_title": "right_cell",
                   "wrong_cell": "wrong_row", "right_cell": "right_row",
                   "wrong_row": "table", "right_row": "table"}
        tree.text.side_effect = lambda el, key: values.get((el, key), "")
        tree.children.side_effect = lambda el: children.get(el, [])
        tree.attr.side_effect = lambda el, key: parents.get(el) if key == "AXParent" else True

        def click(el, _):
            if el == "right_more":
                children[el] = ["right_menu"]
                return -25204
            return 0

        with patch("subprocess.check_output", return_value=b"42"), \
             patch.object(wa_access, "Tree", return_value=tree), \
             patch.object(wa_access, "_boolean_value", return_value=True), \
             patch.object(wa_access, "press", side_effect=click) as press:
            self.assertEqual(key_helper._queue_catalog("Princess", None, True, "Drake"), "ok")
            self.assertEqual([item.args[0] for item in press.call_args_list], ["right_more", "next"])
            press.reset_mock()
            self.assertEqual(key_helper._queue_catalog("Princess", None, False, "Drake"), "ok")
            self.assertEqual([item.args[0] for item in press.call_args_list], ["append"])

    def test_revealed_music_row_skips_full_song_scan(self):
        from jarvis import key_helper, wa_access

        tree = Mock()
        tree.__enter__ = Mock(return_value=tree)
        tree.__exit__ = Mock(return_value=False)
        tree.elements.side_effect = AssertionError("full library scan")
        with patch("subprocess.check_output", return_value=b"42"), \
             patch.object(wa_access, "Tree", return_value=tree), \
             patch.object(key_helper, "_selected_music_more", return_value="verified_button"), \
             patch.object(key_helper, "_queue_from_more", return_value="ok") as menu:
            self.assertEqual(key_helper._queue_catalog("Princess", None, True, "Drake"), "ok")
        menu.assert_called_once_with(tree, "verified_button", True)

    def test_more_click_never_uses_an_unrelated_menu(self):
        from jarvis import key_helper, wa_access

        tree = Mock()
        tree.children.return_value = []
        tree.elements.side_effect = AssertionError("must not scan other menus")
        with patch.object(wa_access, "press", return_value=0) as press, \
             patch.object(key_helper.time, "sleep"):
            self.assertEqual(key_helper._queue_from_more(tree, "song_more", True), "unavailable")
        press.assert_called_once_with("song_more", wa_access.attributes["AXPress"])

    def test_named_music_removals_choose_the_explicit_target(self):
        for phrase, expected in [
            ("Remove Princess by Drake from the queue", "remove_queue"),
            ("Take Princess out of my favourites", "unfavourite"),
            ("Remove this song from my library", "remove_library"),
        ]:
            with self.subTest(phrase=phrase):
                self.assertEqual(intent.parse(phrase)[1]["action"], expected)
        self.assertEqual(intent.parse("Skip forward 20 seconds"),
                         ("control_music", {"action": "seek_relative", "query": "20"}))
        self.assertEqual(intent.parse("Set Music volume to 30 percent")[0], "control_music")

    def test_library_removal_verifies_one_exact_persistent_id(self):
        rows = "A1\tPrincess\tDrake\nA2\tPrincess\tAnother Singer"
        with patch.object(music, "osascript", return_value=(True, rows)) as script:
            self.assertIn("Several library tracks", music.control_music("remove_library", "Princess"))
        script.assert_called_once()
        with patch.object(music, "osascript", side_effect=[(True, rows), (True, "ok")]) as script:
            self.assertIn("Removed Princess by Drake from your library",
                          music.control_music("remove_library", "Princess by Drake"))
        self.assertEqual(script.call_args.kwargs["args"], ["remove_library", "A1", "Princess", "Drake", ""])

    def test_library_removal_rechecks_identity_after_uncertain_reply(self):
        rows = "A1\tPrincess\tDrake"
        for present, wording in [("false", "Removed Princess"), ("true", "couldn't confirm")]:
            with self.subTest(present=present), patch.object(
                music, "osascript", side_effect=[(True, rows), (False, "timed out"), (True, present)],
            ) as script:
                self.assertIn(wording, music.control_music("remove_library", "Princess"))
                self.assertEqual(script.call_count, 3)
                self.assertEqual(script.call_args.args[0], music._LIBRARY_HAS_ID)
                self.assertEqual(script.call_args.kwargs["args"], ["A1"])

    def test_library_removal_accepts_track_without_artist_metadata(self):
        with patch.object(music, "osascript", side_effect=[(True, "A1\tUntitled"), (True, "ok")]) as script:
            self.assertIn("Removed Untitled", music.control_music("remove_library", "Untitled"))
        self.assertEqual(script.call_args.kwargs["args"], ["remove_library", "A1", "Untitled", "", ""])

    def test_remove_queue_does_not_delete_before_verifying_a_queue_table(self):
        from jarvis import key_helper, wa_access

        tree = Mock()
        tree.__enter__ = Mock(return_value=tree)
        tree.__exit__ = Mock(return_value=False)
        tree.attr.return_value = "window"
        tree.elements.return_value = ["library_table"]
        tree.text.side_effect = lambda el, key: {
            ("library_table", "AXRole"): "AXTable", ("library_table", "AXIdentifier"): "trackTable",
        }.get((el, key), "")
        with patch("subprocess.check_output", return_value=b"42"), \
             patch.object(wa_access, "Tree", return_value=tree), \
             patch.object(key_helper, "_post") as post:
            self.assertEqual(key_helper._remove_music_queue("Princess", "Drake"), "unavailable")
        post.assert_not_called()

    def test_remove_queue_checks_the_row_disappeared(self):
        from jarvis import key_helper, wa_access

        tree = Mock()
        tree.__enter__ = Mock(return_value=tree)
        tree.__exit__ = Mock(return_value=False)
        tree.text.side_effect = lambda _, key: {"AXRole": "AXButton",
                                                "AXDescription": "Remove from Queue"}.get(key, "")
        with patch("subprocess.check_output", return_value=b"42"), \
             patch.object(wa_access, "Tree", return_value=tree), \
             patch.object(key_helper, "_music_queue_table", return_value="queue"), \
             patch.object(key_helper, "_music_queue_rows", side_effect=[[("verified_row", ["remove"])], []]), \
             patch.object(wa_access, "_boolean_value", return_value=True), \
             patch.object(wa_access, "press", return_value=0) as press:
            self.assertEqual(key_helper._remove_music_queue("Princess", "Drake"), "ok")
        press.assert_called_once_with("remove", wa_access.attributes["AXPress"])

    def test_favourites_restarts_at_first_playlist_row(self):
        with patch.object(music, "_open_music", return_value=True), \
             patch.object(music, "_favourite_names", return_value=["Favorite Songs"]), \
             patch.object(music, "osascript", return_value=(True, "Top Song\tArtist")), \
             patch.object(music, "_confirm_playing", return_value=""), \
             patch.object(music, "_start_playlist_row", return_value="Playing Top Song") as start:
            self.assertEqual(music.control_music("favourites"), "Playing Top Song")
        start.assert_called_once_with("Favorite Songs", 1, "Top Song", "Artist",
                                      "from your favourite songs")

    def test_matching_paused_favourite_resumes_without_pressing_return(self):
        playing = "Playing Example Song by Example Artist, from your favourite songs."
        with patch.object(music, "osascript", return_value=(True, "RESUMED")) as script, \
             patch.object(music, "_confirm_playing", return_value=playing) as verify, \
             patch("jarvis.keys.tap", side_effect=AssertionError("background Return")):
            self.assertEqual(music._start_playlist_row("Favourite Songs", 5, "Example Song",
                                                       "Example Artist", "from your favourite songs"), playing)
        script.assert_called_once_with(music._RESUME_PLAYLIST_TRACK,
                                       args=["Favourite Songs", "Example Song", "Example Artist"], timeout=6)
        verify.assert_called_once_with("Example Song", "Example Artist", "from your favourite songs",
                                       stop_on_miss=False)
        self.assertIn("name of current playlist", music._RESUME_PLAYLIST_TRACK)
        self.assertIn("name of chosen", music._RESUME_PLAYLIST_TRACK)
        self.assertIn("artist of chosen", music._RESUME_PLAYLIST_TRACK)

    def test_other_paused_song_is_not_resumed(self):
        with patch.object(music, "osascript", side_effect=[(True, "NO_MATCH"), (True, "BAD_SELECTION")]) as script, \
             patch.object(music, "_confirm_playing") as verify:
            reply = music._start_playlist_row("Favourite Songs", 5, "Example Song", "Example Artist", "")
        self.assertIn("did not start", reply)
        self.assertEqual(script.call_args_list[1].args[0], music._PLAY_ROW)
        verify.assert_not_called()

    def test_named_playlist_song_can_start_when_accessibility_denies_return(self):
        playing = "Playing MILLION DOLLAR BABY by Tommy Richman, from your favourite songs."
        with patch.object(music, "osascript",
                          side_effect=[(True, "NO_MATCH"), (True, "REVEALED"), (True, "STARTED")]) as script, \
             patch.object(music, "mac_run", return_value=Mock(stdout="42")), \
             patch("jarvis.keys.tap", side_effect=RuntimeError), \
             patch.object(music.threading, "Thread"), \
             patch.object(music, "_confirm_playing", return_value=playing) as verify:
            self.assertEqual(music._start_playlist_row("Favourite Songs", 5, "MILLION DOLLAR BABY",
                                                       "Tommy Richman", "from your favourite songs"), playing)
        self.assertEqual(script.call_args.args, (music._PLAY_EXACT_PLAYLIST_TRACK,))
        self.assertEqual(script.call_args.kwargs["args"], ["Favourite Songs", "5", "MILLION DOLLAR BABY", "Tommy Richman"])
        verify.assert_called_once_with("MILLION DOLLAR BABY", "Tommy Richman", "from your favourite songs",
                                       stop_on_miss=False)

    def test_favourites_verifies_native_playlist_play_before_using_return(self):
        with patch.object(music, "_favourite_names", return_value=["Favourite Songs"]), \
             patch.object(music, "osascript", side_effect=[(True, "Top Song\tArtist"), (True, "Playing Top Song by Artist.")]) as script, \
             patch.object(music, "_confirm_playing", return_value="Playing Top Song by Artist, from your favourite songs."), \
             patch.object(music, "_current_playlist", return_value="Favourite Songs"), \
             patch.object(music, "_repeat_all"), \
             patch.object(music, "_start_playlist_row") as row:
            self.assertIn("Playing Top Song", music._play_favourites())
        script.assert_called_with(music._PLAY_PLAYLIST, args=["Favourite Songs", ""], timeout=15)
        row.assert_not_called()

    def test_play_waits_for_music_window_after_opening(self):
        with patch.object(music, "osascript", side_effect=[(True, "false"), (True, "false"), (True, "true"), (True, "")]) as script, \
             patch.object(music, "mac_run") as open_app, \
             patch.object(music, "_play_search", return_value="Playing Example") as play:
            open_app.return_value.returncode = 0
            self.assertEqual(music.control_music("play_song", "Example"), "Playing Example")
        open_app.assert_called_once_with(["open", "-g", "-a", "Music"], timeout=8)
        play.assert_called_once_with("Example", "song")
        self.assertIn("close every browser window", script.call_args.args[0])

    def test_same_title_by_wrong_artist_is_rejected(self):
        self.assertEqual(music._track_score("Nightcrawler", "Duke Dumont", "Nightcrawler", "Travis Scott"), -1)
        self.assertFalse(music._playing_matches("Playing Nightcrawler by Duke Dumont", "Nightcrawler", "Travis Scott"))
        self.assertTrue(music._playing_matches("Playing Nightcrawler by Travis Scott", "Nightcrawler", "Travis Scott"))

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
