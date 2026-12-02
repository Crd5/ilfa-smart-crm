from datetime import date

from src.analytics import get_ltv_by_first_category
from tests.support import PostgresTestCase

FILLING = "Лечение глубоко кариеса под увеличением 3-я категория"
HYGIENE = "Профессиональная гигиена полости рта"
CROWN = "Коронка из диоксид-циркония( метод окрашивания)"


class LtvTest(PostgresTestCase):
    def test_ltv_groups_patients_by_their_first_visit_and_counts_all_later_money(self):
        self.add_visit(1, date(2026, 1, 5), (HYGIENE, 4000))
        self.add_visit(1, date(2026, 2, 7), (CROWN, 50000))
        self.add_visit(2, date(2026, 1, 20), (HYGIENE, 6000))
        self.add_visit(3, date(2026, 2, 1), (FILLING, 9000))
        self.add_visit(3, date(2026, 5, 1), (FILLING, 9000))  # after as_of: not counted

        ltv = get_ltv_by_first_category(date(2026, 3, 1), session=self.session)
        self.assertEqual(list(ltv.columns), ["category", "patients", "ltv", "revenue"])
        rows = {row.category: (row.patients, row.ltv) for row in ltv.itertuples()}
        self.assertEqual(rows, {"Гигиена": (2, 30000.0), "Терапия": (1, 9000.0)})
        self.assertEqual(ltv["category"].tolist(), ["Гигиена", "Терапия"])

    def test_ltv_without_visits_keeps_columns(self):
        ltv = get_ltv_by_first_category(date(2026, 3, 1), session=self.session)
        self.assertTrue(ltv.empty)
        self.assertEqual(list(ltv.columns), ["category", "patients", "ltv", "revenue"])
