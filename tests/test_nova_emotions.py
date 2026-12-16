import unittest

from core.nova_emotions import (
    EMOTION_LABELS,
    emotion_for_state,
    infer_response_emotion,
    normalize_emotion,
)


class NovaEmotionsTests(unittest.TestCase):
    def test_reference_has_twelve_named_expressions(self):
        self.assertEqual(len(EMOTION_LABELS), 12)
        self.assertIn("happy", EMOTION_LABELS)
        self.assertIn("dizzy", EMOTION_LABELS)
        self.assertIn("determined", EMOTION_LABELS)

    def test_unknown_emotion_falls_back_to_neutral(self):
        self.assertEqual(normalize_emotion("unknown-face"), "neutral")

    def test_operational_states_map_to_faces(self):
        self.assertEqual(emotion_for_state("thinking"), "thinking")
        self.assertEqual(emotion_for_state("listening"), "focused")
        self.assertEqual(emotion_for_state("sleep"), "relaxed")
        self.assertEqual(emotion_for_state("surprised"), "curious")
        self.assertEqual(emotion_for_state("error"), "dizzy")

    def test_positive_reply_uses_happy_face(self):
        self.assertEqual(infer_response_emotion("Puiku, viskas pavyko!"), "happy")

    def test_failure_reply_uses_dizzy_face(self):
        self.assertEqual(infer_response_emotion("Nepavyko patikrinti rezultato."), "dizzy")

    def test_surprising_reply_uses_curious_face(self):
        self.assertEqual(infer_response_emotion("Oho, tai netikėta!"), "curious")

    def test_uncertain_reply_uses_skeptical_face(self):
        self.assertEqual(infer_response_emotion("Nepakanka įrodymų, reikia patikrinti."), "skeptical")

    def test_ordinary_reply_stays_neutral(self):
        self.assertEqual(infer_response_emotion("Štai informacija apie agentų architektūrą."), "neutral")


if __name__ == "__main__":
    unittest.main()
