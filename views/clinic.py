import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from src import ui
from src.personalization import display_service

def scale(values: pd.Series) -> np.ndarray:
    values = values.astype(float)
    span = values.max() - values.min()
    return (values - values.min()) / span * 2 - 1 if span else values * 0


day = ui.as_of()
ui.header("Клиника", "Выручка, направления и сегменты пациентов.")

period = ui.archive_range()
if period is None or day < period[0]:
    ui.mascot_status("think", "За выбранный период визитов нет.", "Измените дату анализа или загрузите карточки.")
    st.stop()
first, last = period
end = min(day, last)
data = ui.dashboard(first, end)
kpis = data["kpis"]

ui.anchor("clinic-kpi")
ui.facts([
    (ui.money(kpis["revenue"], short=True), f"выручка с {first:%d.%m.%Y} по {end:%d.%m.%Y}", "coins",
     "Сумма визитов за период из XLS, с учётом скидок."),
    (ui.number(kpis["visit_count"]), f"визитов, с услугами {ui.number(kpis['visits_with_services'])}", "visits",
     "Одна XLS-карточка = один визит. В части визитов услуг нет (консультации, отмены)."),
    (ui.money(kpis["average_check"]), "средний чек визита с услугами", "receipt",
     "Выручка, делённая на число визитов с услугами."),
    (ui.money(kpis["historical_ltv"]), "выручка на пациента (LTV)", "people",
     "Вся выручка за период, делённая на число пациентов."),
])

# Monthly dynamics
MONTHS = ["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]
monthly = data["monthly"].assign(
    revenue=lambda f: f["revenue"].astype(float) / 1_000_000,
    label=lambda f: [f"{MONTHS[m.month - 1]} {m:%y}" for m in f["month"]],
)
with st.container(key="card_clinic_monthly"):
    measure = st.segmented_control("Показатель", ["Выручка", "Визиты"], default="Выручка", label_visibility="collapsed")
    field, title, fmt = ("revenue", "млн ₽", ",.1f") if measure != "Визиты" else ("visit_count", "визитов", ",.0f")
    peak = monthly.loc[monthly[field].idxmax()]
    monthly["peak"] = monthly["label"] == peak["label"]
    # Hovered month lights up, so it is clear the bars are live data with tooltips.
    hover = alt.selection_point(name="hover", on="pointerover", clear="pointerout", fields=["label"], empty=False)
    bars = alt.Chart(monthly).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, width={"band": 0.72}, cursor="pointer").encode(
        x=alt.X("label:O", title=None, sort=None, axis=alt.Axis(labelAngle=-35, labelOverlap=False)),
        y=alt.Y(f"{field}:Q", title=title, axis=alt.Axis(format=fmt, tickCount=4)),
        color=alt.condition(hover, alt.value("#22A88E"), alt.Color(
            "peak:N", legend=None, scale=alt.Scale(domain=[True, False], range=["#3346D3", "#C9D1F5"]))),
        tooltip=[alt.Tooltip("label:O", title="Месяц"), alt.Tooltip(f"{field}:Q", title=title, format=fmt)],
    ).add_params(hover)
    st.altair_chart(bars.properties(height=260), width="stretch")
    peak_text = f"{peak[field]:.1f} млн ₽".replace(".", ",") if field == "revenue" else f"{int(peak[field])} визитов"
    st.html(f'<p class="note">Пик: {peak["label"]}, {peak_text}.</p>')

# Revenue by category and top services
lines = ui.history(end)
lines = lines[lines["visit_date"] >= first]
by_category = (lines.groupby("category", as_index=False)["amount"].sum()
               .assign(amount=lambda f: f["amount"].astype(float))
               .query("amount > 0").sort_values("amount", ascending=False))
by_category["share"] = by_category["amount"] / by_category["amount"].sum()
by_category["label"] = by_category.apply(
    lambda r: f"{r.amount / 1_000_000:.1f} млн ₽ · {r.share:.0%}".replace(".", ","), axis=1)

ui.companion([
    {"anchor": "clinic-kpi", "pose": "wave", "text": "Сравните выручку и визиты за доступный период."},
    {"anchor": "clinic-services", "pose": "clipboard", "text": "Посмотрите, какие направления и услуги приносят больше выручки."},
    {"anchor": "clinic-rfm", "pose": "think", "text": "Правее: дольше без визита. Выше: больше потратил. Вглубь: чаще ходит.",
     "hover": ".st-key-card_clinic_rfm [class*='st-key-rfm']"},
], faq=[
    ("Что приносит больше всего?", f"{by_category.iloc[0]['category']}: {by_category.iloc[0]['share']:.0%} выручки за период."
     if len(by_category) else "За период нет выручки по услугам."),
    ("Какой месяц лучший?", f"По выручке {monthly.loc[monthly['revenue'].idxmax(), 'label']}. Наведите на столбец, чтобы увидеть сумму."),
    ("Как читать облако?", "Каждая точка: пациент. Правее: дольше не был. Выше: больше потратил. Вглубь: чаще ходит. Нажмите на точку."),
    ("Кто такие «давно не были»?", "Пациенты без визита полгода и дольше. Им предлагаем вернуться на осмотр."),
])

ui.anchor("clinic-services")
left, right = st.columns([1, 1.1], gap="large")
with left, st.container(key="card_clinic_categories"):
    st.subheader("Выручка по направлениям")
    # Plain HTML bars: the value never gets clipped and each row highlights on hover.
    peak_amount = by_category["amount"].max() if len(by_category) else 1
    st.html('<div class="bars">' + "".join(
        f'<div class="bar-row"><span>{row.category}</span>'
        f'<i style="--w:{row.amount / peak_amount * 100:.1f}%"></i>'
        f'<b>{ui.money(row.amount, short=True)} · {row.share:.0%}</b></div>'
        for row in by_category.itertuples()) + "</div>")
    top = by_category.iloc[0]
    st.html(f'<p class="note">{top.category} даёт {top.share:.0%} выручки.</p>')
with right, st.container(key="card_clinic_services"):
    st.subheader("Топ-10 услуг по выручке")
    rows = "".join(
        f"<tr><td>{display_service(row.service_name)}</td><td>{int(row.quantity)}</td><td>{ui.money(row.revenue)}</td></tr>"
        for row in data["top_services"].itertuples()
    )
    st.html(f"""<table class="plain"><thead><tr><th>Услуга</th><th>Раз</th><th>Выручка</th></tr></thead>
        <tbody>{rows}</tbody></table>""")


# Patient base in RFM space
ui.anchor("clinic-rfm")
with st.container(key="card_clinic_rfm"):
    st.subheader("Пациенты: давно, часто, дорого")
    segments = ui.segments(day).merge(ui.patient_names(), on="patient_id", how="left")
    counts = segments["segment"].value_counts()
    options = ["Все"] + [f"{ui.SEGMENTS[key]} · {counts.get(key, 0)}" for key in ui.SEGMENTS]
    choice = st.segmented_control("Сегмент", options, default="Все", label_visibility="collapsed")
    highlight = None if choice in (None, "Все") else list(ui.SEGMENTS)[options.index(choice) - 1]

    st.html('<p class="note">Каждая точка: пациент. Вправо: дольше не был, вверх: больше потратил, вглубь: чаще ходит. '
            'Поверните облако мышью и нажмите на точку, чтобы открыть карточку.</p>')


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
        pick = alt.selection_point(name="pick", fields=["patient_id"], on="click")
        flat_data = segments.assign(label=segments["segment"].map(ui.SEGMENTS),
                                    monetary=segments["monetary"].astype(float).clip(lower=1000))
        if highlight:
            flat_data = flat_data[flat_data["segment"] == highlight]
        scatter = alt.Chart(flat_data).mark_circle(size=46, opacity=0.7, stroke="#FFFFFF", strokeWidth=0.6).encode(
            x=alt.X("recency_days:Q", title="дней с последнего визита →"),
            y=alt.Y("monetary:Q", title="потратил, ₽ ↑", scale=alt.Scale(type="log", domain=[1000, flat_data["monetary"].max()]),
                    axis=alt.Axis(values=[1000, 10000, 100000, 1000000], labelExpr="datum.value >= 1e6 ? datum.value / 1e6 + ' млн' : datum.value / 1e3 + ' тыс.'")),
            color=alt.Color("label:N", title=None, legend=alt.Legend(orient="bottom", direction="horizontal"),
                            scale=alt.Scale(domain=list(ui.SEGMENTS.values()), range=list(ui.SEGMENT_COLORS.values()))),
            tooltip=[alt.Tooltip("full_name:N", title="Пациент"), alt.Tooltip("label:N", title="Сегмент"),
                     alt.Tooltip("monetary:Q", title="Потратил", format=",.0f"),
                     alt.Tooltip("frequency:Q", title="Визитов"), alt.Tooltip("recency_days:Q", title="Дней назад")],
        ).add_params(pick)
        event = st.altair_chart(scatter.properties(height=460), width="stretch", on_select="rerun", key="flat")
        picked = event.selection.get("pick") if event else None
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

ui.facts([
    (ui.number(counts.get(key, 0)), f"{ui.SEGMENTS[key]}: {ui.SEGMENT_HINTS[key].lower()}", None)
    for key in ui.SEGMENTS
], colors=list(ui.SEGMENT_COLORS.values()))
