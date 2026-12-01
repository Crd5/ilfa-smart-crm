from unittest import TestCase

from src.economics import campaign_roi, in_control_group


class EconomicsTest(TestCase):
    def test_roi_follows_the_formula_from_the_plan(self):
        result = campaign_roi(audience=1000, uplift=0.05, average_check=20000, margin=0.4, cost_per_contact=10)
        self.assertEqual(result["returned"], 50)
        self.assertEqual(result["revenue"], 1_000_000)
        self.assertEqual(result["costs"], 10_000)
        self.assertEqual(result["profit"], 390_000)
        self.assertEqual(result["roi"], 39)

    def test_roi_without_costs_is_undefined(self):
        self.assertIsNone(campaign_roi(10, 0.1, 1000, 0.4, 0)["roi"])

    def test_control_group_is_stable_and_close_to_the_share(self):
        groups = [in_control_group(patient_id) for patient_id in range(1, 2001)]
        self.assertEqual(groups, [in_control_group(patient_id) for patient_id in range(1, 2001)])
        self.assertAlmostEqual(sum(groups) / len(groups), 0.2, delta=0.03)
