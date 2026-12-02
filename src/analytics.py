"""Read-only dashboard and patient segmentation over the visit schema."""

from calendar import monthrange
from collections import defaultdict
from collections.abc import Iterator
from datetime import date, datetime, timedelta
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
MONTHLY_COLUMNS = ("month", "visit_count", "visits_with_services", "revenue", "patient_count", "average_check")
COHORT_COLUMNS = ("cohort", "months_since", "patients", "share")
FLOW_COLUMNS = ("source", "target", "patients")
DAILY_COLUMNS = ("day", "visits", "revenue")
MONTH_DIRECTION_COLUMNS = ("month", "category", "revenue")
NO_RETURN = "Не вернулись"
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
    monthly_rows: list[tuple],
    coverage_start: date | None,
    coverage_end: date | None,
) -> pd.DataFrame:
    observations = defaultdict(list)
    if coverage_start is not None and coverage_end is not None:
        for month, count, _, revenue, *_ in monthly_rows:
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
        date(int(row_year), int(row_month), 1): (count, with_services, revenue, patients)
        for row_year, row_month, count, with_services, revenue, patients in session.execute(
            select(year, month, func.count(), visits_with_services, func.sum(visits.c.total_amount),
                   func.count(func.distinct(visits.c.patient_id)))
            .where(visits.c.visit_date.between(start, end))
            .group_by(year, month)
        )
    }
    monthly_rows = []
    for month_start in _month_starts(start, end):
        count, with_services, month_revenue, patients = monthly_counts.get(month_start, (0, 0, ZERO, 0))
        monthly_rows.append((month_start, count, with_services, month_revenue, patients,
                             _mean(month_revenue, with_services)))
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


def _first_of_month(value: date) -> date:
    return value.replace(day=1)


def _months_between(earlier: date, later: date) -> int:
    return (later.year - earlier.year) * 12 + later.month - earlier.month


def get_cohorts(as_of: date, *, session: Session) -> pd.DataFrame:
    """Retention by month of the first visit.

    cohort is the first day of the first-visit month, months_since counts months
    after it (0 is the cohort month itself), patients is how many of the cohort
    visited in that month and share is patients divided by the cohort size.
    """
    _require_date(as_of, "as_of")
    rows = session.execute(
        select(visits.c.patient_id, visits.c.visit_date)
        .where(visits.c.visit_date <= as_of, visits.c.patient_id.is_not(None))
    ).all()
    if not rows:
        return pd.DataFrame(columns=COHORT_COLUMNS)
    frame = pd.DataFrame(rows, columns=["patient_id", "visit_date"])
    frame["month"] = frame["visit_date"].map(_first_of_month)
    frame["cohort"] = frame.groupby("patient_id")["month"].transform("min")
    frame["months_since"] = [_months_between(c, m) for c, m in zip(frame["cohort"], frame["month"])]
    sizes = frame.groupby("cohort")["patient_id"].nunique()
    result = (frame.groupby(["cohort", "months_since"])["patient_id"].nunique()
              .rename("patients").reset_index())
    result["share"] = (result["patients"] / result["cohort"].map(sizes)).round(4)
    return result.sort_values(["cohort", "months_since"], ignore_index=True)[list(COHORT_COLUMNS)]


def _visit_categories(as_of: date, session: Session) -> pd.DataFrame:
    """One row per visit with services: patient, date and the category that earned the most."""
    from src.personalization import load_history  # personalization imports this module

    lines = load_history(as_of, session=session)
    lines = lines[(lines["service"] != "") & lines["patient_id"].notna()].copy()
    lines["amount"] = pd.to_numeric(lines["amount"], errors="coerce").fillna(0)
    by_category = lines.groupby(["visit_id", "patient_id", "visit_date", "category"], as_index=False)["amount"].sum()
    by_category = by_category.sort_values(["visit_id", "amount", "category"], ascending=[True, False, True])
    return by_category.drop_duplicates("visit_id").sort_values(["patient_id", "visit_date", "visit_id"])


def get_treatment_flows(as_of: date, *, session: Session) -> pd.DataFrame:
    """Where patients go after the first visit: source and target are service categories.

    The category of a visit is the one with the largest service revenue in it.
    Patients without a second visit flow to "Не вернулись". source and target
    can be equal (therapy followed by therapy), so a Sankey needs separate
    left and right nodes.
    """
    _require_date(as_of, "as_of")
    visits_by_patient = _visit_categories(as_of, session)
    if visits_by_patient.empty:
        return pd.DataFrame(columns=FLOW_COLUMNS)
    pairs = []
    for _, patient_visits in visits_by_patient.groupby("patient_id", sort=False):
        categories = patient_visits["category"].tolist()
        pairs.append((categories[0], categories[1] if len(categories) > 1 else NO_RETURN))
    result = pd.DataFrame(pairs, columns=["source", "target"]).value_counts().rename("patients").reset_index()
    return result.sort_values(["patients", "source", "target"], ascending=[False, True, True],
                              ignore_index=True)[list(FLOW_COLUMNS)]


LTV_COLUMNS = ("category", "patients", "ltv", "revenue")


def get_ltv_by_first_category(as_of: date, *, session: Session) -> pd.DataFrame:
    """Average lifetime revenue per patient, grouped by the category of the first visit with services.

    LTV is the sum of all visit totals up to as_of (float roubles, chart only).
    Patients whose visits never had services have no first category and stay out.
    """
    _require_date(as_of, "as_of")
    first = _visit_categories(as_of, session).drop_duplicates("patient_id")[["patient_id", "category"]]
    money = get_segments(as_of, session=session)[["patient_id", "monetary"]]
    joined = first.merge(money, on="patient_id")
    if joined.empty:
        return pd.DataFrame(columns=LTV_COLUMNS)
    joined["monetary"] = joined["monetary"].astype(float)
    result = joined.groupby("category").agg(patients=("patient_id", "count"), revenue=("monetary", "sum")).reset_index()
    result["ltv"] = result["revenue"] / result["patients"]
    return result.sort_values(["ltv", "category"], ascending=[False, True], ignore_index=True)[list(LTV_COLUMNS)]


def revenue_concentration(amounts) -> tuple[pd.DataFrame, float]:
    """Pareto curve: share of revenue from the top share of patients, sorted by spending.

    Returns the curve (patient_share, revenue_share, both 0..1, starting at 0)
    and the smallest patient share that brings 80% of revenue. Refunds count as zero.
    """
    values = sorted((max(float(a), 0.0) for a in amounts), reverse=True)
    total = sum(values)
    if not values or total == 0:
        return pd.DataFrame({"patient_share": [0.0], "revenue_share": [0.0]}), 0.0
    shares, running, top80 = [(0.0, 0.0)], 0.0, None
    for index, value in enumerate(values, start=1):
        running += value
        shares.append((index / len(values), running / total))
        if top80 is None and running / total >= 0.8 - 1e-12:
            top80 = index / len(values)
    return pd.DataFrame(shares, columns=["patient_share", "revenue_share"]), top80


def _validate_range(start: date, end: date) -> None:
    _require_date(start, "start")
    _require_date(end, "end")
    if start > end:
        raise ValueError("start must be on or before end")


def get_daily_visits(start: date, end: date, *, session: Session) -> pd.DataFrame:
    """Every day of an inclusive range with visit count and revenue (float roubles, chart only)."""
    _validate_range(start, end)
    totals = {
        day: (count, revenue)
        for day, count, revenue in session.execute(
            select(visits.c.visit_date, func.count(), func.coalesce(func.sum(visits.c.total_amount), ZERO))
            .where(visits.c.visit_date.between(start, end))
            .group_by(visits.c.visit_date)
        )
    }
    rows = []
    day = start
    while day <= end:
        count, revenue = totals.get(day, (0, ZERO))
        rows.append((day, int(count), float(revenue)))
        day += timedelta(days=1)
    return pd.DataFrame(rows, columns=DAILY_COLUMNS)


class DaySummary(TypedDict):
    visits: int
    patients: int
    revenue: Decimal
    average_check: Decimal
    top_services: pd.DataFrame


def get_day_summary(day: date, *, session: Session) -> DaySummary:
    """One calendar day: visits, patients, revenue and the services that earned most."""
    _require_date(day, "day")
    has_service = select(1).where(visit_services.c.visit_id == visits.c.id).exists()
    count, with_services, patients, revenue = session.execute(
        select(func.count(), func.count().filter(has_service), func.count(func.distinct(visits.c.patient_id)),
               func.coalesce(func.sum(visits.c.total_amount), ZERO))
        .where(visits.c.visit_date == day)
    ).one()
    revenue = Decimal(revenue).quantize(KOPECK)
    return {
        "visits": count,
        "patients": patients,
        "revenue": revenue,
        "average_check": _mean(revenue, with_services),
        "top_services": _top_services(day, day, session),
    }


def get_month_direction(start: date, end: date, *, session: Session) -> pd.DataFrame:
    """Service revenue per month and category (float roubles, chart only).

    Every month of the range is paired with every category that earned money in
    it at least once, missing pairs are zero, so 3D bars form a full grid.
    """
    from src.personalization import category  # personalization imports this module

    _validate_range(start, end)
    rows = session.execute(
        select(visits.c.visit_date, services.c.name, visit_services.c.line_amount)
        .select_from(
            visit_services.join(visits, visit_services.c.visit_id == visits.c.id)
            .outerjoin(services, services.c.id == visit_services.c.service_id)
        )
        .where(visits.c.visit_date.between(start, end))
    ).all()
    frame = pd.DataFrame(rows, columns=["visit_date", "service", "revenue"])
    if frame.empty:
        return pd.DataFrame(columns=MONTH_DIRECTION_COLUMNS)
    names = frame["service"].fillna("").unique()
    categories = {name: category(name) for name in names}
    frame["category"] = frame["service"].fillna("").map(categories)
    frame["month"] = frame["visit_date"].map(_first_of_month)
    frame["revenue"] = frame["revenue"].astype(float)
    totals = frame.groupby(["month", "category"])["revenue"].sum()
    grid = pd.MultiIndex.from_product(
        [list(_month_starts(start, end)), sorted(frame["category"].unique())], names=["month", "category"],
    )
    result = totals.reindex(grid, fill_value=0.0).round(2).reset_index()
    return result[list(MONTH_DIRECTION_COLUMNS)]
