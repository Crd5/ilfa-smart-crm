from unittest import TestCase

from src.dialog import PATIENT_ANSWERS, next_reply
from src.personalization import RULE_LABELS, TONES


class DialogTest(TestCase):
    def test_every_answer_gets_a_reply_for_every_rule_and_tone(self):
        self.assertEqual(PATIENT_ANSWERS, ["Да, запишите", "Сколько стоит?", "Позже", "Не интересно"])
        for rule in RULE_LABELS:
            for tone in TONES:
                for answer in PATIENT_ANSWERS:
                    with self.subTest(rule=rule, tone=tone, answer=answer):
                        reply = next_reply({"rule": rule, "tone": tone, "expected_payment": 0}, answer)
                        self.assertGreater(len(reply), 20)

    def test_price_question_uses_expected_payment(self):
        reply = next_reply({"rule": "stage_review", "tone": "care", "expected_payment": 54300}, "Сколько стоит?")
        self.assertIn("54 000 ₽", reply.replace("\xa0", " "))
        self.assertIn("консультацию", reply)
        self.assertNotIn("₽", next_reply({"rule": "one_visit", "tone": "care", "expected_payment": 0}, "Сколько стоит?"))

    def test_reply_depends_on_rule_and_tone(self):
        child = next_reply({"rule": "kids_checkup", "tone": "parent"}, "Да, запишите")
        self.assertIn("ребёнка", child)
        self.assertIn("гарантию", next_reply({"rule": "treatment_control", "tone": "reliability"}, "Да, запишите"))
        self.assertIn("Временная", next_reply({"rule": "stage_review", "tone": "care"}, "Позже"))
        self.assertIn("не будем беспокоить", next_reply({"rule": "inactive", "tone": "care"}, "Не интересно"))

    def test_unknown_answer_is_rejected(self):
        with self.assertRaises(ValueError):
            next_reply({"rule": "inactive"}, "Может быть")
