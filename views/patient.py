from datetime import timedelta
from html import escape

import altair as alt
import pandas as pd
import streamlit as st

from src import ui
from src.dialog import PATIENT_ANSWERS, next_reply

OUTCOMES = ["Записался", "Перезвонить", "Не дозвонились", "Отказ"]
def text(value) -> str:
    """Empty database values arrive as None or NaN."""
    return value if isinstance(value, str) else ""


def _round_sum(value: float) -> int:
    """185 651 -> 180 000, 27 848 -> 27 000: two significant digits, rounded down so no sample outgrows the data."""
    if value < 1:
        return 0
    magnitude = 10 ** max(len(str(int(value))) - 2, 0)
    return int(value // magnitude * magnitude)


OUTCOME_COLORS = {"Записался": "#138A6E", "Перезвонить": "#B76E00", "Не дозвонились": "#69728C", "Отказ": "#C8403D"}

day = ui.as_of()
ui.header("Пациент", "История лечения и повод для контакта.")
ui.anchor("patient-search")
ui.companion([
    {"anchor": "patient-search", "pose": "wave", "text": "Введите часть фамилии или имени и выберите пациента в таблице."},
    {"anchor": "patient-offer", "pose": "phone", "text": "Перед звонком прочитайте повод и проверьте его по карте пациента."},
    {"anchor": "patient-visits", "pose": "clipboard", "text": "Сверьте дату, услуги и сумму в списке визитов."},
], faq=[
    ("Почему врач без имени?", "Имена врачей скрыты: в интерфейсе только «Врач 01», «Врач 02» и так далее."),
    ("Откуда повод?", "Из истории визитов и сигналов в комментариях: временная пломба, открытый этап, доплата."),
    ("Что такое сегмент?", "Группа по давности, частоте и сумме визитов (RFM). От неё зависит повод и тон."),
])

query = st.text_input("Найти пациента", placeholder="Фамилия или имя", label_visibility="collapsed",
                      icon=":material/search:")
if "patient_id" not in st.session_state:
    # Opened from the menu: show the first patient of today's call list right away.
    card_slot = ui.skeleton(360)
    calls = ui.offers(day)
    card_slot.empty()
    calls = calls.assign(open_work=calls["priority"] >= 90).sort_values(
        ["open_work", "expected_payment", "priority"], ascending=False)
    if len(calls):
        st.session_state["patient_id"] = int(calls.iloc[0]["patient_id"])
        st.session_state["patient_source"] = "Первый в списке звонков на сегодня"
if query:
    found = ui.find_patients(query)
    if found.empty:
        ui.mascot_status("think", "Пациенты не найдены.", "Проверьте написание или введите часть имени.")
        st.stop()
    found = found.assign(total=found["total"].map(ui.money))
    with st.container(key="card_patient_search"):
        ui.panel_head("Найдено", f"{len(found)} · выберите строку")
        event = st.dataframe(
            found, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
            column_order=["full_name", "visits", "last_visit", "total"], height=min(36 * len(found) + 40, 300),
            column_config={
                "full_name": "Пациент", "visits": st.column_config.NumberColumn("Визитов", width="small"),
                "last_visit": st.column_config.DateColumn("Последний визит", format="DD.MM.YYYY"),
                "total": "Потратил",
            },
        )
    if event.selection.rows:
        st.session_state["patient_id"] = int(found.iloc[event.selection.rows[0]]["patient_id"])
        st.session_state["patient_source"] = None
if "patient_id" not in st.session_state:
    ui.mascot_status("wave", "Найдите пациента по фамилии или имени.", "Откроется история лечения и готовый повод для звонка.")
    st.stop()

card = ui.patient_card(st.session_state["patient_id"])
if card is None:
    st.warning("Пациент не найден. Возможно, база была загружена заново.")
    st.session_state.pop("patient_id")
    st.stop()

lines = card["lines"]
lines = lines[lines["visit_date"] <= day]
visits = lines.drop_duplicates("visit_id")
segment = ui.segments(day).set_index("patient_id").reindex([card["patient_id"]]).iloc[0]
offer = ui.offers(day).set_index("patient_id").reindex([card["patient_id"]]).iloc[0]

chips = []
if pd.notna(segment["segment"]):
    chips.append(ui.chip(ui.SEGMENTS[segment["segment"]], ui.SEGMENT_COLORS[segment["segment"]], solid=True))
if card["sex"]:
    chips.append(ui.chip({"Жен": "женщина", "Муж": "мужчина"}.get(card["sex"], card["sex"]), "#5B6478"))
if isinstance(offer["signal"], str) and offer["signal"]:
    chips.append(ui.chip(offer["signal"], "#EF6461", solid=True))
if source := st.session_state.get("patient_source"):
    # Say why this card is open, so a random-looking name does not confuse.
    st.html(f'<p class="patient-from"><b>{escape(source)}</b>. Другого пациента найдите через поиск выше.</p>')
st.html(f'<div class="patient-head"><h2>{escape(card["full_name"])}</h2><div class="chips">{"".join(chips)}</div></div>')

if visits.empty:
    ui.mascot_status("think", "До выбранной даты визитов не было.")
    st.stop()
recency = (day - visits["visit_date"].max()).days
ui.kpis([
    {"value": ui.money(visits["visit_total"].sum()), "label": "потратил за всё время"},
    {"value": ui.number(len(visits)), "label": ui.plural(len(visits), "визит", "визита", "визитов")},
    {"value": f"{visits['visit_date'].min():%d.%m.%Y}", "label": "первый визит в архиве"},
    {"value": f"{visits['visit_date'].max():%d.%m.%Y}", "label": f"последний визит, {recency} дн. назад"},
])

ui.anchor("patient-offer")
pid = card["patient_id"]
has_offer = not pd.isna(offer["rule"])
offer_col, dialog_col = st.columns([1, 1.25], gap="medium")
with offer_col, st.container(key="card_patient_offer"):
    ui.panel_head("Что предложить", "повод и ожидаемая сумма")
    if not has_offer:
        st.html('<p class="note">Повода для контакта пока нет.</p>')
    else:
        review = ('<p class="note"><b>Перед звонком:</b> подтвердите незавершённый этап по карте.</p>') if offer["requires_review"] else ""
        expected = (f'<div><b>{ui.money(offer["expected_payment"])}</b><span>ожидаемая сумма</span></div>'
                    if offer["expected_payment"] else "")
        expected = f'<div class="pairs">{expected}<div><b>{ui.TONE_LABELS[offer["tone"]]}</b><span>тон сообщения</span></div></div>'
        st.html(f"""<p class="offer-title">{escape(offer["offer"])}</p>
            <p class="note" style="margin:0"><b>Почему:</b> {escape(offer["reason"])}</p>{expected}{review}""")

ui.anchor("patient-calls")
@st.fragment
def call_dialog(pid: int, offer: pd.Series, has_offer: bool) -> None:
    """The patient's answer and the call result rerun only this card, not the charts and the visit table."""
    with st.container(key="card_patient_dialog"):
        ui.panel_head("Диалог", "ответы по правилам, без нейросети")
        if has_offer:
            st.html(f'<div class="dialog"><p class="who-said">Администратор</p><div class="message">{escape(offer["message"])}</div></div>')
            # Rule-based continuation: pick what the patient said, get the administrator's next line.
            answer = st.pills("Что ответил пациент", PATIENT_ANSWERS, key=f"answer_{pid}")
            if answer:
                st.html(f'<div class="dialog"><p class="said">{escape(answer)}</p><p class="who-said">Администратор</p>'
                        f'<div class="message">{escape(next_reply(offer.to_dict(), answer))}</div></div>')
        outcome_box, save_box = st.columns([1.6, 1], vertical_alignment="bottom")
        outcome = outcome_box.selectbox("Результат звонка", OUTCOMES, index=None, placeholder="Отметить результат…",
                                        key=f"outcome_{pid}")
        if save_box.button("Сохранить звонок", type="primary", width="stretch", disabled=outcome is None, key=f"save_{pid}"):
            answer = st.session_state.get(f"answer_{pid}")
            saved = ui.store_call(pid, outcome, message=f"Пациент: {answer}" if answer else None)
            st.toast(f"Сохранено ✓ {ui.local_time(saved):%H:%M}", icon=":material/check:")
        log = ui.calls_of(pid)
        if log.empty:
            st.html('<p class="note">Звонков этому пациенту ещё не было. Сохранённый результат появится здесь до конца сессии.</p>')
        else:
            last_saved = ui.local_time(log.iloc[0]["called_at"])
            st.html(f'<p class="side-label">История звонков · <span class="saved-at" style="display:inline">Сохранено ✓ {last_saved:%H:%M}</span></p>'
                    '<div class="history-list">' + "".join(
                        f'<div><span class="num">{ui.local_time(row.called_at):%d.%m %H:%M}</span>'
                        f'{ui.chip(row.outcome, OUTCOME_COLORS.get(row.outcome, "#69728C"))}<span>{escape(text(row.role))}</span>'
                        f'<span>{escape(text(row.message))}</span></div>'
                        for row in log.head(6).itertuples()) + "</div>")


with dialog_col:
    call_dialog(pid, offer, has_offer)

with st.container(key="card_patient_timeline"):
    ui.panel_head("История лечения", "размер круга: сумма визита")
    timeline = lines.groupby(["visit_id", "visit_date", "category"], as_index=False).agg(
        amount=("amount", lambda v: float(pd.to_numeric(v).fillna(0).sum())),
        services=("service", lambda v: ", ".join(v.head(4)) + (" и др." if len(v) > 4 else "")),
    )
    top = float(timeline["amount"].max() or 0)
    # Legend of circle sizes in rubles: up to three round sums under the largest visit.
    steps = sorted({_round_sum(top * share) for share in (0.15, 0.5, 1)} - {0}) if top else []
    dates = timeline["visit_date"]
    date_scale = alt.Scale(padding=14)
    if dates.nunique() == 1:
        first_visit = dates.iloc[0]
        date_scale = alt.Scale(domain=[(first_visit - timedelta(days=14)).isoformat(), (first_visit + timedelta(days=14)).isoformat()])
    chart = alt.Chart(timeline).mark_circle(opacity=0.85).encode(
        x=alt.X("visit_date:T", title=None, scale=date_scale,
                axis=alt.Axis(format="%d.%m.%y", tickCount=6, grid=True)),
        y=alt.Y("category:N", title=None, sort=alt.EncodingSortField("amount", op="sum", order="descending"),
                axis=alt.Axis(ticks=False, domain=False, labelLimit=170, grid=True)),
        size=alt.Size("amount:Q", scale=alt.Scale(range=[40, 700], domain=[0, max(top, 1)]),
                      legend=alt.Legend(title="Сумма визита", direction="horizontal", values=steps,
                                        labelExpr=ui.RUB_LABEL,
                                        symbolFillColor=ui.COLORS["cobalt"], symbolStrokeColor="#FFFFFF", symbolOpacity=0.85,
                                        titleOrient="left", titleAnchor="middle")),
        tooltip=[alt.Tooltip("visit_date:T", title="Дата", format="%d.%m.%Y"),
                 alt.Tooltip("category:N", title="Направление"), alt.Tooltip("services:N", title="Услуги"),
                 alt.Tooltip("amount:Q", title="Сумма, ₽", format=",.0f")],
    )
    st.altair_chart(chart.properties(height=max(140, 38 * timeline["category"].nunique())), width="stretch")

ui.anchor("patient-visits")
with st.container(key="card_patient_visits"):
    ui.panel_head("Визиты", f"{len(visits)} в архиве")
    table = lines.groupby(["visit_id", "visit_date"], as_index=False, sort=False).agg(
        services=("service", lambda v: "; ".join(dict.fromkeys(v))),
        doctors=("doctor", lambda v: ", ".join(dict.fromkeys(d for d in v if d))),
        total=("visit_total", "first"),
    )
    rows = "".join(
        f"<tr><td>{row.visit_date:%d.%m.%Y}</td><td>{row.services}</td><td>{row.doctors}</td><td>{ui.money(row.total)}</td></tr>"
        for row in table.itertuples()
    )
    st.html(f"""<div class="table-scroll"><table class="plain visits"><thead><tr><th>Дата</th><th>Услуги</th><th>Врач</th><th>Сумма</th></tr></thead>
        <tbody>{rows}</tbody></table></div>""")
    st.html('<p class="note">Имена пациентов и врачей изменены, комментарии скрыты.</p>')
