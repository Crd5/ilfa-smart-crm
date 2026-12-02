import streamlit as st

from src import ui

day = ui.as_of()
ui.header("Сегодня", "Сколько денег ждут и кому звонить первым.")

ui.anchor("top")
offers = ui.offers(day)
open_work = offers[offers["rule"].isin(["unfinished", "stage_review"])]

total, count = open_work["expected_payment"].sum(), len(open_work)
by_kind = (open_work.groupby("signal").agg(n=("patient_id", "size"), total=("expected_payment", "sum"))
           .sort_values("total", ascending=False))
ui.hero(
    total=float(total) / 1_000_000, decimals=1, unit="млн ₽",
    caption=f"ждут {count} {ui.plural(count, 'пациента', 'пациентов', 'пациентов')} с незавершённым лечением",
    rows=[[kind, int(n), ui.money(amount, short=True)] for kind, (n, amount) in by_kind.iterrows()],
    image="mascot-hero.png",
)

first, last = ui.archive_range() or (day, day)
end = max(first, min(day, last))  # every number on the screen uses the same analysis date
kpis = ui.dashboard(first, end)["kpis"]
inactive = int(ui.segments(day)["is_inactive"].sum())
ui.facts([
    (ui.money(kpis["revenue"], short=True), "выручка за год" if end == last else f"выручка по {end:%d.%m.%Y}", "coins",
     "Сумма всех визитов в архиве до даты анализа. Меняется вместе с датой."),
    (ui.number(kpis["patient_count"]), "пациентов", "people", "Уникальные пары «фамилия + имя» с хотя бы одним визитом."),
    (ui.money(kpis["average_check"]), "средний чек", "receipt", "Выручка, делённая на число визитов с услугами."),
    (ui.number(inactive), "не были полгода", "moon", "Последний визит 180 дней назад и раньше. Им предлагаем вернуться."),
])

ui.anchor("calls")
# Open treatment first (both rules), then the largest expected payment, then everyone else by priority.
calls = (offers.assign(open_work=offers["priority"] >= 90)
         .sort_values(["open_work", "expected_payment", "priority"], ascending=False).head(20))
ui.companion([
    {"anchor": "top", "pose": "wave", "text": "Здесь оценка суммы за этапы лечения, которые ещё предстоит завершить."},
    {"anchor": "calls", "pose": "phone", "text": "Звоните сверху вниз. Я ничего не отправляю сам, а результат звонка отметьте справа."},
    {"anchor": "export", "pose": "clipboard", "text": "Список можно скачать: в файле нет ФИО, только номер пациента и текст."},
], faq=[
    ("Откуда эта сумма?", "Сложил доплаты из комментариев врачей. Где суммы нет, взял медианную цену следующего этапа."),
    ("Где больше всего денег?", f"{by_kind.index[0]}: {int(by_kind.iloc[0]['n'])} пациентов, {ui.money(by_kind.iloc[0]['total'], short=True)}."
     if len(by_kind) else "На эту дату незавершённого лечения нет."),
    ("Что значит тон?", "Тон подбираю по истории: «родителю», если лечили ребёнка, «надёжность» после имплантов и коронок, иначе «забота»."),
    ("Я отправлю сообщения сам?", "Нет. Я только готовлю список и текст, звонит и пишет администратор."),
])
card = st.container(key="card_calls")
with card:
    st.subheader("Кому позвонить сегодня")
    head, outcome_head, _ = st.columns([5.6, 2.3, 1.6], vertical_alignment="bottom")
    head.html('<div class="call head"><div></div><div>Пациент</div><div>Повод</div><div class="sum">Ожидаемая сумма</div></div>')
    outcome_head.html('<div class="call head" style="display:block">Результат звонка</div>')

    results = st.session_state.setdefault("call_results", {})
    OUTCOMES = ["Не звонили", "Записался", "Перезвонить", "Отказ"]

    if calls.empty:
        ui.mascot_status("wave", "Звонков на эту дату нет.", "Проверьте дату анализа.")

    for rank, row in enumerate(calls.itertuples(index=False), start=1):
        text, outcome, action = st.columns([5.6, 2.3, 1.6], vertical_alignment="center")
        expected = ui.money(row.expected_payment) if row.expected_payment else "—"
        text.html(f"""<div class="call">
            <div class="n">{rank}</div>
            <div class="who"><b>{row.full_name}</b><span>{ui.SEGMENTS.get(row.segment, "")} · тон: {ui.TONE_LABELS[row.tone].lower()}</span></div>
            <div class="why">{ui.RULES.get(row.rule, row.rule)}<span>{row.reason}</span></div>
            <div class="sum">{expected}</div></div>""")
        results[row.patient_id] = outcome.selectbox(
            "Результат", OUTCOMES, index=OUTCOMES.index(results.get(row.patient_id, OUTCOMES[0])),
            key=f"call_{row.patient_id}", label_visibility="collapsed",
        )
        if action.button("Карточка", key=f"open_{row.patient_id}", width="stretch"):
            ui.open_patient(row.patient_id)

export = calls[["patient_id", "rule", "reason", "message"]].assign(
    result=[results.get(pid, OUTCOMES[0]) for pid in calls["patient_id"]],
    rule=lambda frame: frame["rule"].map(ui.RULES),
)
done = sum(value != OUTCOMES[0] for value in export["result"])
st.caption(f"Отмечено результатов: {done} из {len(export)}.")
ui.anchor("export")
st.download_button("Скачать список звонков (CSV, без ФИО)", export.to_csv(index=False).encode("utf-8-sig"),
                   file_name=f"calls_{day:%Y%m%d}.csv", mime="text/csv")
