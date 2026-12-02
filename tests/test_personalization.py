from datetime import date
from unittest import TestCase

import pandas as pd

from src.personalization import (
    category, display_service, doctor_alias, extra_payment, service_rules, tone, unfinished_signals,
)


def history(*rows):
    frame = pd.DataFrame(rows, columns=["patient_id", "visit_id", "visit_date", "comment", "service", "amount"])
    frame["category"] = frame["service"].map(category)
    return frame


class PersonalizationTest(TestCase):
    def test_categories_follow_keyword_order(self):
        self.assertEqual(category("Установка ортодонтического миниимплантата"), "Ортодонтия")
        self.assertEqual(category('Установка Имплантата "Straumann" (Швейцария)'), "Имплантация")
        self.assertEqual(category("Лечение кариеса молочного зуба"), "Детская стоматология")
        self.assertEqual(category("Профессиональная гигиена полости рта"), "Гигиена")
        self.assertEqual(category("Оплата за родственника"), "Прочее")

    def test_doctor_names_are_hidden(self):
        self.assertEqual(display_service("Аппарат Хааса (Османова Ф.И. кмн)"), "Аппарат Хааса")
        self.assertEqual(display_service("Аппарат на двух винтах (Иванова А.Б)"), "Аппарат на двух винтах")
        self.assertEqual(display_service("Приём главного врача Петров И.Н."), "Приём главного врача")
        self.assertEqual(display_service("Коронка (Е.max)"), "Коронка (Е.max)")
        self.assertEqual(doctor_alias(3), "Врач 03")

    def test_extra_payment_reads_amounts_from_comments(self):
        self.assertEqual(extra_payment("заказ у нас ДОПЛАТА 60000"), 60000)
        self.assertEqual(extra_payment("ДОПЛАТА 270 000 ранее"), 270000)
        self.assertEqual(extra_payment("ДОПЛАТИТЬ 39К"), 39000)
        self.assertEqual(extra_payment("доплата за 17 зуб"), 0)
        self.assertEqual(extra_payment(None), 0)

    def test_tone_comes_from_treatment_history(self):
        self.assertEqual(tone({"Детская стоматология", "Имплантация"}), "parent")
        self.assertEqual(tone({"Ортопедия"}), "reliability")
        self.assertEqual(tone({"Гигиена"}), "care")

    def test_service_rules_pair_temporary_and_permanent_work(self):
        rules = service_rules({
            1: "Установка имплантата Dentium", 2: "Изготовление временной коронки",
            3: "Коронка из диоксид-циркония", 4: "Профессиональная гигиена", 5: "Цельноциркониевая коронка на имплантат",
        })
        self.assertEqual(rules[1].kind, "implant")
        self.assertEqual((rules[2].kind, rules[3].kind), ("stage_open", "stage_complete"))
        self.assertEqual(rules[4].kind, "hygiene")
        self.assertNotIn(5, rules)

    def test_unfinished_signals(self):
        signals = unfinished_signals(history(
            (1, 1, date(2026, 5, 1), "имплантация ДОПЛАТА 50 000", "Установка имплантата", 40000),
            (2, 2, date(2026, 2, 1), "", "Установка имплантата", 40000),
            (2, 3, date(2026, 6, 1), "", "Коронка на имплантат", 70000),
            (3, 4, date(2026, 3, 1), "", "Установка имплантата", 40000),
            (4, 5, date(2026, 4, 1), "", "Ортодонтическая коррекция (плановое посещение)", 3000),
            (4, 6, date(2026, 5, 1), "", "Ортодонтическая коррекция (плановое посещение)", 3000),
            (5, 7, date(2026, 9, 1), "", "Ортодонтическая коррекция (плановое посещение)", 3000),
            (5, 8, date(2026, 9, 20), "", "Ортодонтическая коррекция (плановое посещение)", 3000),
        ), as_of=date(2026, 9, 30))
        self.assertEqual(signals[1][2], 50000)
        self.assertNotIn(2, signals)
        self.assertEqual(signals[3][2], 70000)
        self.assertIn("коррекций 2", signals[4][1])
        self.assertNotIn(5, signals)
