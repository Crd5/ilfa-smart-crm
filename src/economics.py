"""Scenario economics of a patient return campaign.

extra revenue = audience x conversion uplift x average check
ROI = (extra revenue x margin - costs) / costs
"""

from hashlib import sha256


def campaign_roi(audience: int, uplift: float, average_check: float, margin: float,
                 cost_per_contact: float, fixed_cost: float = 0.0) -> dict:
    """uplift and margin are shares: 0.05 means 5%."""
    returned = audience * uplift
    revenue = returned * average_check
    costs = audience * cost_per_contact + fixed_cost
    profit = revenue * margin - costs
    return {
        "returned": returned,
        "revenue": revenue,
        "costs": costs,
        "profit": profit,
        "roi": profit / costs if costs else None,
    }


def in_control_group(patient_id: int, share: float = 0.2) -> bool:
    """Stable random split: the same patient always lands in the same group."""
    bucket = int(sha256(f"ilfa-control:{patient_id}".encode()).hexdigest(), 16) % 100
    return bucket < share * 100
