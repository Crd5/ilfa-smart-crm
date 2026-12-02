from html import escape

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
    total=float(total) / 1_000_000, decimals=1, unit="млн ₽", label="Ждут оплаты за начатое лечение",
    caption=f"{count} {ui.plural(count, 'пациент', 'пациента', 'пациентов')} с незавершённым лечением. "
            "Список звонков ниже отсортирован по сумме.",
    rows=[[kind, int(n), ui.money(amount, short=True), float(amount), ui.SERIES_GLOW[i % len(ui.SERIES_GLOW)]]
          for i, (kind, (n, amount)) in enumerate(by_kind.iterrows())],
    image="mascot-hero.png",
)

first, last = ui.archive_range() or (day, day)
end = max(first, min(day, last))  # every number on the screen uses the same analysis date
kpis = ui.dashboard(first, end)["kpis"]
inactive = int(ui.segments(day)["is_inactive"].sum())
ui.kpis([
    {"value": ui.money(kpis["revenue"], short=True), "label": "выручка за год" if end == last else f"выручка по {end:%d.%m.%Y}",
     "hint": "Сумма всех визитов в архиве до даты анализа. Меняется вместе с датой."},
    {"value": ui.number(kpis["patient_count"]), "label": "пациентов",
     "hint": "Уникальные пары «фамилия + имя» с хотя бы одним визитом."},
    {"value": ui.money(kpis["average_check"]), "label": "средний чек",
     "hint": "Выручка, делённая на число визитов с услугами."},
    {"value": ui.number(inactive), "label": "не были полгода",
     "hint": "Последний визит 180 дней назад и раньше. Им предлагаем вернуться."},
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

OUTCOMES = ["Не звонили", "Записался", "Перезвонить", "Отказ"]
results = st.session_state.setdefault("call_results", {})
# Widget state already holds the value picked in this rerun, the results dict catches up inside the loop.
done = sum(st.session_state.get(f"call_{pid}", results.get(pid, OUTCOMES[0])) != OUTCOMES[0] for pid in calls["patient_id"])
COLUMNS = [6.4, 1.9, 1.1]

with st.container(key="card_calls"):
    ui.panel_head("Кому позвонить сегодня", f"{len(calls)} пациентов · отмечено {done}")
    if calls.empty:
        ui.mascot_status("wave", "Звонков на эту дату нет.", "Проверьте дату анализа в меню слева.")
    else:
        head, outcome_head, _ = st.columns(COLUMNS, vertical_alignment="bottom")
        head.html('<div class="calls-head"><div></div><div>Пациент</div><div class="why">Повод</div><div class="sum">Ожидаемая сумма</div></div>')
        outcome_head.html('<div class="calls-head" style="display:block">Результат звонка</div>')
    with st.container(key="calls_list"):
        for rank, row in enumerate(calls.itertuples(index=False), start=1):
            with st.container(key=f"callrow_{row.patient_id}"):
                text, outcome, action = st.columns(COLUMNS, vertical_alignment="center")
                expected = (f'<div class="sum">{ui.money(row.expected_payment)}</div>' if row.expected_payment
                            else '<div class="sum none">нет суммы</div>')
                rule = ui.RULES.get(row.rule, row.rule)
                tone = ui.TONE_LABELS[row.tone].lower()
                text.html(f"""<div class="call">
                    <div class="n">{rank}</div>
                    <div class="name"><b title="{escape(row.full_name)}">{escape(row.full_name)}</b>
                      <span>{ui.SEGMENTS.get(row.segment, "")} · тон: {tone}</span></div>
                    <div class="why">{ui.chip(rule, ui.RULE_COLORS.get(row.rule, "#69728C"))}
                      <p title="{escape(row.reason)}">{escape(row.reason)}</p></div>
                    {expected}</div>""")
                results[row.patient_id] = outcome.selectbox(
                    "Результат звонка", OUTCOMES, index=OUTCOMES.index(results.get(row.patient_id, OUTCOMES[0])),
                    key=f"call_{row.patient_id}", label_visibility="collapsed",
                )
                if action.button("Карточка", key=f"open_{row.patient_id}", width="stretch"):
                    ui.open_patient(row.patient_id)
    if len(calls):
        st.html(f'<div class="calls-foot"><span>Отмечено {done} из {len(calls)}</span>'
                f'<div class="progress"><i style="--w:{done / len(calls):.0%}"></i></div></div>')

export = calls[["patient_id", "rule", "reason", "message"]].assign(
    result=[results.get(pid, OUTCOMES[0]) for pid in calls["patient_id"]],
    rule=lambda frame: frame["rule"].map(ui.RULES),
)
ui.anchor("export")
st.download_button("Скачать список звонков (CSV, без ФИО)", export.to_csv(index=False).encode("utf-8-sig"),
                   file_name=f"calls_{day:%Y%m%d}.csv", mime="text/csv", icon=":material/download:")
