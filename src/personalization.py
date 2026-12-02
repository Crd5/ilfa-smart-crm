"""Outreach offers: service categories, unfinished treatment, recommendations and tone.

Everything here is a plain keyword rule, so a clinic employee can read and
change it. Rules were checked on the archive: "Прочее" is 0.6% of revenue.
"""

import re
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Literal

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.analytics import get_segments, visit_services, visits
from src.db.models import Patient, Service, Visit, VisitService
from src.names import display_name

# The first matching category wins, so the order matters:
# "ортодонтический миниимплантат" is orthodontics, not implantation.
CATEGORIES = [
    ("Ортодонтия", r"ортодонт|брекет|элайнер|капп|ретейнер|ретенц|хааса|расширя|твин|трейнер|пластинк"
                   r"|миниимплант|дуг|аппарат|миогимнаст|лицев|подбородоч|эластичн|фоксиспот|set-up"),
    ("Детская стоматология", r"молочн|детск|сменный|временный\" прикус|герметизац"),
    ("Имплантация", r"имплант|формировател|абатмент|синус|костн|мембран|аугментац|мультиюнит|колпачк"),
    ("Ортопедия", r"коронк|вкладк|винир|протез|накладк|[еe]\.max|циркон|мост"),
    ("Гигиена", r"гигиен|air ?flow|фторир|отбелив|чистк"),
    ("Эндодонтия", r"канал|эндо|пульп|периодонт"),
    ("Хирургия", r"удален|кюретаж|шв|разрез|резекц|капюшон|пластика|уздечк|цистэкт|трансплантат"),
    ("Терапия", r"кариес|пломб|реставрац|препарир|cofferdam|коффердам|optragate|изоляц|штифт|композит|билд"),
    ("Диагностика", r"кт|томограф|рентген|снимок|при[её]м|осмотр|консультац|диагност|сканирован|ортопантом"
                    r"|аксиограф|функциональн|сплинт|моделирован|оттиск|шаблон|чекап|дизайн"),
    ("Анестезия", r"анестез|седац|закись"),
]

IMPLANT = r"установка имплант"
IMPLANT_CROWN = r"(?:коронк|протез|мост).*имплант"
TEMPORARY = r"временн\w* (?:коронк|пломб)"
PERMANENT = r"коронк|вкладк|винир"
# Prices of the stage that closes a temporary restoration (S5): fillings and crowns.
PERMANENT_FILLING = r"лечени\w* .*кариес|эстетическая реставрац"
PERMANENT_CROWN = r"^(?:коронка|керамическ\w* (?:вкладк|винир)|композитная вкладка)"
# Fixing the finished restoration also closes the stage (seen in 24 of 75 open cases in the archive).
FIXATION = r"фиксаци\w* реставрац"
ORTHO_VISIT = r"ортодонтическая коррекция|плановое посещение"
ORTHO_PAUSE_DAYS = 75  # corrections are planned about once a month

OPEN_COMMENT = re.compile(r"жд[её]м\s*(работ|заказ)|примерк|доплат|предоплат|аванс", re.IGNORECASE)
EXTRA_PAYMENT = re.compile(r"доплат\w*[^\d]{0,25}(\d{1,3}(?:\s?\d{3})+|\d{2,3}(?=\s*(?:к\b|тр)))\s*(к\b|тр)?", re.IGNORECASE)
# Doctor names inside service titles: "(Фамилия И.О. кмн)", "(Фамилия И.О)" or a trailing "Фамилия И.О.".
DOCTOR_IN_NAME = re.compile(r"\s*\(\s*[А-ЯЁ][а-яё]+ [А-ЯЁ]\.\s?[А-ЯЁ]\.?[^)]*\)\.?"
                            r"|\s*[А-ЯЁ][а-яё]+ [А-ЯЁ]\.\s?[А-ЯЁ]\.?(?=\s*$|[,;])")

TONES = {
    "parent": "Родителю",
    "reliability": "Надёжность",
    "care": "Забота",
}
TONE_LINES = {
    "parent": "Врач работает с детьми без спешки и объясняет каждый шаг, лечим без боли.",
    "reliability": "На выполненные работы действует гарантия клиники, а контрольный визит помогает её сохранить.",
    "care": "",
}
MESSAGES = {
    "unfinished": "Здравствуйте! Мы помним, что лечение у вас ещё не завершено. "
                  "Подскажите, когда вам удобно продолжить, и мы подберём время.",
    "stage_review": "Здравствуйте! Хотим уточнить, как вы себя чувствуете после лечения, "
                    "и подобрать время для следующего этапа.",
}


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
    care: Mapping[int, "_Recommendation"] | None = None,
) -> pd.DataFrame:
    """Return the highest priority applicable suggestion per patient as of a date.

    Without service mappings only the inactive-patient rule is available.
    `signals` maps a patient to the reason why treatment looks unfinished
    (comments, paused orthodontics). `care` maps a patient to a periodic care
    reason (see care_recommendations); it wins only over lower priorities.
    The session is owned by the caller.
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
        extra = (care or {}).get(segment.patient_id)
        if extra and (recommendation is None or recommendation.priority < extra.priority):
            recommendation = extra
        if recommendation is not None:
            suggestions.append({
                "patient_id": segment.patient_id,
                "segment": segment.segment,
                **asdict(recommendation),
            })

    result = pd.DataFrame(suggestions, columns=_COLUMNS)
    return result.sort_values(["priority", "patient_id"], ascending=[False, True], ignore_index=True)


def category(service_name: str) -> str:
    name = service_name.lower()
    return next((title for title, pattern in CATEGORIES if re.search(pattern, name)), "Прочее")


def display_service(service_name: str) -> str:
    """Remove a doctor's name in brackets that some price list items contain."""
    return DOCTOR_IN_NAME.sub("", service_name)


def doctor_alias(doctor_id: int | None) -> str:
    """The interface shows doctors by number: the archive keeps their real names."""
    return f"Врач {doctor_id:02d}" if doctor_id else "Врач не указан"


def extra_payment(comment: str | None) -> int:
    """Read "ДОПЛАТА 60000" or "доплатить 39К" from a free text comment."""
    match = EXTRA_PAYMENT.search(comment or "")
    if not match:
        return 0
    amount = int(re.sub(r"\s", "", match.group(1)))
    return amount * 1000 if match.group(2) else amount


def tone(categories: set[str]) -> str:
    """Pick the tone from treatment history only: age and family are not in the data."""
    if "Детская стоматология" in categories:
        return "parent"
    if categories & {"Имплантация", "Ортопедия"}:
        return "reliability"
    return "care"


def service_rules(names: dict[int, str]) -> dict[int, ServiceRule]:
    """Map services to the rule kinds used by get_recommendations."""
    rules = {}
    for service_id, name in names.items():
        lower = name.lower()
        if re.search(IMPLANT, lower):
            rules[service_id] = ServiceRule("implant")
        elif re.search(TEMPORARY, lower):
            rules[service_id] = ServiceRule("stage_open", "restoration")
        elif re.search(FIXATION, lower) or (re.search(PERMANENT, lower) and not re.search(IMPLANT_CROWN, lower)):
            rules[service_id] = ServiceRule("stage_complete", "restoration")
        elif category(name) == "Гигиена":
            rules[service_id] = ServiceRule("hygiene")
    return rules


def load_history(as_of: date, *, session: Session) -> pd.DataFrame:
    """One row per service line (or per visit without services) up to as_of."""
    rows = session.execute(
        select(Visit.patient_id, Visit.id, Visit.visit_date, Visit.comment, Service.name, VisitService.line_amount)
        .outerjoin(VisitService, VisitService.visit_id == Visit.id)
        .outerjoin(Service, Service.id == VisitService.service_id)
        .where(Visit.visit_date <= as_of)
        .order_by(Visit.visit_date, Visit.id)
    ).all()
    history = pd.DataFrame(rows, columns=["patient_id", "visit_id", "visit_date", "comment", "service", "amount"])
    history[["service", "comment"]] = history[["service", "comment"]].fillna("")
    history["category"] = history["service"].map(category)
    return history


def unfinished_signals(history: pd.DataFrame, as_of: date) -> dict[int, tuple[str, str, int]]:
    """Patient -> (kind, reason, expected payment) for treatment that looks unfinished."""
    signals = {}
    lower = history["service"].str.lower()
    crown_price = stage_prices(history)["implant_crown"]

    for patient_id, visits in history.groupby("patient_id", sort=False):
        names = lower.loc[visits.index]
        last_visit = visits[visits["visit_date"] == visits["visit_date"].max()]
        comment = next((text for text in last_visit["comment"] if text), None)

        implants = visits.loc[names.str.contains(IMPLANT), "visit_date"]
        crowns = visits.loc[names.str.contains(IMPLANT_CROWN), "visit_date"]
        ortho = visits.loc[names.str.contains(ORTHO_VISIT), "visit_date"].unique()

        if comment and OPEN_COMMENT.search(comment):
            signals[patient_id] = (
                "Работа ждёт пациента или доплаты",
                f"В последнем визите {last_visit['visit_date'].iloc[0]:%d.%m.%Y} работа ожидает пациента или доплаты.",
                extra_payment(comment),
            )
        elif len(implants) and (crowns.empty or crowns.max() < implants.max()):
            signals[patient_id] = (
                "Нет коронки на импланте",
                f"Имплант установлен {implants.max():%d.%m.%Y}, коронка на имплант в истории не записана.",
                crown_price,
            )
        elif len(ortho) >= 2 and ortho.max() < as_of - timedelta(days=ORTHO_PAUSE_DAYS):
            per_visit = visits.groupby("visit_id")["amount"].sum().median()
            signals[patient_id] = (
                "Пропущена коррекция брекетов",
                f"Ортодонтическое лечение: коррекций {len(ortho)}, последняя {ortho.max():%d.%m.%Y}. "
                f"Плановый интервал около месяца.",
                int(per_visit) if pd.notna(per_visit) else 0,
            )
    return signals


def _median(amounts: pd.Series) -> int:
    value = pd.to_numeric(amounts, errors="coerce").median()
    return int(value) if pd.notna(value) else 0


def stage_prices(history: pd.DataFrame) -> dict[str, int]:
    """Median price of the next stage for each kind of open work, in whole roubles."""
    lower = history["service"].str.lower()
    paid = history["amount"].fillna(0).astype(float) > 0
    temporary = lower.str.contains(TEMPORARY)
    return {
        "implant_crown": _median(history.loc[paid & lower.str.contains(IMPLANT_CROWN) & ~temporary, "amount"]),
        "filling": _median(history.loc[paid & lower.str.contains(PERMANENT_FILLING) & ~temporary, "amount"]),
        "crown": _median(history.loc[paid & lower.str.contains(PERMANENT_CROWN) & ~temporary
                                     & ~lower.str.contains(IMPLANT_CROWN), "amount"]),
    }


def open_stages(history: pd.DataFrame) -> dict[int, str]:
    """Patient -> kind of the latest temporary restoration: filling, crown or implant_crown."""
    lower = history["service"].str.lower()
    temporary = history[lower.str.contains(TEMPORARY)]
    kinds = {}
    for patient_id, name in zip(temporary["patient_id"], temporary["service"].str.lower()):
        # History is ordered by date, so the last temporary line wins.
        if "пломб" in name:
            kinds[patient_id] = "filling"
        elif re.search(IMPLANT_CROWN, name):
            kinds[patient_id] = "implant_crown"
        else:
            kinds[patient_id] = "crown"
    return kinds


STAGE_SIGNALS = {
    "filling": "Временная пломба",
    "crown": "Временная коронка",
    "implant_crown": "Временная коронка на импланте",
}


RULE_LABELS = {
    "stage_review": "Открытый этап лечения",
    "unfinished": "Лечение не завершено",
    "implant_hygiene": "Гигиена после импланта",
    "treatment_control": "Контроль после лечения",
    "kids_checkup": "Детский осмотр раз в полгода",
    "hygiene_only": "Только гигиена",
    "hygiene_recall": "Профгигиена раз в полгода",
    "one_visit": "Пришли один раз",
    "inactive": "Давно не были",
}
ONE_VISIT_DAYS = (60, 365)
KIDS_CHECKUP_DAYS = 150
HYGIENE_RECALL_DAYS = 180
CONTROL_DAYS = (182, 365)
CONTROL_FOLLOW_UP_DAYS = 30  # visits right after the treatment are part of it, not the control


def care_recommendations(history: pd.DataFrame, as_of: date) -> dict[int, _Recommendation]:
    """Patient -> the highest priority periodic care reason: control, kids, hygiene, one visit."""
    lower = history["service"].str.lower()
    controlled = (history["category"] == "Эндодонтия") | (
        lower.str.contains(PERMANENT_CROWN) & ~lower.str.contains(TEMPORARY)) | (
        lower.str.contains(IMPLANT_CROWN) & ~lower.str.contains(TEMPORARY))
    result = {}
    for patient_id, visits in history.groupby("patient_id", sort=False):
        last_visit = visits["visit_date"].max()
        days = (as_of - last_visit).days
        visit_count = visits["visit_id"].nunique()
        treated = visits.loc[controlled.loc[visits.index], "visit_date"]
        hygiene = visits.loc[visits["category"] == "Гигиена", "visit_date"]

        if len(treated):
            treated_on = treated.max()
            since = (as_of - treated_on).days
            if CONTROL_DAYS[0] <= since <= CONTROL_DAYS[1] and (last_visit - treated_on).days <= CONTROL_FOLLOW_UP_DAYS:
                result[patient_id] = _Recommendation(
                    rule="treatment_control",
                    reason=f"Лечение каналов или коронка {treated_on:%d.%m.%Y}, контрольного визита после не было.",
                    offer="Пригласить на контрольный снимок и осмотр",
                    message="Здравствуйте! Прошло около полугода после лечения. Чтобы убедиться, что всё в порядке, "
                            "врач рекомендует контрольный снимок и короткий осмотр. Подобрать удобное время?",
                    priority=70,
                )
                continue
        if (visits["category"] == "Детская стоматология").any() and days >= KIDS_CHECKUP_DAYS:
            result[patient_id] = _Recommendation(
                rule="kids_checkup",
                reason=f"Ребёнок лечился у нас, последний визит {last_visit:%d.%m.%Y}. Детям осмотр нужен раз в полгода.",
                offer="Пригласить ребёнка на плановый осмотр",
                message="Здравствуйте! Пора на плановый детский осмотр: зубы у детей меняются быстро, "
                        "и раз в полгода врач проверяет, всё ли идёт как надо. Подобрать время после школы?",
                priority=65,
            )
        elif visit_count >= 2 and len(hygiene) and (as_of - hygiene.max()).days >= HYGIENE_RECALL_DAYS:
            result[patient_id] = _Recommendation(
                rule="hygiene_recall",
                reason=f"Регулярный пациент, последняя профгигиена {hygiene.max():%d.%m.%Y}. Рекомендуем раз в полгода.",
                offer="Пригласить на профессиональную гигиену",
                message="Здравствуйте! С последней профессиональной гигиены прошло больше полугода. "
                        "Она помогает сохранить здоровье дёсен и результат лечения. Подобрать удобное время?",
                priority=55,
            )
        elif visit_count == 1 and ONE_VISIT_DAYS[0] <= days <= ONE_VISIT_DAYS[1]:
            result[patient_id] = _Recommendation(
                rule="one_visit",
                reason=f"Был один визит {last_visit:%d.%m.%Y}, больше не приходил.",
                offer="Мягко пригласить на осмотр",
                message="Здравствуйте! Вы были у нас недавно, и нам важно, как вы себя чувствуете. "
                        "Если захотите провести осмотр или задать вопрос врачу, поможем подобрать время.",
                priority=50,
            )
    return result


def get_offers(as_of: date, *, session: Session) -> pd.DataFrame:
    """Recommendations with tone, ready message and expected payment per patient."""
    history = load_history(as_of, session=session)
    names = dict(session.execute(select(Service.id, Service.name)).all())
    signals = unfinished_signals(history, as_of)
    offers = get_recommendations(
        as_of,
        session=session,
        service_rules=service_rules(names),
        signals={patient_id: reason for patient_id, (_, reason, _) in signals.items()},
        care=care_recommendations(history[history["patient_id"].notna()], as_of),
    )
    categories = history.groupby("patient_id")["category"].agg(set)
    offers["tone"] = offers["patient_id"].map(lambda pid: tone(categories.get(pid, set())))
    offers["message"] = [
        " ".join(filter(None, [message or MESSAGES.get(rule, ""), TONE_LINES[patient_tone]]))
        for message, rule, patient_tone in zip(offers["message"], offers["rule"], offers["tone"])
    ]
    # Expected payment by signal: a temporary restoration expects the permanent one, an implant
    # expects its crown, braces expect the patient's usual visit, a comment names the extra payment.
    prices = stage_prices(history)
    stages = open_stages(history)
    payments, labels = [], []
    for pid, rule in zip(offers["patient_id"], offers["rule"]):
        if rule == "stage_review":
            stage = stages.get(pid, "crown")
            payments.append(prices[stage])
            labels.append(STAGE_SIGNALS[stage])
        elif rule == "unfinished":
            kind, _, amount = signals.get(pid, ("", "", 0))
            payments.append(amount)
            labels.append(kind)
        else:
            payments.append(0)
            labels.append("")
    offers["expected_payment"] = pd.Series(payments, index=offers.index, dtype="int64")
    offers["signal"] = labels
    sexes = dict(session.execute(select(Patient.id, Patient.sex)).all())
    offers.insert(1, "full_name", [display_name(pid, sexes.get(pid)) for pid in offers["patient_id"]])
    return offers
