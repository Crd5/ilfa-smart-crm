import altair as alt
import pandas as pd
import streamlit as st

from src import ui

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

query = st.text_input("Найти пациента", placeholder="Фамилия или имя, например: Фамилия 149",
                      label_visibility="collapsed")
if query or "patient_id" not in st.session_state:
    found = ui.find_patients(query)
    if found.empty:
        ui.mascot_status("think", "Пациенты не найдены.", "Проверьте написание или введите часть имени.")
        st.stop()
    found = found.assign(total=found["total"].map(ui.money))
    with st.container(key="card_patient_search"):
        event = st.dataframe(
            found, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
            column_order=["full_name", "visits", "last_visit", "total"],
            column_config={
                "full_name": "Пациент", "visits": st.column_config.NumberColumn("Визитов", width="small"),
                "last_visit": st.column_config.DateColumn("Последний визит", format="DD.MM.YYYY"),
                "total": "Потратил",
            },
        )
    if not event.selection.rows:
        ui.mascot_status("wave", "Выберите пациента в таблице.", "Откроется история лечения и готовый повод для звонка.")
        st.stop()
    st.session_state["patient_id"] = int(found.iloc[event.selection.rows[0]]["patient_id"])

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
st.html(f'<h2 style="margin:.4rem 0 .5rem">{card["full_name"]}</h2><div style="display:flex;gap:.4rem;flex-wrap:wrap">'
        f'{"".join(chips)}</div>')

if visits.empty:
    ui.mascot_status("think", "До выбранной даты визитов не было.")
    st.stop()
recency = (day - visits["visit_date"].max()).days
ui.facts([
    (ui.money(visits["visit_total"].sum()), "потратил за всё время", "coins"),
    (ui.number(len(visits)), ui.plural(len(visits), "визит", "визита", "визитов"), "visits"),
    (f"{visits['visit_date'].min():%d.%m.%Y}", "первый визит в архиве", None),
    (f"{visits['visit_date'].max():%d.%m.%Y}", f"последний визит, {recency} дн. назад", None),
])

ui.anchor("patient-offer")
with st.container(key="card_patient_offer"):
    st.subheader("Что предложить")
    if pd.isna(offer["rule"]):
        st.html('<p class="note">Повода для контакта пока нет.</p>')
    else:
        about, message = st.columns([1, 1.25], gap="large")
        review = ('<p class="note"><b>Перед звонком:</b> подтвердите незавершённый этап по карте.</p>') if offer["requires_review"] else ""
        expected = (f'<div class="roi-pair" style="margin:1rem 0"><div><b>{ui.money(offer["expected_payment"])}</b><span>ожидаемая сумма</span></div>'
                    f'<div><b>{ui.TONE_LABELS[offer["tone"]]}</b><span>тон сообщения</span></div></div>'
                    if offer["expected_payment"] else
                    f'<div class="roi-pair" style="margin:1rem 0"><div><b>{ui.TONE_LABELS[offer["tone"]]}</b><span>тон сообщения</span></div></div>')
        about.html(f"""
            <p style="font-size:1.2rem;font-weight:650;margin:0 0 .5rem;line-height:1.35">{offer["offer"]}</p>
            <p class="note" style="margin:0"><b>Почему:</b> {offer["reason"]}</p>{expected}{review}""")
        message.html(f"""<div class="say-card"><img src="/app/static/mascot-phone.png" alt="" width="64">
            <div class="message">{offer["message"]}</div></div>""")

with st.container(key="card_patient_timeline"):
    st.subheader("История лечения")
    timeline = lines.groupby(["visit_id", "visit_date", "category"], as_index=False).agg(
        amount=("amount", lambda v: float(pd.to_numeric(v).fillna(0).sum())),
        services=("service", lambda v: ", ".join(v.head(4)) + (" и др." if len(v) > 4 else "")),
    )
    chart = alt.Chart(timeline).mark_circle(color="#3346D3", opacity=0.85, stroke="#FFFFFF", strokeWidth=1).encode(
        x=alt.X("visit_date:T", title=None, axis=alt.Axis(format="%d.%m.%y", tickCount=6)),
        y=alt.Y("category:N", title=None, sort=alt.EncodingSortField("amount", op="sum", order="descending"),
                axis=alt.Axis(ticks=False, domain=False, labelLimit=170)),
        size=alt.Size("amount:Q", legend=None, scale=alt.Scale(range=[40, 700])),
        tooltip=[alt.Tooltip("visit_date:T", title="Дата", format="%d.%m.%Y"),
                 alt.Tooltip("category:N", title="Направление"), alt.Tooltip("services:N", title="Услуги"),
                 alt.Tooltip("amount:Q", title="Сумма, ₽", format=",.0f")],
    )
    st.altair_chart(chart.properties(height=max(140, 38 * timeline["category"].nunique())), width="stretch")

ui.anchor("patient-visits")
with st.container(key="card_patient_visits"):
    st.subheader("Визиты")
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
    st.html('<p class="note">Имена врачей и комментарии скрыты.</p>')
