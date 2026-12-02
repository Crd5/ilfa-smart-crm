import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from src import ui
from src.analytics import NO_RETURN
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
     "hint": "Сумма визитов за период из XLS, с учётом скидок. Процент: последний месяц к предыдущему.",
     **ui.trend(data["monthly"], "revenue")},
    {"value": ui.number(kpis["visit_count"]), "label": f"визитов, с услугами {ui.number(kpis['visits_with_services'])}",
     "hint": "Одна XLS-карточка = один визит. В части визитов услуг нет (консультации, отмены).",
     **ui.trend(data["monthly"], "visit_count")},
    {"value": ui.money(kpis["average_check"]), "label": "средний чек визита с услугами",
     "hint": "Выручка, делённая на число визитов с услугами.", **ui.trend(data["monthly"], "average_check")},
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

# Retention, treatment paths and the visit calendar
ui.anchor("clinic-retention")
cohort_box, flow_box = st.columns([1, 1.15], gap="medium")
with cohort_box, st.container(key="card_clinic_cohorts"):
    ui.panel_head("Удержание по когортам", "доля пациентов, вернувшихся через N месяцев")
    cohort = ui.cohorts(end)
    if cohort.empty:
        ui.mascot_status("think", "Для когорт пока мало визитов.")
    else:
        cohort = cohort.assign(label=[ui.month_label(c) for c in pd.to_datetime(cohort["cohort"])],
                               share=cohort["share"].astype(float))
        order = list(dict.fromkeys(cohort.sort_values("cohort")["label"]))
        base = alt.Chart(cohort).encode(
            x=alt.X("months_since:O", title="месяцев после первого визита", axis=alt.Axis(labelAngle=0)),
            y=alt.Y("label:O", title=None, sort=order),
        )
        heat = base.mark_rect(cornerRadius=2, stroke="#FFFFFF", strokeWidth=1.5).encode(
            color=alt.Color("share:Q", legend=None, scale=alt.Scale(range=["#EEF1FD", "#2536B8"], domain=[0, 0.6], clamp=True)),
            tooltip=[alt.Tooltip("label:O", title="Когорта"), alt.Tooltip("months_since:O", title="Месяцев спустя"),
                     alt.Tooltip("patients:Q", title="Пациентов"), alt.Tooltip("share:Q", title="Доля", format=".0%")],
        )
        text = base.mark_text(fontSize=10).encode(
            text=alt.Text("share:Q", format=".0%"),
            color=alt.condition("datum.share > 0.33", alt.value("#FFFFFF"), alt.value("#48526E")),
        )
        st.altair_chart((heat + text).properties(height=330), width="stretch")
        st.html('<p class="note">Строка: месяц первого визита. Столбец 0 всегда 100%, дальше видно, сколько пациентов '
                'возвращаются через месяц, два и так далее.</p>')

with flow_box, st.container(key="card_clinic_flows"):
    ui.panel_head("Пути лечения", "направление первого визита → следующего")
    flows = ui.treatment_flows(end)
    if flows.empty:
        ui.mascot_status("think", "Для путей лечения пока мало визитов.")
    else:
        import plotly.graph_objects as go

        flows = flows.assign(patients=flows["patients"].astype(int))
        keep = list(flows.groupby("source")["patients"].sum().sort_values(ascending=False).head(6).index)
        flows = flows.assign(
            source=flows["source"].where(flows["source"].isin(keep), "Другое"),
            target=flows["target"].where(flows["target"].isin(keep + [NO_RETURN]), "Другое"),
        ).groupby(["source", "target"], as_index=False)["patients"].sum()
        flows = flows[flows["patients"] >= 5]
        names = keep + ["Другое"]
        color = {name: ui.SERIES[i % len(ui.SERIES)] for i, name in enumerate(names)}
        color[NO_RETURN] = "#C5CCDA"
        left = [n for n in names if n in set(flows["source"])]
        right = [n for n in names + [NO_RETURN] if n in set(flows["target"])]
        labels = left + right
        index_left = {n: i for i, n in enumerate(left)}
        index_right = {n: len(left) + i for i, n in enumerate(right)}

        def rgba(hex_color: str, alpha: float) -> str:
            r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
            return f"rgba({r},{g},{b},{alpha})"

        figure = go.Figure(go.Sankey(
            arrangement="snap",
            node={"label": labels, "pad": 14, "thickness": 14, "line": {"width": 0},
                  "color": [color[n] for n in labels],
                  "hovertemplate": "%{label}: %{value} пациентов<extra></extra>"},
            link={"source": [index_left[s] for s in flows["source"]], "target": [index_right[t] for t in flows["target"]],
                  "value": flows["patients"].tolist(),
                  "color": [rgba(color[t] if t == NO_RETURN else color[s], 0.32) for s, t in zip(flows["source"], flows["target"])],
                  "hovertemplate": "%{source.label} → %{target.label}: %{value} пациентов<extra></extra>"},
        ))
        figure.update_layout(height=360, margin={"l": 4, "r": 4, "t": 8, "b": 8}, paper_bgcolor="rgba(0,0,0,0)",
                             font={"family": "Onest, sans-serif", "size": 12, "color": "#10162B"},
                             hoverlabel={"bgcolor": "#FFFFFF", "font": {"family": "Onest, sans-serif"}})
        st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})
        lost = int(flows.loc[flows["target"] == NO_RETURN, "patients"].sum())
        st.html(f'<p class="note">Слева направление первого визита, справа следующего. <b>{ui.number(lost)}</b> '
                f'{ui.plural(lost, "пациент", "пациента", "пациентов")} не вернулись после первого визита: это аудитория для «Рассылки».</p>')

with st.container(key="card_clinic_calendar"):
    daily = ui.daily_visits(max(first, end - pd.Timedelta(days=364)), end)
    ui.panel_head("Календарь визитов", f"визитов в день, {ui.number(int(daily['visits'].sum()))} за 12 месяцев")
    if not daily.empty:
        days = pd.to_datetime(daily["day"])
        start_monday = days.min() - pd.Timedelta(days=days.min().weekday())
        daily = daily.assign(
            week_start=start_monday + pd.to_timedelta((days - start_monday).dt.days // 7 * 7, unit="D"),
            weekday=days.dt.day_of_week, date=days, revenue=daily["revenue"].astype(float),
        )
        daily["week_end"] = daily["week_start"] + pd.Timedelta(days=7)
        weekdays = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
        daily["wd"] = daily["weekday"].map(dict(enumerate(weekdays)))
        months = str(ui.MONTHS).replace("'", '"')
        calendar = alt.Chart(daily).mark_rect(cornerRadius=2, stroke="#FFFFFF", strokeWidth=1.5).encode(
            x=alt.X("week_start:T", title=None, axis=alt.Axis(labelExpr=f"{months}[month(datum.value)]", tickCount="month",
                                                                  grid=False, domain=False, ticks=False)),
            x2="week_end:T",
            y=alt.Y("wd:O", title=None, sort=weekdays, axis=alt.Axis(domain=False, ticks=False)),
            color=alt.Color("visits:Q", title="визитов", scale=alt.Scale(range=["#EEF1FD", "#2536B8"]),
                            legend=alt.Legend(orient="bottom", gradientLength=160, titleOrient="left")),
            tooltip=[alt.Tooltip("date:T", title="День", format="%d.%m.%Y"), alt.Tooltip("visits:Q", title="Визитов"),
                     alt.Tooltip("revenue:Q", title="Выручка, ₽", format=",.0f")],
        )
        st.altair_chart(calendar.properties(height=210), width="stretch")
        busiest = daily.groupby("wd")["visits"].mean().reindex(weekdays)
        st.html(f'<p class="note">Самый загруженный день недели: <b>{busiest.idxmax()}</b>, '
                f'в среднем {busiest.max():.1f} визита. Пустые клетки: выходные и дни без приёма.</p>'.replace(".", ",", 1)
                if busiest.notna().any() else "")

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
