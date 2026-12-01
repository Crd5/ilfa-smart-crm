import pandas as pd
import streamlit as st

from src import ui

day = ui.as_of()
ui.header("Сегодня", "Сколько денег ждут завершения лечения и кому позвонить в первую очередь.")

offers = ui.offers(day)
open_work = offers[offers["rule"].isin(["unfinished", "stage_review"])]

hero = st.container(key="hero")
left, right = hero.columns([1.2, 1], gap="large", vertical_alignment="center")
with left:
    total = open_work["expected_payment"].sum()
    count = len(open_work)
    by_kind = open_work.groupby("signal").agg(n=("patient_id", "size"), total=("expected_payment", "sum"))
    rows = "".join(
        f"<tr><td>{kind}</td><td>{n}</td><td>{ui.money(amount, short=True)}</td></tr>"
        for kind, (n, amount) in by_kind.sort_values("total", ascending=False).iterrows()
    )
    st.html(f"""
        <div class="lead-number">{ui.money(total, short=True).replace(" млн ₽", "")}<small> млн ₽</small></div>
        <p class="lead-text">ждут <b>{count} {ui.plural(count, "пациент", "пациента", "пациентов")}</b>,
        которые начали лечение и не закончили. Это оценка по их же истории: сумма доплаты из комментария
        или обычная цена следующего этапа.</p>
        <table class="kinds">{rows}</table>
        <style>
          .kinds {{ border-collapse: collapse; margin-top: 1.1rem; width: 100%; max-width: 34rem; font-size: .95rem; }}
          .kinds td {{ padding: .45rem 0; border-top: 1px solid #E6DFD3; }}
          .kinds td:nth-child(2), .kinds td:nth-child(3) {{ text-align: right; width: 6.5rem; }}
          .kinds td:nth-child(2) {{ color: #5D6168; }}
        </style>""")
with right:
    ui.scene("ilfa_tooth", "hero.js", {}, key="tooth", height=400)

kpis = ui.dashboard(*(ui.archive_range() or (day, day)))["kpis"]
segments = ui.segments(day)
inactive = int(segments["is_inactive"].sum())
st.html(f"""<div class="facts">
    <div><b>{ui.money(kpis["revenue"], short=True)}</b><span>выручка за весь архив</span></div>
    <div><b>{ui.number(kpis["patient_count"])}</b><span>пациентов в базе</span></div>
    <div><b>{ui.money(kpis["average_check"])}</b><span>средний чек визита</span></div>
    <div><b>{ui.number(inactive)}</b><span>не были полгода и дольше</span></div>
</div>""")

st.subheader("Кому позвонить сегодня")
# Open treatment first (both rules), then the largest expected payment, then everyone else by priority.
calls = (offers.assign(open_work=offers["priority"] >= 90)
         .sort_values(["open_work", "expected_payment", "priority"], ascending=False).head(20))
first_call = calls.iloc[0] if len(calls) else None
if first_call is not None:
    ui.mascot("phone", f"Начните с первой строки: {first_call['reason'][:1].lower()}{first_call['reason'][1:]} "
                       "Я ничего не отправляю сам: звоните, а результат отмечайте здесь.")
head, outcome_head, _ = st.columns([7, 1.7, 1.1], vertical_alignment="bottom")
head.html('<div class="call head"><div></div><div>Пациент</div><div>Повод</div><div class="sum">Ожидаемая сумма</div></div>')
outcome_head.html('<div class="call head" style="display:block">Результат звонка</div>')

results = st.session_state.setdefault("call_results", {})
OUTCOMES = ["Не звонили", "Записался", "Перезвонить", "Отказ"]

for rank, row in enumerate(calls.itertuples(index=False), start=1):
    text, outcome, action = st.columns([7, 1.7, 1.1], vertical_alignment="center")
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
st.download_button("Скачать список звонков (CSV, без ФИО)", export.to_csv(index=False).encode("utf-8-sig"),
                   file_name=f"calls_{day:%Y%m%d}.csv", mime="text/csv")
