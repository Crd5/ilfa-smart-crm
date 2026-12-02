from datetime import date
from unittest import TestCase

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from src.personalization import (
    RULE_LABELS, ServiceRule, care_recommendations, category, display_service, doctor_alias, extra_payment,
    get_offers, get_recommendations, open_stages, service_rules, stage_prices, tone, unfinished_signals,
)
from tests.support import PostgresTestCase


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


class RecommendationsTest(TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        self.session = Session(engine)
        self.addCleanup(self.session.close)
        self.session.execute(text(
            "CREATE TABLE visits (id INTEGER PRIMARY KEY, patient_id INTEGER, visit_date DATE, total_amount NUMERIC(14,2))"
        ))
        self.session.execute(text("CREATE TABLE services (id INTEGER PRIMARY KEY, name TEXT)"))
        self.session.execute(text(
            "CREATE TABLE visit_services "
            "(visit_id INTEGER, service_id INTEGER, quantity INTEGER, line_amount NUMERIC(14,2))"
        ))
        self.session.execute(text(
            "INSERT INTO services VALUES (1, 'Гигиена'), (2, 'Установка импланта'), "
            "(3, 'Открытие этапа'), (4, 'Завершение этапа'), (5, 'Завершение другого этапа'), "
            "(6, 'Другая услуга')"
        ))
        self.rules = {
            1: ServiceRule("hygiene"),
            2: ServiceRule("implant"),
            3: ServiceRule("stage_open", "stage_a"),
            4: ServiceRule("stage_complete", "stage_a"),
            5: ServiceRule("stage_complete", "stage_b"),
        }

    def add_visit(self, patient_id, visit_date, *service_ids):
        result = self.session.execute(
            text("INSERT INTO visits (patient_id, visit_date, total_amount) VALUES (:patient, :date, :total)"),
            {"patient": patient_id, "date": visit_date.isoformat(), "total": 100 * len(service_ids)},
        )
        for service_id in service_ids:
            self.session.execute(
                text("INSERT INTO visit_services VALUES (:visit, :service, 1, 100)"),
                {"visit": result.lastrowid, "service": service_id},
            )

    def recommendations(self, as_of):
        return get_recommendations(as_of, session=self.session, service_rules=self.rules)

    def test_default_rule_uses_only_known_patients_inactive_for_at_least_180_days(self):
        self.add_visit(1, date(2024, 1, 1), 1)
        self.add_visit(1, date(2024, 6, 30), 1)
        self.add_visit(2, date(2024, 1, 2), 1)
        self.add_visit(None, date(2024, 1, 1), 1)

        result = get_recommendations(date(2024, 6, 29), session=self.session)

        self.assertEqual(result["patient_id"].tolist(), [1])
        row = result.iloc[0]
        self.assertEqual((row["segment"], row["rule"], row["priority"]), ("inactive", "inactive", 40))
        self.assertTrue(row["reason"] and row["offer"] and row["message"])
        self.assertFalse(row["requires_review"])

    def test_implant_anniversary_for_february_29_uses_february_28(self):
        self.add_visit(1, date(2024, 2, 29), 2)
        self.add_visit(1, date(2025, 3, 1), 1)

        early = self.recommendations(date(2025, 2, 27)).iloc[0]
        anniversary = self.recommendations(date(2025, 2, 28)).iloc[0]
        after_hygiene = self.recommendations(date(2025, 3, 1))

        self.assertEqual(early["rule"], "inactive")
        self.assertEqual((anniversary["rule"], anniversary["priority"]), ("implant_hygiene", 80))
        self.assertIn("гигиен", anniversary["message"].lower())
        self.assertTrue(after_hygiene.empty)

    def test_anniversary_uses_most_recent_implant_and_hygiene_after_it(self):
        self.add_visit(1, date(2023, 4, 1), 2)
        self.add_visit(1, date(2023, 5, 1), 1)
        self.add_visit(1, date(2024, 6, 1), 2)

        self.assertEqual(self.recommendations(date(2025, 5, 31)).iloc[0]["rule"], "inactive")
        self.assertEqual(self.recommendations(date(2025, 6, 1)).iloc[0]["rule"], "implant_hygiene")

    def test_hygiene_only_requires_a_known_hygiene_rule_for_every_service_line(self):
        current = date(2024, 3, 1)
        self.add_visit(1, current, 1, 1)
        self.add_visit(1, date(2024, 3, 2), 6)
        self.add_visit(2, current, 1, 6)
        self.add_visit(3, current, 1, None)
        self.add_visit(4, current)

        result = self.recommendations(current)

        self.assertEqual(result["patient_id"].tolist(), [1])
        self.assertEqual((result.iloc[0]["rule"], result.iloc[0]["priority"]), ("hygiene_only", 60))

    def test_stage_for_review_preempts_patient_message_and_requires_matching_closure(self):
        self.add_visit(1, date(2023, 2, 1), 2)
        self.add_visit(1, date(2023, 3, 1), 4)
        self.add_visit(1, date(2023, 4, 1), 3, 5)
        self.add_visit(1, date(2025, 1, 1), 4)
        self.add_visit(2, date(2024, 4, 1), 3)
        self.add_visit(2, date(2024, 4, 1), 4)

        result = self.recommendations(date(2024, 4, 1))

        self.assertEqual(result["patient_id"].tolist(), [1])
        row = result.iloc[0]
        self.assertEqual((row["rule"], row["priority"]), ("stage_review", 100))
        self.assertTrue(row["requires_review"])
        self.assertTrue(row["reason"] and row["offer"])
        self.assertEqual(row["message"], "")

    def test_one_closure_date_leaves_two_opening_dates_ambiguous(self):
        self.add_visit(1, date(2024, 1, 1), 3)
        self.add_visit(1, date(2024, 2, 1), 3)
        self.add_visit(1, date(2024, 3, 1), 4, 4)
        self.add_visit(1, date(2024, 4, 1), 4)

        flagged = self.recommendations(date(2024, 3, 1))

        self.assertEqual(flagged["rule"].tolist(), ["stage_review"])
        row = flagged.iloc[0]
        self.assertIn("сопоставить", row["reason"])
        self.assertIn("01.01.2024", row["reason"])
        self.assertTrue(row["requires_review"])
        self.assertEqual(row["message"], "")
        self.assertTrue(self.recommendations(date(2024, 4, 1)).empty)

    def test_review_points_to_latest_opening_date_when_no_closure_follows(self):
        self.add_visit(1, date(2024, 1, 1), 3)
        self.add_visit(1, date(2024, 2, 1), 3)

        flagged = self.recommendations(date(2024, 2, 1))

        self.assertEqual(flagged["rule"].tolist(), ["stage_review"])
        self.assertIn("01.02.2024", flagged.iloc[0]["reason"])

    def test_duplicate_opening_rows_on_same_date_count_as_one_observation(self):
        self.add_visit(1, date(2024, 1, 1), 3, 3)
        self.add_visit(1, date(2024, 1, 1), 3)
        self.add_visit(1, date(2024, 2, 1), 4)

        self.assertTrue(self.recommendations(date(2024, 2, 1)).empty)

    def test_empty_result_preserves_columns(self):
        result = self.recommendations(date(2024, 4, 1))

        self.assertTrue(result.empty)
        self.assertEqual(result.columns.tolist(), [
            "patient_id", "segment", "rule", "reason", "offer", "message", "priority", "requires_review",
        ])

    def test_stage_rule_requires_an_explicit_stage_code(self):
        with self.assertRaises(ValueError):
            ServiceRule("stage_open")

    def test_service_rule_rejects_an_unknown_kind(self):
        with self.assertRaises(ValueError):
            ServiceRule("implnat")

    def test_stage_rule_rejects_a_whitespace_only_code(self):
        with self.assertRaises(ValueError):
            ServiceRule("stage_complete", " \t ")

    def test_stage_rule_matches_codes_with_surrounding_whitespace(self):
        self.rules[3] = ServiceRule("stage_open", " stage_a ")
        self.add_visit(1, date(2024, 1, 1), 3)
        self.add_visit(1, date(2024, 2, 1), 4)

        self.assertTrue(self.recommendations(date(2024, 2, 1)).empty)

    def test_financial_reversals_do_not_supply_evidence_of_treatment(self):
        self.add_visit(1, date(2023, 1, 1), 2)
        self.add_visit(2, date(2024, 3, 1), 3)
        self.add_visit(3, date(2024, 3, 1), 1)
        self.session.execute(text("UPDATE visit_services SET line_amount = -100 WHERE visit_id = 1"))
        self.session.execute(text("UPDATE visit_services SET quantity = 0 WHERE visit_id = 2"))
        self.session.execute(text("UPDATE visit_services SET line_amount = 0 WHERE visit_id = 3"))

        result = self.recommendations(date(2024, 3, 1)).set_index("patient_id")

        self.assertEqual(result["rule"].to_dict(), {1: "inactive", 3: "hygiene_only"})

    def test_signal_outranks_inactive_rule_and_needs_review(self):
        self.add_visit(1, date(2024, 1, 1), 6)
        result = get_recommendations(date(2024, 12, 1), session=self.session, signals={1: "Ждём работу"})
        row = result.iloc[0]
        self.assertEqual((row["rule"], row["reason"], bool(row["requires_review"])), ("unfinished", "Ждём работу", True))


class ExpectedPaymentTest(TestCase):
    def test_stage_prices_and_open_stages_depend_on_the_kind_of_work(self):
        frame = history(
            (1, 1, date(2026, 1, 1), "", "Временная пломба // Терапия", 800),
            (2, 2, date(2026, 1, 2), "", "Изготовление временной коронки (клиническое)", 5000),
            (3, 3, date(2026, 1, 3), "", "Временная коронка на имплантате", 34000),
            (4, 4, date(2026, 1, 4), "", "Лечение глубоко кариеса под увеличением 3-я категория", 15000),
            (4, 5, date(2026, 1, 5), "", "Коронка из диоксид-циркония( метод окрашивания)", 50000),
            (4, 6, date(2026, 1, 6), "", "Цельноциркониевая коронка на имплантат винтовой фиксации", 60000),
            (2, 7, date(2026, 2, 1), "", "Временная пломба // Терапия", 800),
        )
        self.assertEqual(stage_prices(frame), {"implant_crown": 60000, "filling": 15000, "crown": 50000})
        self.assertEqual(open_stages(frame), {1: "filling", 2: "filling", 3: "implant_crown"})


class OffersDatabaseTest(PostgresTestCase):
    def test_expected_payment_follows_the_signal(self):
        old = date(2026, 1, 10)
        # Reference prices.
        self.add_visit(90, old, ("Лечение глубоко кариеса под увеличением 3-я категория", 15000))
        self.add_visit(91, old, ("Коронка из диоксид-циркония( метод окрашивания)", 50000))
        self.add_visit(92, old, ("Цельноциркониевая коронка на имплантат", 60000))
        # Signals.
        self.add_visit(1, date(2026, 8, 1), ("Временная пломба // Терапия", 800))
        self.add_visit(2, date(2026, 8, 1), ("Изготовление временной коронки (клиническое)", 5000))
        self.add_visit(3, date(2026, 8, 1), ("Установка имплантата Dentium", 40000))
        for month in (3, 4, 5):
            self.add_visit(4, date(2026, month, 1), ("Ортодонтическая коррекция (плановое посещение)", 3500))
        self.add_visit(5, date(2026, 8, 1), ("Консультация", 1000), comment="ждём работу, ДОПЛАТА 42 000")

        offers = get_offers(date(2026, 9, 30), session=self.session).set_index("patient_id")
        expected = {
            1: ("Временная пломба", 15000), 2: ("Временная коронка", 50000), 3: ("Нет коронки на импланте", 60000),
            4: ("Пропущена коррекция брекетов", 3500), 5: ("Работа ждёт пациента или доплаты", 42000),
        }
        for key, (signal, amount) in expected.items():
            with self.subTest(patient=key):
                row = offers.loc[self.patient(key)]
                self.assertEqual((row["signal"], row["expected_payment"]), (signal, amount))
        self.assertEqual(len(set(offers["expected_payment"]) - {0}), 5)


class CareRecommendationsTest(TestCase):
    def test_periodic_care_reasons(self):
        as_of = date(2026, 9, 30)
        frame = history(
            # One visit 100 days ago, and one visit too recent to bother.
            (1, 1, date(2026, 6, 22), "", "Консультация", 1500),
            (2, 2, date(2026, 9, 1), "", "Консультация", 1500),
            # Child, last visit 160 days ago.
            (3, 3, date(2026, 4, 23), "", "Лечение кариеса молочного зуба", 8000),
            (3, 4, date(2026, 4, 30), "", "Лечение кариеса молочного зуба", 8000),
            # Regular patient, hygiene 200 days ago, a later visit without hygiene.
            (4, 5, date(2026, 3, 14), "", "Профессиональная гигиена полости рта", 4000),
            (4, 6, date(2026, 8, 1), "", "Консультация", 1500),
            # Crown 8 months ago, the fixation visit a week later, nothing since.
            (5, 7, date(2026, 1, 30), "", "Коронка из диоксид-циркония( метод окрашивания)", 50000),
            (5, 8, date(2026, 2, 6), "", "Фиксация коронки цементная", 2500),
            # Root canal 8 months ago, but the patient came back afterwards: no control reminder.
            (6, 9, date(2026, 1, 30), "", "Пломбирование корневого канала горячей гуттаперчей", 8400),
            (6, 10, date(2026, 6, 1), "", "Консультация", 1500),
        )
        care = care_recommendations(frame, as_of)
        self.assertEqual({pid: rec.rule for pid, rec in care.items()}, {
            1: "one_visit", 3: "kids_checkup", 4: "hygiene_recall", 5: "treatment_control",
        })
        self.assertTrue(all(rec.message and rec.rule in RULE_LABELS for rec in care.values()))
        priorities = [care[pid].priority for pid in (5, 3, 4, 1)]
        self.assertEqual(priorities, sorted(priorities, reverse=True))
        self.assertLess(max(priorities), 80)
