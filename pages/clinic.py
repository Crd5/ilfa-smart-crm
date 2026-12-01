import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from src import ui
from src.personalization import display_service

day = ui.as_of()
ui.header("Клиника", "Откуда приходят деньги и как устроена база пациентов.")

first, last = ui.archive_range()
end = min(day, last)
data = ui.dashboard(first, end)
kpis = data["kpis"]

st.html(f"""<div class="facts">
    <div><b>{ui.money(kpis["revenue"], short=True)}</b><span>выручка с {first:%d.%m.%Y} по {end:%d.%m.%Y}</span></div>
    <div><b>{ui.number(kpis["visit_count"])}</b><span>визитов, из них с услугами {ui.number(kpis["visits_with_services"])}</span></div>
    <div><b>{ui.money(kpis["average_check"])}</b><span>средний чек визита с услугами</span></div>
    <div><b>{ui.money(kpis["historical_ltv"])}</b><span>выручка на пациента за всё время (LTV)</span></div>
</div>""")

# Monthly dynamics
MONTHS = ["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]
monthly = data["monthly"].assign(
    revenue=lambda f: f["revenue"].astype(float) / 1_000_000,
    label=lambda f: [f"{MONTHS[m.month - 1]} {m:%y}" for m in f["month"]],
)
measure = st.segmented_control("Показатель", ["Выручка", "Визиты"], default="Выручка", label_visibility="collapsed")
field, title, fmt = ("revenue", "млн ₽", ",.1f") if measure != "Визиты" else ("visit_count", "визитов", ",.0f")
peak = monthly.loc[monthly[field].idxmax()]
monthly["peak"] = monthly["label"] == peak["label"]
bars = alt.Chart(monthly).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, width={"band": 0.72}).encode(
    x=alt.X("label:O", title=None, sort=None, axis=alt.Axis(labelAngle=0)),
    y=alt.Y(f"{field}:Q", title=title, axis=alt.Axis(format=fmt, tickCount=4)),
    color=alt.Color("peak:N", legend=None, scale=alt.Scale(domain=[True, False], range=["#D63B63", "#F2C6D2"])),
    tooltip=[alt.Tooltip("label:O", title="Месяц"), alt.Tooltip(f"{field}:Q", title=title, format=fmt)],
)
st.altair_chart(bars.properties(height=260), width="stretch")
peak_text = f"{peak[field]:.1f} млн ₽".replace(".", ",") if field == "revenue" else f"{int(peak[field])} визитов"
st.html(f'<p class="note">Пик: {peak["label"]}, {peak_text}. В архиве один год, поэтому это динамика, '
        f'а не подтверждённая сезонность: для сезонности нужны данные нескольких лет.</p>')

# Revenue by category and top services
lines = ui.history(end)
lines = lines[lines["visit_date"] >= first]
by_category = (lines.groupby("category", as_index=False)["amount"].sum()
               .assign(amount=lambda f: f["amount"].astype(float))
               .query("amount > 0").sort_values("amount", ascending=False))
by_category["share"] = by_category["amount"] / by_category["amount"].sum()
by_category["label"] = by_category.apply(
    lambda r: f"{r.amount / 1_000_000:.1f} млн ₽ · {r.share:.0%}".replace(".", ","), axis=1)

left, right = st.columns([1, 1.1], gap="large")
with left:
    st.subheader("Выручка по направлениям")
    base = alt.Chart(by_category).encode(
        y=alt.Y("category:N", sort="-x", title=None, axis=alt.Axis(labelLimit=180, ticks=False, domain=False)),
        x=alt.X("amount:Q", title=None, axis=None, scale=alt.Scale(domain=[0, by_category["amount"].max() * 1.45])),
    )
    chart = base.mark_bar(color="#D63B63", cornerRadiusEnd=3, height=16) + base.mark_text(
        align="left", dx=6, color="#33383E", fontSize=12).encode(text="label:N")
    st.altair_chart(chart.properties(height=34 * len(by_category)), width="stretch")
    top = by_category.iloc[0]
    st.html(f'<p class="note">{top.category} даёт {top.share:.0%} выручки. Категории собраны по ключевым словам '
            f'из 425 названий услуг прайса.</p>')
with right:
    st.subheader("Десять самых прибыльных услуг")
    services = data["top_services"].assign(
        service_name=lambda f: f["service_name"].map(display_service),
        revenue=lambda f: f["revenue"].map(ui.money),
        quantity=lambda f: f["quantity"].astype(int),
    )
    st.dataframe(
        services[["service_name", "quantity", "revenue"]], hide_index=True, width="stretch", height=390,
        column_config={
            "service_name": st.column_config.TextColumn("Услуга"),
            "quantity": st.column_config.NumberColumn("Раз", format="%d", width="small"),
            "revenue": st.column_config.TextColumn("Выручка", width="small"),
        },
    )
    st.html('<p class="note">Это выручка, а не прибыль: себестоимости услуг в выгрузке нет.</p>')

# Patient base in RFM space
st.subheader("Пациенты: давно, часто, дорого")
segments = ui.segments(day).merge(ui.patient_names(), on="patient_id", how="left")
counts = segments["segment"].value_counts()
options = ["Все"] + [f"{ui.SEGMENTS[key]} · {counts.get(key, 0)}" for key in ui.SEGMENTS]
choice = st.segmented_control("Сегмент", options, default="Все", label_visibility="collapsed")
highlight = None if choice in (None, "Все") else list(ui.SEGMENTS)[options.index(choice) - 1]

st.html('<p class="note">Каждая точка это пациент. Правее значит дольше не приходил, выше значит больше потратил, '
        'дальше от вас значит чаще ходит. Покрутите облако мышью и нажмите на точку, чтобы открыть карточку.</p>')


def scale(values: pd.Series) -> np.ndarray:
    values = values.astype(float)
    span = values.max() - values.min()
    return (values - values.min()) / span * 2 - 1 if span else values * 0


jitter = (segments["patient_id"] * 2654435761 % 1000 / 1000 - 0.5) * 0.06  # spreads equal visit counts
cloud = pd.DataFrame({
    "id": segments["patient_id"],
    "x": scale(segments["recency_days"]),
    # Visits without services have zero cost; clipping keeps them from squashing the scale.
    "y": scale(np.log(segments["monetary"].astype(float).clip(lower=1000))),
    "z": -scale(np.log(segments["frequency"])) + jitter,
    "seg": segments["segment"],
    "name": segments["full_name"],
    "label": segments["segment"].map(ui.SEGMENTS),
    "text": [f"{ui.money(m)} · визитов {f} · был {r} дн. назад"
             for m, f, r in zip(segments["monetary"], segments["frequency"], segments["recency_days"])],
})

flat = st.toggle("Плоский вид", help="Обычный график на случай, если 3D не работает на проекторе.")
if flat:
    pick = alt.selection_point(fields=["patient_id"], on="click")
    scatter = alt.Chart(segments.assign(label=segments["segment"].map(ui.SEGMENTS),
                                        monetary=segments["monetary"].astype(float).clip(lower=1))).mark_circle(
        opacity=0.75).encode(
        x=alt.X("recency_days:Q", title="дней с последнего визита"),
        y=alt.Y("monetary:Q", title="потратил, ₽", scale=alt.Scale(type="log")),
        size=alt.Size("frequency:Q", title="визитов", scale=alt.Scale(range=[12, 260])),
        color=alt.Color("label:N", title=None, scale=alt.Scale(domain=list(ui.SEGMENTS.values()),
                                                                range=list(ui.SEGMENT_COLORS.values()))),
        tooltip=[alt.Tooltip("full_name:N", title="Пациент"), alt.Tooltip("label:N", title="Сегмент"),
                 alt.Tooltip("monetary:Q", title="Потратил", format=",.0f"),
                 alt.Tooltip("frequency:Q", title="Визитов"), alt.Tooltip("recency_days:Q", title="Дней назад")],
    ).add_params(pick)
    event = st.altair_chart(scatter.properties(height=460), width="stretch", on_select="rerun", key="flat")
    picked = event.selection.get("param_1") if event else None
    if picked:
        ui.open_patient(picked[0]["patient_id"])
else:
    result = ui.scene("ilfa_rfm", "rfm3d.js", {
        "points": cloud.to_dict("records"),
        "colors": ui.SEGMENT_COLORS,
        "highlight": highlight,
        "axes": ["давно не был →", "потратил больше ↑", "ходит чаще"],
    }, key="rfm", height=520, on_pick=lambda: None)
    if result and result.pick:
        ui.open_patient(result.pick)

legend = "".join(
    f"<div><b style='color:{ui.SEGMENT_COLORS[key]}'>{ui.number(counts.get(key, 0))}</b>"
    f"<span>{ui.SEGMENTS[key]}: {ui.SEGMENT_HINTS[key].lower()}</span></div>"
    for key in ui.SEGMENTS
)
st.html(f'<div class="facts">{legend}</div>')
st.html('<p class="note">Каждому пациенту присвоен один основной сегмент в таком порядке: давно не были, '
        'дорогое лечение, регулярные, пришли один раз. Порог «дорогого» лечения считается по данным: '
        'верхняя четверть пациентов по сумме.</p>')
