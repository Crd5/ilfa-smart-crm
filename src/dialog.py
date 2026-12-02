"""Continue the conversation after the first message: rule-based administrator replies.

No language model: the reply is assembled from the offer's reason (rule), tone and
expected payment, so every sentence can be read and changed by the clinic.
"""

from collections.abc import Mapping

PATIENT_ANSWERS = ["Да, запишите", "Сколько стоит?", "Позже", "Не интересно"]

# What the visit is about, used inside sentences.
VISIT_TOPICS = {
    "stage_review": "завершение лечения",
    "unfinished": "завершение лечения",
    "implant_hygiene": "профессиональную гигиену",
    "treatment_control": "контрольный снимок и осмотр",
    "kids_checkup": "плановый детский осмотр",
    "hygiene_only": "профилактический осмотр",
    "hygiene_recall": "профессиональную гигиену",
    "one_visit": "осмотр",
    "inactive": "осмотр",
}
# What to say when the patient wants to postpone.
LATER_NOTES = {
    "stage_review": "Временная пломба или коронка рассчитана на ограниченный срок, поэтому лучше не откладывать надолго.",
    "unfinished": "Работа уже начата, и завершить её лучше без долгой паузы.",
    "treatment_control": "Контроль удобнее провести в ближайшие месяцы, пока врач видит динамику после лечения.",
    "kids_checkup": "У детей зубы меняются быстро, поэтому осмотр раз в полгода особенно полезен.",
}
PREPARATION = {
    "treatment_control": "Снимок сделаем прямо в клинике, визит займёт около 30 минут.",
    "kids_checkup": "Осмотр займёт около 30 минут, врач всё объяснит ребёнку спокойно и без спешки.",
    "implant_hygiene": "Гигиена займёт около часа, гигиенист бережно почистит зону импланта.",
    "hygiene_recall": "Гигиена займёт около часа.",
}
CONSULTATION = "Можем записать на консультацию: врач посмотрит и назовёт точную стоимость до начала лечения."


def _money(amount: int) -> str:
    rounded = int(round(amount, -3)) if amount >= 5000 else int(amount)
    return f"{rounded:,}".replace(",", " ") + " ₽"


def _subject(tone: str) -> str:
    return "ребёнка" if tone == "parent" else "вас"


def next_reply(offer: Mapping, answer: str) -> str:
    """Administrator's next message after the patient's answer from PATIENT_ANSWERS."""
    if answer not in PATIENT_ANSWERS:
        raise ValueError(f"Неизвестный ответ пациента: {answer!r}.")
    rule = str(offer.get("rule") or "inactive")
    tone = str(offer.get("tone") or "care")
    amount = offer.get("expected_payment") or 0
    try:
        amount = int(amount)
    except (TypeError, ValueError):
        amount = 0
    topic = VISIT_TOPICS.get(rule, "осмотр")

    if answer == "Да, запишите":
        parts = [f"Отлично, записываю {_subject(tone)} на {topic}.",
                 "Есть время завтра в первой половине дня или в четверг вечером. Как вам удобнее?",
                 PREPARATION.get(rule, "")]
        if tone == "reliability":
            parts.append("Визит также помогает сохранить гарантию на выполненные работы.")
        return " ".join(filter(None, parts))

    if answer == "Сколько стоит?":
        if amount > 0:
            return " ".join([
                f"По похожим случаям в клинике ориентир около {_money(amount)}.",
                "Точная сумма зависит от того, что врач увидит на приёме.",
                CONSULTATION,
            ])
        if rule in ("treatment_control", "kids_checkup", "hygiene_only", "one_visit", "inactive"):
            return " ".join([
                "Стоимость зависит от того, что потребуется на приёме, сам осмотр стоит недорого.",
                "Если врач предложит лечение, сначала обсудит план и цену, ничего не делаем без вашего согласия.",
            ])
        return f"Стоимость зависит от объёма работы. {CONSULTATION}"

    if answer == "Позже":
        return " ".join(filter(None, [
            "Конечно, без проблем.",
            LATER_NOTES.get(rule, ""),
            "Когда вам удобно, чтобы мы напомнили: через неделю или через месяц?",
        ]))

    # "Не интересно": respect the answer and stop.
    return ("Поняла вас, спасибо, что ответили. Больше не будем беспокоить по этому поводу. "
            "Если появятся вопросы, просто напишите нам, будем рады помочь.")
