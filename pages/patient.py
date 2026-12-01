import altair as alt
import pandas as pd
import streamlit as st

from src import ui

day = ui.as_of()
ui.header("Пациент", "Вся история пациента на одном экране и что ему предложить.")

query = st.text_input("Найти пациента", placeholder="Фамилия или имя, например: Фамилия 149",
                      label_visibility="collapsed")
if query or "patient_id" not in st.session_state:
    found = ui.find_patients(query)
    if found.empty:
        st.info("Никого не нашли. Проверьте написание: поиск идёт по части фамилии или имени.")
        st.stop()
    if not query:
        ui.mascot("think", "Найдите пациента по фамилии или откройте его из списка звонков и облака на странице "
                           "«Клиника». Пока показываю тех, кто потратил больше всех.")
    found = found.assign(total=found["total"].map(ui.money))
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
    chips.append(ui.chip({"Жен": "женщина", "Муж": "мужчина"}.get(card["sex"], card["sex"]), "#5D6168"))
if isinstance(offer["signal"], str) and offer["signal"]:
    chips.append(ui.chip(offer["signal"], "#D63B63"))
st.html(f'<h2 style="margin:.4rem 0 .5rem">{card["full_name"]}</h2><div style="display:flex;gap:.4rem;flex-wrap:wrap">'
        f'{"".join(chips)}</div>')

if visits.empty:
    st.info("До выбранной даты анализа визитов не было.")
    st.stop()
recency = (day - visits["visit_date"].max()).days
st.html(f"""<div class="facts">
    <div><b>{ui.money(visits["visit_total"].sum())}</b><span>потратил за всё время</span></div>
    <div><b>{len(visits)}</b><span>{ui.plural(len(visits), "визит", "визита", "визитов")}</span></div>
    <div><b>{visits["visit_date"].min():%d.%m.%Y}</b><span>первый визит в архиве</span></div>
    <div><b>{visits["visit_date"].max():%d.%m.%Y}</b><span>последний визит, {recency} дн. назад</span></div>
</div>""")

left, right = st.columns([1, 1.25], gap="large")
with left:
    st.subheader("Что предложить")
    if pd.isna(offer["rule"]):
        st.html('<p class="note">Повода для контакта нет: пациент был недавно, и лечение не выглядит прерванным.</p>')
    else:
        review = ('<p class="note"><b>Перед звонком</b> администратор сверяет повод с картой: в архиве нет плана '
                  'лечения, поэтому незавершённость нужно подтвердить.</p>') if offer["requires_review"] else ""
        expected = (f'<p class="note">Ожидаемая сумма: <b>{ui.money(offer["expected_payment"])}</b></p>'
                    if offer["expected_payment"] else "")
        st.html(f"""
            <p style="font-size:1.15rem;font-weight:600;margin:0 0 .3rem">{offer["offer"]}</p>
            <p class="note" style="margin:0 0 1rem"><b>Почему:</b> {offer["reason"]}</p>
            <div class="message">{offer["message"]}</div>
            <p class="note" style="margin-top:.6rem">Тон: {ui.TONE_LABELS[offer["tone"]].lower()}.
            Он выбран по истории лечения: возраст и семья в данных не указаны.</p>{expected}{review}""")

with right:
    st.subheader("История лечения")
    timeline = lines.groupby(["visit_id", "visit_date", "category"], as_index=False).agg(
        amount=("amount", lambda v: float(pd.to_numeric(v).fillna(0).sum())),
        services=("service", lambda v: ", ".join(v.head(4)) + (" и др." if len(v) > 4 else "")),
    )
    chart = alt.Chart(timeline).mark_circle(color="#D63B63", opacity=0.85, stroke="#FAF6EE", strokeWidth=1).encode(
        x=alt.X("visit_date:T", title=None, axis=alt.Axis(format="%d.%m.%y", tickCount=6)),
        y=alt.Y("category:N", title=None, sort=alt.EncodingSortField("amount", op="sum", order="descending"),
                axis=alt.Axis(ticks=False, domain=False, labelLimit=170)),
        size=alt.Size("amount:Q", legend=None, scale=alt.Scale(range=[40, 700])),
        tooltip=[alt.Tooltip("visit_date:T", title="Дата", format="%d.%m.%Y"),
                 alt.Tooltip("category:N", title="Направление"), alt.Tooltip("services:N", title="Услуги"),
                 alt.Tooltip("amount:Q", title="Сумма, ₽", format=",.0f")],
    )
    st.altair_chart(chart.properties(height=max(140, 38 * timeline["category"].nunique())), width="stretch")

st.subheader("Визиты")
table = lines.groupby(["visit_id", "visit_date"], as_index=False, sort=False).agg(
    services=("service", lambda v: "; ".join(dict.fromkeys(v))),
    doctors=("doctor", lambda v: ", ".join(dict.fromkeys(d for d in v if d))),
    total=("visit_total", "first"),
)
st.dataframe(
    table.assign(total=table["total"].map(ui.money)), hide_index=True, width="stretch",
    column_order=["visit_date", "services", "doctors", "total"],
    column_config={
        "visit_date": st.column_config.DateColumn("Дата", format="DD.MM.YYYY", width="small"),
        "services": st.column_config.TextColumn("Услуги", width="large"),
        "doctors": st.column_config.TextColumn("Врач", width="small"),
        "total": st.column_config.TextColumn("Сумма", width="small"),
    },
)
st.html('<p class="note">Врачи показаны номерами, комментарии администраторов не выводятся: '
        'из них берутся только признаки незавершённого лечения.</p>')
