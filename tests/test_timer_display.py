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
