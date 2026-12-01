from datetime import date
from unittest import TestCase

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from src.recommendations import ServiceRule, get_recommendations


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
