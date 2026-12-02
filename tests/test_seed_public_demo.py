from decimal import Decimal


from support import PostgresTestCase

from scripts.seed_demo import seed_demo_data
from scripts.seed_public_demo import AS_OF, PUBLIC_START, seed_public_demo
from src.analytics import get_dashboard
from src.personalization import get_offers


class PublicDemoSeedTest(PostgresTestCase):
    def test_demo_has_open_treatment_and_is_safe_to_run_twice(self):
        self.assertEqual(seed_demo_data(self.session), 12)
        self.assertGreater(seed_public_demo(self.session), 0)
        self.assertEqual(seed_public_demo(self.session), 0)

        dashboard = get_dashboard(PUBLIC_START, AS_OF, session=self.session)
        self.assertEqual(dashboard["kpis"]["patient_count"], 1918)
        self.assertEqual(dashboard["kpis"]["visit_count"], 8652)
        self.assertEqual(dashboard["kpis"]["visits_with_services"], 6191)
        self.assertEqual(round(dashboard["kpis"]["revenue"] / 1_000_000, 1), Decimal("129.2"))
        self.assertEqual(len(dashboard["monthly"]), 12)
        offers = get_offers(AS_OF, session=self.session)
        active = offers[offers["rule"].isin(("unfinished", "stage_review"))]
        self.assertEqual(len(active), 170)
        self.assertEqual(round(active["expected_payment"].sum() / 1_000_000, 1), 3.4)
        self.assertEqual(active["signal"].nunique(), 6)
