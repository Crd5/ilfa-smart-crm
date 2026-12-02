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
ui.header("Клиника", "Пациенты в трёх измерениях, выручка по месяцам и направлениям.")

period = ui.archive_range()
if period is None or day < period[0]:
    ui.mascot_status("think", "За выбранный период визитов нет.", "Измените дату анализа или загрузите карточки.")
    st.stop()
first, last = period
end = min(day, last)
data = ui.dashboard(first, end)
kpis = data["kpis"]

ui.anchor("clinic-kpi")
ui.kpis([
    {"value": ui.money(kpis["revenue"], short=True), "label": f"выручка с {first:%d.%m.%Y} по {end:%d.%m.%Y}",
     "hint": "Сумма визитов за период из XLS, с учётом скидок."},
    {"value": ui.number(kpis["visit_count"]), "label": f"визитов, с услугами {ui.number(kpis['visits_with_services'])}",
     "hint": "Одна XLS-карточка = один визит. В части визитов услуг нет (консультации, отмены)."},
    {"value": ui.money(kpis["average_check"]), "label": "средний чек визита с услугами",
     "hint": "Выручка, делённая на число визитов с услугами."},
    {"value": ui.money(kpis["historical_ltv"]), "label": "выручка на пациента (LTV)",
     "hint": "Вся выручка за период, делённая на число пациентов."},
])

lines = ui.history(end)
lines = lines[lines["visit_date"] >= first]
by_category = (lines.groupby("category", as_index=False)["amount"].sum()
               .assign(amount=lambda f: f["amount"].astype(float))
               .query("amount > 0").sort_values("amount", ascending=False))
by_category["share"] = by_category["amount"] / by_category["amount"].sum()
monthly = data["monthly"].assign(
    revenue=lambda f: f["revenue"].astype(float) / 1_000_000,
    label=lambda f: [ui.month_label(m) for m in f["month"]],
)

ui.companion([
    {"anchor": "clinic-kpi", "pose": "wave", "text": "Каждая светящаяся точка ниже: пациент. Нажмите на любую, откроется карточка."},
    {"anchor": "clinic-rfm", "pose": "think", "text": "Правее: дольше без визита. Выше: больше потратил. Вглубь: чаще ходит.",
     "hover": ".st-key-card_clinic_rfm [class*='st-key-rfm']"},
    {"anchor": "clinic-bars", "pose": "clipboard", "text": "Столбцы: выручка направления за месяц. Наведите на столбец, чтобы увидеть сумму."},
    {"anchor": "clinic-services", "pose": "clipboard", "text": "Здесь видно, какие направления и услуги приносят больше выручки."},
], faq=[
    ("Как читать облако?", "Каждая точка: пациент. Правее: дольше не был. Выше: больше потратил. Вглубь: чаще ходит. Нажмите на точку."),
    ("Что приносит больше всего?", f"{by_category.iloc[0]['category']}: {by_category.iloc[0]['share']:.0%} выручки за период."
     if len(by_category) else "За период нет выручки по услугам."),
    ("Какой месяц лучший?", f"По выручке {monthly.loc[monthly['revenue'].idxmax(), 'label']}. Наведите на столбец, чтобы увидеть сумму."
     if len(monthly) else "За период нет визитов."),
    ("Кто такие «давно не были»?", "Пациенты без визита полгода и дольше. Им предлагаем вернуться на осмотр."),
])

# Patient base in RFM space: the lead block of the screen.
ui.anchor("clinic-rfm")
segments = ui.segments(day).merge(ui.patient_names(), on="patient_id", how="left")
counts = segments["segment"].value_counts()
with st.container(key="card_clinic_rfm"):
    ui.panel_head("Пациенты: давно, часто, дорого",
                  f"{ui.number(len(segments))} {ui.plural(len(segments), 'пациент', 'пациента', 'пациентов')} на {day:%d.%m.%Y}")
    flat = st.toggle("Плоский вид", help="Обычный график на случай, если 3D не работает на проекторе.")
    if flat:
        pick = alt.selection_point(name="pick", fields=["patient_id"], on="click")
        flat_data = segments.assign(label=segments["segment"].map(ui.SEGMENTS),
                                    monetary=segments["monetary"].astype(float).clip(lower=1000))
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
        event = st.altair_chart(scatter.properties(height=520), width="stretch", on_select="rerun", key="flat")
        picked = event.selection.get("pick") if event else None
        if picked:
            ui.open_patient(picked[0]["patient_id"])
    else:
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
        result = ui.scene("ilfa_rfm", "rfm3d.js", {
            "points": cloud.to_dict("records"),
            "colors": ui.SEGMENT_GLOW,
            "names": ui.SEGMENTS,
            "counts": {key: int(counts.get(key, 0)) for key in ui.SEGMENTS},
            "highlight": None,
            "axes": ["давно не был →", "потратил больше ↑", "ходит чаще"],
            "title": "RFM-облако",
            "subtitle": "давность · частота · сумма",
            "hint": "Тяните, чтобы повернуть · колесо: масштаб · нажмите на точку",
        }, key="rfm", height=600, on_pick=lambda: None)
        if result and result.pick:
            ui.open_patient(result.pick)
    st.html('<p class="note">Сегмент в легенде показывает только своих пациентов, второй щелчок возвращает всех. '
            + " ".join(f"<b>{ui.SEGMENTS[key]}</b>: {ui.SEGMENT_HINTS[key].lower()}." for key in ui.SEGMENTS) + "</p>")

# Revenue by month and direction in 3D
ui.anchor("clinic-bars")
grid = ui.month_direction(first, end)
with st.container(key="card_clinic_bars"):
    ui.panel_head("Выручка: месяц × направление", "млн ₽, топ-6 направлений и остальные")
    if grid.empty:
        ui.mascot_status("think", "За период нет выручки по услугам.")
    else:
        top = list(by_category["category"].head(6))
        grid = grid.assign(category=grid["category"].where(grid["category"].isin(top), "Остальные"))
        order = top + (["Остальные"] if (grid["category"] == "Остальные").any() else [])
        table = (grid.pivot_table(index="month", columns="category", values="revenue", aggfunc="sum", fill_value=0)
                 .reindex(columns=order, fill_value=0).sort_index() / 1_000_000)
        ui.scene("ilfa_bars", "bars3d.js", {
            "months": [ui.month_label(m) for m in table.index],
            "categories": order,
            "values": table.round(3).values.tolist(),
            "totals": [f"{table[c].sum():.1f}".replace(".", ",") for c in order],
            "colors": ui.SERIES_GLOW,
            "unit": "млн ₽",
            "axis": "млн ₽",
            "hint": "Тяните, чтобы повернуть · наведите на столбец · легенда выделяет направление",
        }, key="bars", height=520)

# Monthly dynamics
with st.container(key="card_clinic_monthly"):
    head, switch = st.columns([3, 1.2], vertical_alignment="center")
    with head:
        ui.panel_head("Динамика по месяцам")
    measure = switch.segmented_control("Показатель", ["Выручка", "Визиты"], default="Выручка", label_visibility="collapsed")
    field, title, fmt = ("revenue", "млн ₽", ",.1f") if measure != "Визиты" else ("visit_count", "визитов", ",.0f")
    peak = monthly.loc[monthly[field].idxmax()]
    monthly["peak"] = monthly["label"] == peak["label"]
    # Hovered month lights up, so it is clear the bars are live data with tooltips.
    hover = alt.selection_point(name="hover", on="pointerover", clear="pointerout", fields=["label"], empty=False)
    bars = alt.Chart(monthly).mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3, width={"band": 0.7}, cursor="pointer").encode(
        x=alt.X("label:O", title=None, sort=None, axis=alt.Axis(labelAngle=0, labelOverlap="greedy")),
        y=alt.Y(f"{field}:Q", title=title, axis=alt.Axis(format=fmt, tickCount=4)),
        color=alt.condition(hover, alt.value("#2536B8"), alt.Color(
            "peak:N", legend=None, scale=alt.Scale(domain=[True, False], range=["#3346D3", "#C5CDF3"]))),
        tooltip=[alt.Tooltip("label:O", title="Месяц"), alt.Tooltip(f"{field}:Q", title=title, format=fmt)],
    ).add_params(hover)
    st.altair_chart(bars.properties(height=240), width="stretch")
    peak_text = f"{peak[field]:.1f} млн ₽".replace(".", ",") if field == "revenue" else f"{int(peak[field])} визитов"
    st.html(f'<p class="note">Пик: <b>{peak["label"]}</b>, {peak_text}. Тёмный столбец: лучший месяц.</p>')

ui.anchor("clinic-services")
left, right = st.columns([1, 1.15], gap="medium")
with left, st.container(key="card_clinic_categories"):
    ui.panel_head("Выручка по направлениям", "за период")
    # Plain HTML bars: the value never gets clipped and each row highlights on hover.
    peak_amount = by_category["amount"].max() if len(by_category) else 1
    st.html('<div class="bars">' + "".join(
        f'<div class="bar-row"><span>{row.category}</span>'
        f'<i style="--w:{row.amount / peak_amount * 100:.1f}%"></i>'
        f'<b>{ui.money(row.amount, short=True)} · {row.share:.0%}</b></div>'
        for row in by_category.itertuples()) + "</div>")
    if len(by_category):
        top_row = by_category.iloc[0]
        st.html(f'<p class="note">{top_row.category} даёт {top_row.share:.0%} выручки.</p>')
with right, st.container(key="card_clinic_services"):
    ui.panel_head("Топ-10 услуг по выручке")
    rows = "".join(
        f"<tr><td>{display_service(row.service_name)}</td><td>{int(row.quantity)}</td><td>{ui.money(row.revenue)}</td></tr>"
        for row in data["top_services"].itertuples()
    )
    st.html(f"""<table class="plain"><thead><tr><th>Услуга</th><th>Раз</th><th>Выручка</th></tr></thead>
        <tbody>{rows}</tbody></table>""")
