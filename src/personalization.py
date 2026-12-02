"""Service categories, signals of unfinished treatment and message tone.

Everything here is a plain keyword rule, so a clinic employee can read and
change it. Rules were checked on the archive: "Прочее" is 0.6% of revenue.
"""

import re
from datetime import date, timedelta

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.db.models import Service, Visit, VisitService
from src.recommendations import ServiceRule, get_recommendations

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
    """Map services to the rule kinds used by src.recommendations."""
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
    crown_price = history.loc[lower.str.contains(IMPLANT_CROWN), "amount"].median()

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
                int(crown_price) if pd.notna(crown_price) else 0,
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
    )
    categories = history.groupby("patient_id")["category"].agg(set)
    offers["tone"] = offers["patient_id"].map(lambda pid: tone(categories.get(pid, set())))
    offers["message"] = [
        " ".join(filter(None, [message or MESSAGES.get(rule, ""), TONE_LINES[patient_tone]]))
        for message, rule, patient_tone in zip(offers["message"], offers["rule"], offers["tone"])
    ]
    # Expected payment: the sum named in a comment, otherwise the median price of the next stage.
    lower = history["service"].str.lower()
    permanent_price = history.loc[lower.str.contains(PERMANENT) & ~lower.str.contains(TEMPORARY), "amount"].median()
    offers["expected_payment"] = [
        signals.get(pid, ("", "", 0))[2] or (int(permanent_price) if rule == "stage_review" and pd.notna(permanent_price) else 0)
        for pid, rule in zip(offers["patient_id"], offers["rule"])
    ]
    offers["signal"] = [
        "Временная пломба или коронка" if rule == "stage_review" else signals.get(pid, ("",))[0] if rule == "unfinished" else ""
        for pid, rule in zip(offers["patient_id"], offers["rule"])
    ]
    return offers
