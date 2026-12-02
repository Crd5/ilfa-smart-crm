from datetime import date
from decimal import Decimal

from src.analytics import (
    NO_RETURN, get_cohorts, get_daily_visits, get_dashboard, get_month_direction, get_treatment_flows,
)
from tests.support import PostgresTestCase

FILLING = "Лечение глубоко кариеса под увеличением 3-я категория"
HYGIENE = "Профессиональная гигиена полости рта"
CROWN = "Коронка из диоксид-циркония( метод окрашивания)"


class ChartsDataTest(PostgresTestCase):
    def setUp(self):
        super().setUp()
        self.add_visit(1, date(2026, 1, 5), (FILLING, 10000), (HYGIENE, 4000))
        self.add_visit(1, date(2026, 2, 7), (CROWN, 50000))
        self.add_visit(1, date(2026, 3, 9), (HYGIENE, 4000))
        self.add_visit(2, date(2026, 1, 20), (HYGIENE, 4000))
        self.add_visit(2, date(2026, 1, 20), (FILLING, 12000))
        self.add_visit(3, date(2026, 2, 1), (HYGIENE, 5000))
        self.add_visit(3, date(2026, 4, 1), (FILLING, 9000))

    def test_monthly_has_patient_count_and_average_check(self):
        monthly = get_dashboard(date(2026, 1, 1), date(2026, 2, 28), session=self.session)["monthly"]
        self.assertEqual(list(monthly.columns),
                         ["month", "visit_count", "visits_with_services", "revenue", "patient_count", "average_check"])
        self.assertEqual(monthly["patient_count"].tolist(), [2, 2])
        self.assertEqual(monthly["average_check"].tolist(), [Decimal("10000.00"), Decimal("27500.00")])

    def test_cohorts(self):
        cohorts = get_cohorts(date(2026, 3, 31), session=self.session)
        self.assertEqual(list(cohorts.columns), ["cohort", "months_since", "patients", "share"])
        rows = list(cohorts.itertuples(index=False, name=None))
        self.assertEqual(rows, [
            (date(2026, 1, 1), 0, 2, 1.0), (date(2026, 1, 1), 1, 1, 0.5), (date(2026, 1, 1), 2, 1, 0.5),
            (date(2026, 2, 1), 0, 1, 1.0),
        ])

    def test_treatment_flows(self):
        flows = get_treatment_flows(date(2026, 3, 31), session=self.session)
        self.assertEqual(list(flows.columns), ["source", "target", "patients"])
        self.assertEqual(set(flows.itertuples(index=False, name=None)), {
            ("Терапия", "Ортопедия", 1), ("Гигиена", "Терапия", 1), ("Гигиена", NO_RETURN, 1),
        })

    def test_daily_visits_fill_every_day(self):
        daily = get_daily_visits(date(2026, 1, 19), date(2026, 1, 21), session=self.session)
        self.assertEqual(list(daily.itertuples(index=False, name=None)), [
            (date(2026, 1, 19), 0, 0.0), (date(2026, 1, 20), 2, 16000.0), (date(2026, 1, 21), 0, 0.0),
        ])

    def test_month_direction_is_a_full_grid(self):
        grid = get_month_direction(date(2026, 1, 1), date(2026, 3, 31), session=self.session)
        self.assertEqual(list(grid.columns), ["month", "category", "revenue"])
        self.assertEqual(len(grid), 3 * 3)
        revenue = grid.set_index(["month", "category"])["revenue"]
        self.assertEqual(revenue[(date(2026, 1, 1), "Терапия")], 22000.0)
        self.assertEqual(revenue[(date(2026, 2, 1), "Ортопедия")], 50000.0)
        self.assertEqual(revenue[(date(2026, 3, 1), "Ортопедия")], 0.0)

    def test_empty_ranges_keep_columns(self):
        self.assertEqual(list(get_cohorts(date(2025, 1, 1), session=self.session).columns),
                         ["cohort", "months_since", "patients", "share"])
        self.assertTrue(get_treatment_flows(date(2025, 1, 1), session=self.session).empty)
        self.assertEqual(list(get_month_direction(date(2025, 1, 1), date(2025, 1, 31), session=self.session).columns),
                         ["month", "category", "revenue"])
