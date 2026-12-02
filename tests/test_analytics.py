from datetime import date, datetime
from decimal import Decimal
from unittest import TestCase

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from src.analytics import get_dashboard, get_day_summary, get_segments, revenue_concentration


class AnalyticsTest(TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        self.addCleanup(self.engine.dispose)
        self.session = Session(self.engine)
        self.addCleanup(self.session.close)
        for statement in (
            "CREATE TABLE visits (id INTEGER PRIMARY KEY, patient_id INTEGER, visit_date DATE, "
            "total_amount NUMERIC(14,2))",
            "CREATE TABLE services (id INTEGER PRIMARY KEY, name TEXT)",
            "CREATE TABLE visit_services (visit_id INTEGER, service_id INTEGER, "
            "quantity NUMERIC(18,3), line_amount NUMERIC(14,2))",
        ):
            self.session.execute(text(statement))

    def add_visit(self, visit_id, patient_id, visit_date, *lines, total_amount=None):
        if total_amount is None:
            total_amount = sum(Decimal(amount) for _, _, amount in lines)
        self.session.execute(
            text("INSERT INTO visits VALUES (:id, :patient_id, :visit_date, :total_amount)"),
            {"id": visit_id, "patient_id": patient_id, "visit_date": visit_date,
             "total_amount": str(total_amount)},
        )
        for service_id, quantity, amount in lines:
            self.session.execute(
                text("INSERT INTO visit_services VALUES (:visit_id, :service_id, :quantity, :amount)"),
                {"visit_id": visit_id, "service_id": service_id, "quantity": quantity, "amount": amount},
            )

    def test_visit_and_money_totals_preserve_empty_visits_and_refunds(self):
        self.add_visit(1, 1, "2026-01-01", (1, 2, "100.10"), (2, 1, "199.90"))
        self.add_visit(2, 2, "2026-01-15", (1, 1, "-20.00"))
        self.add_visit(3, 2, "2026-01-31")
        self.add_visit(4, None, "2026-02-01", (1, 1, "9.99"))

        kpis = get_dashboard(date(2026, 1, 1), date(2026, 1, 31), session=self.session)["kpis"]
        self.assertEqual(kpis["visit_count"], 3)
        self.assertEqual(kpis["visits_with_services"], 2)
        self.assertEqual(kpis["patient_count"], 2)
        self.assertEqual(kpis["revenue"], Decimal("280.00"))
        self.assertEqual(kpis["average_check"], Decimal("140.00"))
        self.assertEqual(kpis["average_revenue_per_visit"], Decimal("93.33"))

    def test_visit_and_service_revenue_use_separate_backend_fields(self):
        self.session.execute(text("INSERT INTO services VALUES (1, 'Alpha')"))
        self.add_visit(1, 1, "2026-01-01", (1, 1, "80.00"), total_amount="100.00")
        self.add_visit(2, 1, "2026-01-02", total_amount="20.00")
        start, end = date(2026, 1, 1), date(2026, 1, 31)

        dashboard = get_dashboard(start, end, session=self.session)
        self.assertEqual(dashboard["kpis"]["revenue"], Decimal("120.00"))
        self.assertEqual(dashboard["kpis"]["historical_ltv"], Decimal("120.00"))
        self.assertEqual(dashboard["top_services"]["revenue"].tolist(), [Decimal("80.00")])
        self.assertEqual(get_segments(end, session=self.session)["monetary"].tolist(), [Decimal("120.00")])

    def test_historical_ltv_includes_prior_visits_and_excludes_future_and_anonymous(self):
        self.add_visit(1, 1, "2025-12-01", (1, 1, "500.00"))
        self.add_visit(2, 2, "2026-01-01", (1, 1, "300.00"))
        self.add_visit(3, 3, "2026-01-01")
        self.add_visit(4, None, "2026-01-01", (1, 1, "5000.00"))
        self.add_visit(5, 1, "2026-02-01", (1, 1, "700.00"))

        kpis = get_dashboard(date(2026, 1, 1), date(2026, 1, 31), session=self.session)["kpis"]
        self.assertEqual(kpis["patient_count"], 2)
        self.assertEqual(kpis["historical_patient_count"], 3)
        self.assertEqual(kpis["historical_ltv"], Decimal("266.67"))
        self.assertEqual(kpis["revenue"], Decimal("5300.00"))

    def test_monthly_trend_fills_gaps_and_seasonality_uses_complete_months(self):
        self.add_visit(1, 1, "2026-01-15", (1, 1, "40"))
        self.add_visit(2, 1, "2026-03-15", (1, 1, "60"))
        self.add_visit(3, 2, "2026-04-02")
        dashboard = get_dashboard(date(2026, 1, 1), date(2026, 4, 30), session=self.session)

        self.assertEqual(dashboard["monthly"]["visit_count"].tolist(), [1, 0, 1, 1])
        self.assertEqual(
            dashboard["monthly"]["revenue"].tolist(),
            [Decimal("40.00"), Decimal("0.00"), Decimal("60.00"), Decimal("0.00")],
        )
        profile = dashboard["seasonality"].set_index("month_of_year")
        self.assertEqual(profile["months_observed"].tolist()[:4], [0, 1, 1, 0])
        self.assertEqual(profile.loc[2, "average_visits"], Decimal("0.00"))
        self.assertEqual(profile.loc[3, "average_revenue"], Decimal("60.00"))

    def test_seasonality_combines_observed_months_across_years(self):
        self.add_visit(1, 1, "2025-03-01", (1, 1, "100"))
        self.add_visit(2, 1, "2026-03-31", (1, 1, "300"))
        profile = get_dashboard(date(2025, 3, 1), date(2026, 3, 31), session=self.session)
        march = profile["seasonality"].set_index("month_of_year").loc[3]

        self.assertEqual(march["months_observed"], 2)
        self.assertEqual(march["average_visits"], Decimal("1.00"))
        self.assertEqual(march["average_revenue"], Decimal("200.00"))

    def test_later_visits_establish_coverage_without_adding_to_selected_totals(self):
        self.add_visit(1, 1, "2026-01-01")
        self.add_visit(2, 1, "2026-02-15", (1, 1, "60"))
        self.add_visit(3, 1, "2026-03-02", (1, 1, "900"))
        dashboard = get_dashboard(date(2026, 2, 1), date(2026, 2, 28), session=self.session)
        february = dashboard["seasonality"].set_index("month_of_year").loc[2]

        self.assertEqual(february["months_observed"], 1)
        self.assertEqual(february["average_revenue"], Decimal("60.00"))
        self.assertEqual(dashboard["kpis"]["historical_ltv"], Decimal("60.00"))

    def test_top_services_account_for_unknown_service_and_quantity(self):
        self.session.execute(text("INSERT INTO services VALUES (1, 'Alpha'), (2, 'Beta')"))
        self.add_visit(1, 1, "2026-01-01", (1, 2, "100.10"), (2, 1, "100.10"))
        self.add_visit(2, 2, "2026-01-02", (None, 1, "120.00"))
        rows = get_dashboard(date(2026, 1, 1), date(2026, 1, 31), session=self.session)["top_services"]

        self.assertEqual(rows["service_name"].tolist(), ["Услуга без названия", "Alpha", "Beta"])
        self.assertEqual(rows["revenue"].tolist(), [Decimal("120.00"), Decimal("100.10"), Decimal("100.10")])
        self.assertEqual(rows["quantity"].tolist(), [Decimal("1.000"), Decimal("2.000"), Decimal("1.000")])

    def test_equal_service_revenue_uses_name_order_after_summing_cents(self):
        self.session.execute(text("INSERT INTO services VALUES (1, 'Alpha'), (2, 'Zeta')"))
        self.add_visit(1, 1, "2026-01-01", (1, 1, "0.30"), (2, 1, "0.10"), (2, 1, "0.20"))
        rows = get_dashboard(date(2026, 1, 1), date(2026, 1, 31), session=self.session)["top_services"]

        self.assertEqual(rows["service_name"].tolist(), ["Alpha", "Zeta"])
        self.assertEqual(rows["revenue"].tolist(), [Decimal("0.30"), Decimal("0.30")])

    def test_empty_dashboard_has_zero_totals_and_stable_table_columns(self):
        dashboard = get_dashboard(date(2026, 1, 1), date(2026, 2, 28), session=self.session)
        self.assertEqual(dashboard["kpis"]["average_check"], Decimal("0.00"))
        self.assertEqual(dashboard["kpis"]["historical_ltv"], Decimal("0.00"))
        self.assertEqual(dashboard["monthly"]["visit_count"].tolist(), [0, 0])
        self.assertEqual(dashboard["seasonality"]["months_observed"].tolist(), [0] * 12)
        self.assertTrue(dashboard["top_services"].empty)
        self.assertEqual(list(dashboard["top_services"]), ["service_id", "service_name", "quantity", "revenue"])

    def test_reversed_range_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "start"):
            get_dashboard(date(2026, 2, 1), date(2026, 1, 1), session=self.session)

    def test_dashboard_rejects_timestamp_arguments_even_with_no_visits(self):
        day = date(2026, 1, 1)
        timestamp = datetime(2026, 1, 1, 12, 30)
        for start, end, parameter in ((timestamp, day, "start"), (day, timestamp, "end")):
            with self.subTest(parameter=parameter), self.assertRaisesRegex(TypeError, parameter):
                get_dashboard(start, end, session=self.session)

    def test_rfm_rejects_timestamp_even_with_no_visits(self):
        with self.assertRaisesRegex(TypeError, "as_of"):
            get_segments(datetime(2026, 1, 1, 12, 30), session=self.session)

    def test_rfm_excludes_future_and_preserves_overlapping_flags(self):
        self.add_visit(1, 1, "2026-01-02", (1, 1, "100.00"))
        self.add_visit(2, 1, "2026-07-02", (1, 1, "9000.00"))
        self.add_visit(3, 2, "2026-01-03", (1, 1, "200.00"))
        self.add_visit(4, 3, "2026-03-02", (1, 1, "200.00"))
        self.add_visit(5, 3, "2026-07-01", (1, 1, "100.00"))
        self.add_visit(6, 4, "2026-07-01", (1, 1, "200.00"))
        self.add_visit(7, 5, "2026-01-01")
        self.add_visit(8, 5, "2026-06-01")
        self.add_visit(9, 6, "2026-07-02")
        self.add_visit(10, None, "2026-07-01", (1, 1, "9000.00"))

        rows = get_segments(date(2026, 7, 1), session=self.session).set_index("patient_id")
        self.assertEqual(list(rows.index), [1, 2, 3, 4, 5])
        self.assertEqual(rows["recency_days"].tolist(), [180, 179, 0, 0, 30])
        self.assertEqual(rows["frequency"].tolist(), [1, 1, 2, 1, 2])
        self.assertEqual(rows["segment"].tolist(), ["inactive", "high_value", "high_value", "high_value", "regular"])
        self.assertEqual(rows["is_one_time"].tolist(), [True, True, False, True, False])
        self.assertEqual(rows["is_regular"].tolist(), [False, False, True, False, True])
        self.assertEqual(rows["is_high_value"].tolist(), [False, True, True, True, False])
        self.assertEqual(rows["monetary"].tolist(), [
            Decimal("100.00"), Decimal("200.00"), Decimal("300.00"), Decimal("200.00"), Decimal("0.00")
        ])

    def test_rfm_ignores_nonpositive_values_when_setting_the_threshold(self):
        self.add_visit(1, 1, "2026-07-01", (1, 1, "10.00"))
        self.add_visit(2, 2, "2026-07-01", (1, 1, "20.00"))
        self.add_visit(3, 3, "2026-07-01", (1, 1, "-20.00"))
        self.add_visit(4, 4, "2026-07-01")
        self.add_visit(5, 5, "2026-07-01")
        rows = get_segments(date(2026, 7, 1), session=self.session)
        self.assertEqual(rows["is_high_value"].tolist(), [False, True, False, False, False])
        self.assertEqual(rows["segment"].tolist(), ["one_time", "high_value", "one_time", "one_time", "one_time"])

    def test_empty_rfm_keeps_columns_available_for_filters(self):
        rows = get_segments(date(2026, 7, 1), session=self.session)
        self.assertTrue(rows.empty)
        self.assertEqual(list(rows), [
            "patient_id", "last_visit", "recency_days", "frequency", "monetary", "segment",
            "is_regular", "is_high_value", "is_one_time", "is_inactive",
        ])

    def test_day_summary_counts_one_day_and_ranks_its_services(self):
        self.session.execute(text("INSERT INTO services VALUES (1, 'Alpha'), (2, 'Beta')"))
        self.add_visit(1, 1, "2026-03-02", (1, 1, "100.00"), (2, 2, "300.00"))
        self.add_visit(2, 1, "2026-03-02", (1, 1, "150.00"))
        self.add_visit(3, 2, "2026-03-02", total_amount="0.00")
        self.add_visit(4, 3, "2026-03-03", (2, 1, "999.00"))

        summary = get_day_summary(date(2026, 3, 2), session=self.session)
        self.assertEqual((summary["visits"], summary["patients"]), (3, 2))
        self.assertEqual(summary["revenue"], Decimal("550.00"))
        self.assertEqual(summary["average_check"], Decimal("275.00"))
        self.assertEqual(summary["top_services"]["service_name"].tolist(), ["Beta", "Alpha"])
        self.assertEqual(summary["top_services"]["revenue"].tolist(), [Decimal("300.00"), Decimal("250.00")])

    def test_day_summary_of_an_empty_day_is_zero(self):
        summary = get_day_summary(date(2026, 3, 2), session=self.session)
        self.assertEqual((summary["visits"], summary["revenue"]), (0, Decimal("0.00")))
        self.assertTrue(summary["top_services"].empty)

    def test_revenue_concentration_finds_the_share_behind_80_percent(self):
        curve, top80 = revenue_concentration([Decimal("800"), Decimal("100"), Decimal("50"), Decimal("50"), Decimal("-20")])
        self.assertEqual(top80, 0.2)
        self.assertEqual(curve.iloc[0].tolist(), [0.0, 0.0])
        self.assertEqual(curve.iloc[-1].tolist(), [1.0, 1.0])
        self.assertEqual(len(curve), 6)

    def test_revenue_concentration_of_nothing_is_empty(self):
        curve, top80 = revenue_concentration([])
        self.assertEqual((len(curve), top80), (1, 0.0))
