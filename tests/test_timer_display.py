import unittest
from unittest.mock import patch

from jarvis import timer


class TimerDisplayTests(unittest.TestCase):
    def test_expiring_timer_keeps_next_timer_on_display(self):
        with patch.object(timer, "_items", []), patch.object(timer, "_notify_ui") as display, \
             patch.object(timer, "osascript"), patch.object(timer, "run"), \
             patch.object(timer, "_emit") as emit:
            try:
                timer.set_timer(30, "First")
                timer.set_timer(60, "Second")
                first, second = timer._items
                first.timer.cancel()
                timer._fire(first)
                self.assertEqual(timer.remaining()["label"], "Second")
                display.assert_called_with(seconds=60, label="Second", ends=second.ends, duration=60)
                emit.assert_any_call(type="reply", text="Time's up.", final=True, timer_finished=True)
            finally:
                timer.cancel_timer()

    def test_inline_correction_and_compound_units(self):
        from jarvis import intent
        for text, seconds in [
            ("Set a timer for 5 minutes. Actually set it for 7 minutes.", 420),
            ("Set a timer for five minutes, actually make it seven minutes", 420),
            ("Set a timer for half an hour, actually make that 2 minutes and 30 seconds", 150),
            ("Set a timer for 1 hour and 15 minutes", 4500),
        ]:
            with self.subTest(text=text):
                self.assertEqual(intent.parse(text), ("timer", {"action": "set", "seconds": seconds}))

    def test_followup_replaces_latest_only(self):
        from jarvis import intent
        with patch.object(timer, "_items", []), patch.object(timer, "_emit") as emit, \
             patch.object(timer.threading, "Timer"):
            self.assertEqual(intent.handle("Actually, make it 7 minutes"), "No timer is running.")
            timer.set_timer(900, "Other")
            timer.set_timer(300, "Study")
            other, old = timer._items
            self.assertEqual(intent.handle("Actually, make it 7 minutes"), "Timer updated to 7 minutes.")
            old.timer.cancel.assert_called_once()
            self.assertEqual(timer._items[0], other)
            self.assertEqual(len(timer._items), 2)
            self.assertEqual(timer.remaining()["duration"], 420)
            self.assertEqual(timer.remaining()["label"], "Study")
            self.assertEqual(emit.call_args.kwargs["duration"], 420)
