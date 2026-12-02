from datetime import datetime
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
dash = ui.dashboard(first, end)
kpis, monthly = dash["kpis"], dash["monthly"]
inactive = int(ui.segments(day)["is_inactive"].sum())
ui.kpis([
    {"value": ui.money(kpis["revenue"], short=True), "label": "выручка за год" if end == last else f"выручка по {end:%d.%m.%Y}",
     "hint": "Сумма всех визитов в архиве до даты анализа. Линия: выручка по месяцам, процент: последний месяц к предыдущему.",
     **ui.trend(monthly, "revenue")},
    {"value": ui.number(kpis["patient_count"]), "label": "пациентов",
     "hint": "Уникальные пары «фамилия + имя» с хотя бы одним визитом. Линия: пациенты с визитом в каждом месяце.",
     **ui.trend(monthly, "patient_count")},
    {"value": ui.money(kpis["average_check"]), "label": "средний чек",
     "hint": "Выручка, делённая на число визитов с услугами. Линия: средний чек по месяцам.",
     **ui.trend(monthly, "average_check")},
    {"value": ui.number(inactive), "label": "не были полгода",
     "hint": "Последний визит 180 дней назад и раньше. Им предлагаем вернуться."},
])

ui.anchor("calls")
# Open treatment first (both rules), then the largest expected payment, then everyone else by priority.
calls = (offers.assign(open_work=offers["priority"] >= 90)
         .sort_values(["open_work", "expected_payment", "priority"], ascending=False).head(20))
ui.companion([
    {"anchor": "top", "pose": "wave", "text": "Здесь оценка суммы за этапы лечения, которые ещё предстоит завершить."},
    {"anchor": "calls", "pose": "phone", "text": "Звоните сверху вниз. Я ничего не отправляю сам, а результат отметьте справа: он сразу сохраняется в базе."},
    {"anchor": "export", "pose": "clipboard", "text": "Список можно скачать: в файле нет ФИО, только номер пациента и текст."},
], faq=[
    ("Откуда эта сумма?", "Сложил доплаты из комментариев врачей. Где суммы нет, взял медианную цену следующего этапа."),
    ("Где больше всего денег?", f"{by_kind.index[0]}: {int(by_kind.iloc[0]['n'])} пациентов, {ui.money(by_kind.iloc[0]['total'], short=True)}."
     if len(by_kind) else "На эту дату незавершённого лечения нет."),
    ("Что значит тон?", "Тон подбираю по истории: «родителю», если лечили ребёнка, «надёжность» после имплантов и коронок, иначе «забота»."),
    ("Я отправлю сообщения сам?", "Нет. Я только готовлю список и текст, звонит и пишет администратор."),
])

OUTCOMES = ["Записался", "Перезвонить", "Не дозвонились", "Отказ"]
COLUMNS = [6.6, 1.8, 1.05]


def save(patient_id: int) -> None:
    outcome = st.session_state.get(f"call_{patient_id}")
    if outcome:
        saved = ui.store_call(patient_id, outcome)
        st.session_state.setdefault("saved_at", {})[patient_id] = saved


@st.fragment
def call_list() -> None:
    """A call result reruns only this card: the hero, KPIs and the companion above stay as they are."""
    latest = ui.calls_state().set_index("patient_id")
    saved_at = st.session_state.setdefault("saved_at", {})
    now = datetime.now().astimezone()
    today_calls = latest[[ui.local_time(called).date() == now.date() for called in latest["called_at"]]] if len(latest) else latest
    mine = today_calls[today_calls["role"] == ui.ROLES[ui.role()][0]] if len(today_calls) else today_calls
    done = int(calls["patient_id"].isin(latest.index).sum())
    booked = int((mine["outcome"] == "Записался").sum()) if len(mine) else 0

    with st.container(key="card_calls"):
        ui.panel_head("Кому позвонить сегодня", f"{len(calls)} пациентов, сверху самые крупные суммы")
        if len(calls):
            st.html(f'<div class="calls-foot"><span>Отмечено <b>{done}</b> из {len(calls)}</span>'
                    f'<div class="progress"><i style="--w:{done / len(calls):.0%}"></i></div>'
                    f'<span>Мои звонки за сегодня: <b>{len(mine)}</b>, записались <b>{booked}</b></span></div>')
        if calls.empty:
            ui.mascot_status("wave", "Звонков на эту дату нет.", "Проверьте дату анализа в шапке справа.")
        else:
            head, outcome_head, _ = st.container(key="calls_header").columns(COLUMNS, vertical_alignment="bottom")
            head.html('<div class="calls-head"><div></div><div>Пациент</div><div class="why">Повод</div><div class="sum">Сумма</div></div>')
            outcome_head.html('<div class="calls-head solo">Результат звонка</div>')
        with st.container(key="calls_list"):
            for rank, row in enumerate(calls.itertuples(index=False), start=1):
                last = latest.loc[row.patient_id] if row.patient_id in latest.index else None
                with st.container(key=f"callrow_{row.patient_id}"):
                    text, outcome, action = st.columns(COLUMNS, vertical_alignment="center")
                    expected = ui.money(row.expected_payment) if row.expected_payment else "нет суммы"
                    status = ""
                    if last is not None:
                        stamp = ui.local_time(saved_at.get(row.patient_id, last["called_at"]))
                        status = f'<em class="saved-at" title="Сохранено в базе">Сохранено ✓ {stamp:%H:%M}</em>'
                    rule = ui.RULES.get(row.rule, row.rule)
                    tone = ui.TONE_LABELS[row.tone].lower()
                    text.html(f"""<div class="call">
                        <div class="n">{rank}</div>
                        <div class="name"><b title="{escape(row.full_name)}">{escape(row.full_name)}</b>
                          <span>{ui.SEGMENTS.get(row.segment, "")} · тон: {tone}</span></div>
                        <div class="why">{ui.chip(rule, ui.RULE_COLORS.get(row.rule, "#69728C"))}
                          <p title="{escape(row.reason)}">{escape(row.reason)}</p></div>
                        <div class="sum{"" if row.expected_payment else " none"}">{expected}{status}</div></div>""")
                    current = last["outcome"] if last is not None and last["outcome"] in OUTCOMES else None
                    outcome.selectbox(
                        "Результат звонка", OUTCOMES, index=OUTCOMES.index(current) if current else None,
                        placeholder="Отметить…", key=f"call_{row.patient_id}", label_visibility="collapsed",
                        on_change=save, args=(int(row.patient_id),),
                    )
                    if action.button("Карточка", key=f"open_{row.patient_id}", width="stretch"):
                        ui.open_patient(row.patient_id, f"№{rank} в списке звонков на сегодня")

    export = calls[["patient_id", "rule", "reason", "message"]].assign(
        result=[latest.loc[pid, "outcome"] if pid in latest.index else "" for pid in calls["patient_id"]],
        rule=lambda frame: frame["rule"].map(ui.RULES),
    )
    ui.anchor("export")
    st.download_button("Скачать список звонков (CSV, без ФИО)", export.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"calls_{day:%Y%m%d}.csv", mime="text/csv", icon=":material/download:")


call_list()
