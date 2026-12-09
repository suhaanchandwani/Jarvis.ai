import unittest
from unittest.mock import Mock

from jarvis import intent
from jarvis.wakeword import WakeWordDetector


class WakeWordTests(unittest.TestCase):
    def detector(self, scores):
        detector = WakeWordDetector.__new__(WakeWordDetector)
        detector.model = Mock()
        detector.model.predict.side_effect = [{"hey_jarvis": score} for score in scores]
        detector.reset()
        return detector

    def test_quieter_wake_requires_two_sustained_scores(self):
        detector = self.detector([0.38, 0.2, 0.38, 0.38])
        self.assertEqual([detector.detect(None) for _ in range(4)], [False, False, False, True])

    def test_strong_wake_triggers_immediately_and_reset_clears_soft_score(self):
        detector = self.detector([0.4, 0.49, 0.4])
        self.assertFalse(detector.detect(None))
        self.assertTrue(detector.detect(None))
        detector.reset()
        self.assertFalse(detector.detect(None))

    def test_yes_and_no_are_followups_but_goodbyes_end_the_conversation(self):
        for answer in ("Yes.", "No.", "nope"):
            self.assertFalse(intent.ends_conversation(answer))
        self.assertTrue(intent.ends_conversation("No, thanks."))
        self.assertTrue(intent.ends_conversation("Thank you."))
