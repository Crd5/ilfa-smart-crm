"""Read-only dashboard and patient segmentation over the visit schema."""

from calendar import monthrange
from collections import defaultdict
from collections.abc import Iterator
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import TypedDict

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.db.models import Service, Visit, VisitService

visits = Visit.__table__
services = Service.__table__
visit_services = VisitService.__table__

ZERO = Decimal("0.00")
KOPECK = Decimal("0.01")
INACTIVE_DAYS = 180
TOP_SERVICES_LIMIT = 10
MONTHLY_COLUMNS = ("month", "visit_count", "visits_with_services", "revenue")
SEASONALITY_COLUMNS = ("month_of_year", "months_observed", "average_visits", "average_revenue")
TOP_SERVICES_COLUMNS = ("service_id", "service_name", "quantity", "revenue")
SEGMENT_COLUMNS = (
    "patient_id", "last_visit", "recency_days", "frequency", "monetary", "segment",
    "is_regular", "is_high_value", "is_one_time", "is_inactive",
)


class DashboardKpis(TypedDict):
    visit_count: int
    visits_with_services: int
    patient_count: int
    revenue: Decimal
    average_check: Decimal
    average_revenue_per_visit: Decimal
    historical_ltv: Decimal
    historical_patient_count: int


class Dashboard(TypedDict):
    kpis: DashboardKpis
    monthly: pd.DataFrame
    seasonality: pd.DataFrame
    top_services: pd.DataFrame


def _require_date(value: date, parameter: str) -> None:
    if not isinstance(value, date) or isinstance(value, datetime):
        raise TypeError(f"{parameter} must be a datetime.date without a time component")


def _mean(total: Decimal, count: int) -> Decimal:
    return (total / count).quantize(KOPECK, rounding=ROUND_HALF_UP) if count else ZERO


def _month_starts(start: date, end: date) -> Iterator[date]:
    month = start.replace(day=1)
    last_month = end.replace(day=1)
    while month < last_month:
        yield month
        if month.month == 12:
            month = date(month.year + 1, 1, 1)
        else:
            month = month.replace(month=month.month + 1)
    yield last_month


def _seasonality(
    monthly_rows: list[tuple[date, int, int, Decimal]],
    coverage_start: date | None,
    coverage_end: date | None,
) -> pd.DataFrame:
    observations = defaultdict(list)
    if coverage_start is not None and coverage_end is not None:
        for month, count, _, revenue in monthly_rows:
            last_day = month.replace(day=monthrange(month.year, month.month)[1])
            if coverage_start <= month and last_day <= coverage_end:
                observations[month.month].append((count, revenue))

    rows = []
    for month in range(1, 13):
        observed = observations[month]
        size = len(observed)
        average_visits = _mean(Decimal(sum(count for count, _ in observed)), size) if size else None
        average_revenue = _mean(sum((revenue for _, revenue in observed), ZERO), size) if size else None
        rows.append((month, size, average_visits, average_revenue))
    return pd.DataFrame(rows, columns=SEASONALITY_COLUMNS)


def _top_services(start: date, end: date, session: Session) -> pd.DataFrame:
    name = func.coalesce(func.nullif(services.c.name, ""), "Услуга без названия")
    # SQLite can introduce a fractional kopeck when adding NUMERIC values.
    # Round before ranking so equal amounts use the documented tie-breakers.
    revenue = func.round(
        func.coalesce(func.sum(visit_services.c.line_amount), ZERO),
        2,
        type_=visit_services.c.line_amount.type,
    )
    rows = session.execute(
        select(
            visit_services.c.service_id,
            name,
            func.coalesce(func.sum(visit_services.c.quantity), Decimal("0.000")),
            revenue,
        )
        .select_from(
            visit_services.join(visits, visit_services.c.visit_id == visits.c.id)
            .outerjoin(services, services.c.id == visit_services.c.service_id)
        )
        .where(visits.c.visit_date.between(start, end))
        .group_by(visit_services.c.service_id, services.c.name)
        .order_by(revenue.desc(), name, visit_services.c.service_id.asc().nulls_last())
        .limit(TOP_SERVICES_LIMIT)
    ).all()
    frame = pd.DataFrame.from_records(rows, columns=TOP_SERVICES_COLUMNS)
    frame["service_id"] = pd.array([row[0] for row in rows], dtype="Int64")
    return frame


def get_dashboard(start: date, end: date, *, session: Session) -> Dashboard:
    """Return KPIs and chart data for an inclusive date range."""
    _require_date(start, "start")
    _require_date(end, "end")
    if start > end:
        raise ValueError("start must be on or before end")

    year = func.extract("year", visits.c.visit_date)
    month = func.extract("month", visits.c.visit_date)
    has_service = select(1).where(visit_services.c.visit_id == visits.c.id).exists()
    visits_with_services = func.count().filter(has_service)
    monthly_counts = {
        date(int(row_year), int(row_month), 1): (count, with_services, revenue)
        for row_year, row_month, count, with_services, revenue in session.execute(
            select(year, month, func.count(), visits_with_services, func.sum(visits.c.total_amount))
            .where(visits.c.visit_date.between(start, end))
            .group_by(year, month)
        )
    }
    monthly_rows = [
        (month_start, *monthly_counts.get(month_start, (0, 0, ZERO)))
        for month_start in _month_starts(start, end)
    ]
    visit_count = sum(row[1] for row in monthly_rows)
    service_visit_count = sum(row[2] for row in monthly_rows)
    revenue = sum((row[3] for row in monthly_rows), ZERO)
    patient_count = session.execute(
        select(func.count(func.distinct(visits.c.patient_id)))
        .where(visits.c.visit_date.between(start, end))
    ).scalar_one()

    historical_count, historical_revenue = session.execute(
        select(
            func.count(func.distinct(visits.c.patient_id)),
            func.coalesce(func.sum(visits.c.total_amount), ZERO),
        ).where(visits.c.visit_date <= end, visits.c.patient_id.is_not(None))
    ).one()
    first_visit, last_visit = session.execute(
        select(func.min(visits.c.visit_date), func.max(visits.c.visit_date))
    ).one()
    coverage_start = max(start, first_visit) if first_visit is not None else None
    coverage_end = min(end, last_visit) if last_visit is not None else None

    return {
        "kpis": {
            "visit_count": visit_count,
            "visits_with_services": service_visit_count,
            "patient_count": patient_count,
            "revenue": revenue,
            "average_check": _mean(revenue, service_visit_count),
            "average_revenue_per_visit": _mean(revenue, visit_count),
            "historical_ltv": _mean(historical_revenue, historical_count),
            "historical_patient_count": historical_count,
        },
        "monthly": pd.DataFrame(monthly_rows, columns=MONTHLY_COLUMNS),
        "seasonality": _seasonality(monthly_rows, coverage_start, coverage_end),
        "top_services": _top_services(start, end, session),
    }


def get_segments(as_of: date, *, session: Session) -> pd.DataFrame:
    """Return RFM values and overlapping segment flags as of the given date."""
    _require_date(as_of, "as_of")
    patients = session.execute(
        select(
            visits.c.patient_id,
            func.max(visits.c.visit_date),
            func.count(),
            func.sum(visits.c.total_amount),
        )
        .where(visits.c.visit_date <= as_of, visits.c.patient_id.is_not(None))
        .group_by(visits.c.patient_id)
        .order_by(visits.c.patient_id)
    ).all()

    positive_amounts = sorted(amount for _, _, _, amount in patients if amount > ZERO)
    # Nearest-rank 75th percentile. All ties at the boundary share the flag.
    rank = (3 * len(positive_amounts) + 3) // 4
    upper_quartile = positive_amounts[rank - 1] if rank else None
    rows = []
    for patient_id, last_visit, frequency, amount in patients:
        recency = (as_of - last_visit).days
        is_regular = frequency >= 2
        is_high_value = upper_quartile is not None and amount >= upper_quartile
        is_inactive = recency >= INACTIVE_DAYS
        if is_inactive:
            segment = "inactive"
        elif is_high_value:
            segment = "high_value"
        elif is_regular:
            segment = "regular"
        else:
            segment = "one_time"
        rows.append((
            patient_id, last_visit, recency, frequency, amount, segment,
            is_regular, is_high_value, frequency == 1, is_inactive,
        ))

    return pd.DataFrame(rows, columns=SEGMENT_COLUMNS)
