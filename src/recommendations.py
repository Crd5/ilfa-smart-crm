"""Build explainable outreach suggestions from confirmed service mappings."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import date
from typing import Literal

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from .analytics import get_segments, visit_services, visits


@dataclass(frozen=True)
class ServiceRule:
    """Classify a known service ID. Opening and closing share a stage code."""

    kind: Literal["hygiene", "implant", "stage_open", "stage_complete"]
    stage: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in ("hygiene", "implant", "stage_open", "stage_complete"):
            raise ValueError(f"Неизвестный тип правила услуги: {self.kind!r}.")
        if self.kind in ("stage_open", "stage_complete"):
            stage = self.stage.strip() if isinstance(self.stage, str) else ""
            if not stage:
                raise ValueError("Для открытия и завершения нужен код этапа.")
            object.__setattr__(self, "stage", stage)


@dataclass(frozen=True)
class _Recommendation:
    rule: str
    reason: str
    offer: str
    message: str
    priority: int
    requires_review: bool = False


_COLUMNS = [
    "patient_id", "segment", "rule", "reason", "offer", "message", "priority", "requires_review",
]


def _choose_recommendation(
    history: list[tuple[date, ServiceRule | None]],
    as_of: date,
    is_inactive: bool,
    recency_days: int,
) -> _Recommendation | None:
    opened = defaultdict(set)
    completed = defaultdict(set)
    last_implant = None
    last_hygiene = None
    only_hygiene = bool(history)

    # History is ordered by visit date. Without a treatment ID, multiple rows for
    # the same stage, action and date count as one observation.
    for visit_date, rule in history:
        if rule is None or rule.kind != "hygiene":
            only_hygiene = False
        if rule is None:
            continue
        if rule.kind == "hygiene":
            last_hygiene = visit_date
        elif rule.kind == "implant":
            last_implant = visit_date
        elif rule.kind == "stage_open":
            opened[rule.stage].add(visit_date)
        elif rule.kind == "stage_complete":
            completed[rule.stage].add(visit_date)

    unresolved = []
    for stage, opening_dates in opened.items():
        completion_dates = completed.get(stage, set())
        pending = []
        latest_match = None
        for observed_on in sorted(opening_dates | completion_dates):
            if observed_on in opening_dates:
                pending.append(observed_on)
            if observed_on in completion_dates and pending:
                # Pair with the most recent possible opening, including that day.
                pending.pop()
                latest_match = observed_on
        if pending:
            opened_on = pending[-1]
            ambiguous = latest_match is not None and opened_on <= latest_match
            unresolved.append((opened_on, ambiguous))

    if unresolved:
        opened_on, ambiguous = max(unresolved)
        if ambiguous:
            reason = (
                "У этапа несколько дат начала. Нужно сопоставить завершения с визитами, "
                f"включая запись от {opened_on:%d.%m.%Y}."
            )
        else:
            reason = f"В визите от {opened_on:%d.%m.%Y} записано начало этапа. Завершение в истории не найдено."
        return _Recommendation(
            rule="stage_review",
            reason=reason,
            offer="Проверить историю лечения",
            message="",
            priority=100,
            requires_review=True,
        )

    if (
        last_implant is not None
        and as_of.year > last_implant.year
        and (last_hygiene is None or last_hygiene <= last_implant)
    ):
        try:
            anniversary = last_implant.replace(year=last_implant.year + 1)
        except ValueError:
            anniversary = last_implant.replace(year=last_implant.year + 1, day=28)
        if as_of >= anniversary:
            return _Recommendation(
                rule="implant_hygiene",
                reason=f"С установки импланта {last_implant:%d.%m.%Y} прошёл как минимум год. "
                "Гигиена после установки в истории не записана.",
                offer="Пригласить на профессиональную гигиену",
                message="Здравствуйте! Приглашаем вас на профессиональную гигиену после установки импланта. "
                "Если вам удобно, подберём время визита.",
                priority=80,
            )

    if only_hygiene:
        return _Recommendation(
            rule="hygiene_only",
            reason="Все записанные услуги пациента относятся к гигиене.",
            offer="Предложить профилактический осмотр",
            message="Здравствуйте! Если вам удобно, можем подобрать время "
            "для профилактического осмотра зубов.",
            priority=60,
        )

    if is_inactive:
        return _Recommendation(
            rule="inactive",
            reason=f"С последнего визита прошло {recency_days} дней.",
            offer="Пригласить на осмотр",
            message="Здравствуйте! Если хотите запланировать следующий осмотр, "
            "поможем подобрать удобное время.",
            priority=40,
        )
    return None


def get_recommendations(
    as_of: date,
    *,
    session: Session,
    service_rules: Mapping[int, ServiceRule] | None = None,
    signals: Mapping[int, str] | None = None,
) -> pd.DataFrame:
    """Return the highest priority applicable suggestion per patient as of a date.

    Without service mappings only the inactive-patient rule is available.
    `signals` maps a patient to the reason why treatment looks unfinished
    (comments, paused orthodontics). The session is owned by the caller.
    """
    segments = get_segments(as_of, session=session)
    history = defaultdict(list)

    if service_rules and not segments.empty:
        statement = (
            select(visits.c.patient_id, visits.c.visit_date, visit_services.c.service_id)
            .join(visit_services, visits.c.id == visit_services.c.visit_id)
            .where(
                visits.c.patient_id.is_not(None),
                visits.c.visit_date <= as_of,
                visit_services.c.quantity > 0,
                visit_services.c.line_amount >= 0,
            )
            .order_by(visits.c.visit_date)
        )
        for patient_id, visit_date, service_id in session.execute(statement):
            rule = service_rules.get(service_id) if service_id is not None else None
            history[patient_id].append((visit_date, rule))

    suggestions = []
    for segment in segments.itertuples(index=False):
        recommendation = _choose_recommendation(
            history.get(segment.patient_id, []), as_of, segment.is_inactive, segment.recency_days,
        )
        reason = (signals or {}).get(segment.patient_id)
        if reason and (recommendation is None or recommendation.priority < 90):
            recommendation = _Recommendation(
                rule="unfinished",
                reason=reason,
                offer="Связаться и договориться о завершении лечения",
                message="",
                priority=90,
                requires_review=True,
            )
        if recommendation is not None:
            suggestions.append({
                "patient_id": segment.patient_id,
                "segment": segment.segment,
                **asdict(recommendation),
            })

    result = pd.DataFrame(suggestions, columns=_COLUMNS)
    return result.sort_values(["priority", "patient_id"], ascending=[False, True], ignore_index=True)
