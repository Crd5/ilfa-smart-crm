from html import escape

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st
from sqlalchemy.orm import Session

from src import ui
from src.analytics import NO_RETURN, get_day_summary, get_ltv_by_first_category, revenue_concentration
from src.db.connection import get_engine
from src.personalization import display_service


def axis(values: pd.Series, title: str, ticks: list[float], label, log: bool = False, flip: bool = False):
    """Scale values to -1..1 and place tick labels at the same positions, so the axes read real numbers."""
    values = values.astype(float)
    move = np.log if log else (lambda v: v)
    low, high = move(values.min()), move(values.max())
    span = high - low or 1.0
    sign = -1 if flip else 1

    def place(v):
        return sign * ((move(v) - low) / span * 2 - 1)

    marks = [[round(float(place(t)), 4), label(t)] for t in ticks if values.min() <= t <= values.max()]
    return np.asarray(place(values)), {"title": title, "ticks": marks}


def days_label(value: float) -> str:
    return "0" if value == 0 else f"{value / 365:g} г.".replace(".", ",") if value >= 365 and value % 365 == 0 else f"{value:g}"


def short_money(value) -> str:
    value = float(value or 0)
    if abs(value) >= 1e6:
        return f"{value / 1e6:.1f} млн ₽".replace(".", ",")
    return f"{value / 1e3:.0f} тыс. ₽"


def money_label(value: float) -> str:
    return f"{value / 1e6:g} млн".replace(".", ",") if value >= 1e6 else f"{value / 1e3:g} тыс."


@st.cache_data(show_spinner=False, ttl="10m")
def day_summary(day) -> dict:
    with Session(get_engine()) as session:
        return get_day_summary(day, session=session)


@st.cache_data(show_spinner=False, ttl="10m")
def ltv_by_first(day) -> pd.DataFrame:
    with Session(get_engine()) as session:
        return get_ltv_by_first_category(day, session=session)


@st.cache_data(show_spinner=False, ttl="10m")
def concentration(day) -> tuple[pd.DataFrame, float]:
    return revenue_concentration(ui.segments(day)["monetary"])


WEEKDAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
WEEKDAY_NAMES = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
MONTHS_OF = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
             "ноября", "декабря"]
CELL = 15  # px: calendar cells are exactly square, like a GitHub contribution graph


def chosen_day(*events) -> str | None:
    """The day clicked last in the calendar."""
    keys = tuple((e.selection.get("day") or [{}])[0].get("key") if e else None for e in events)
    previous = st.session_state.get("clinic_cal_prev", (None,) * len(keys))
    if keys != previous:
        changed = [k for k, p in zip(keys, previous) if k != p]
        st.session_state["clinic_cal_day"] = changed[0] if changed else None
        st.session_state["clinic_cal_prev"] = keys
    return st.session_state.get("clinic_cal_day")


def day_panel(key: str) -> None:
    day = pd.Timestamp(key).date()
    info = day_summary(day)
    title = f"{WEEKDAY_NAMES[day.weekday()].capitalize()}, {day.day} {MONTHS_OF[day.month - 1]} {day.year}"
    if not info["visits"]:
        st.html(f'<div class="day-panel"><h4>{title}</h4><p class="note">В этот день приёма не было.</p></div>')
        return
    facts = [("визитов", ui.number(info["visits"])), ("пациентов", ui.number(info["patients"])),
             ("выручка", ui.money(info["revenue"])), ("средний чек", ui.money(info["average_check"]))]
    rows = "".join(f"<tr><td>{escape(display_service(r.service_name))}</td><td>{int(r.quantity)}</td>"
                   f"<td>{ui.money(r.revenue)}</td></tr>" for r in info["top_services"].head(5).itertuples())
    services = (f'<table class="plain"><thead><tr><th>Услуги дня</th><th>Раз</th><th>Выручка</th></tr></thead>'
                f"<tbody>{rows}</tbody></table>" if rows else '<p class="note">Визиты без услуг: консультации или отмены.</p>')
    st.html(f'<div class="day-panel"><h4>{title}</h4><dl>'
            + "".join(f"<div><dt>{label}</dt><dd>{value}</dd></div>" for label, value in facts)
            + f"</dl>{services}</div>")


@st.cache_data(show_spinner=False, ttl="10m")
def rfm_payload(day) -> dict:
    """Everything the 3D cloud needs; cached, so a rerun neither recomputes nor rebuilds the scene."""
    segments = ui.segments(day).merge(ui.patient_names(), on="patient_id", how="left")
    counts = segments["segment"].value_counts()
    monetary = segments["monetary"].astype(float)
    # Visits without services cost nothing; clipping at 1 000 ₽ keeps them from squashing the log scale.
    x, x_axis = axis(segments["recency_days"], "дней с последнего визита →", [0, 90, 180, 270, 365, 730, 1095, 1460], days_label)
    y, y_axis = axis(monetary.clip(lower=1000), "потрачено, ₽ ↑", [1e3, 3e3, 1e4, 3e4, 1e5, 3e5, 1e6, 3e6],
                     money_label, log=True)
    z, z_axis = axis(segments["frequency"], "визитов ↗", [1, 2, 3, 5, 10, 20, 50], lambda v: f"{v:g}", log=True, flip=True)
    jitter = (segments["patient_id"] * 2654435761 % 1000 / 1000 - 0.5) * 0.05  # spreads equal visit counts
    points = pd.DataFrame({
        "id": segments["patient_id"], "x": x.round(4), "y": y.round(4), "z": (z + jitter).round(4),
        "seg": segments["segment"], "name": segments["full_name"].fillna("Пациент"),
        "m": monetary.round(0), "f": segments["frequency"], "r": segments["recency_days"],
    })
    steps = [0, 3000, 10000, 30000, 100000, 300000, 1000000]
    return {
        "version": f"{day}:{len(points)}",
        "points": points.to_dict("records"),
        "colors": ui.SEGMENT_GLOW,
        "names": ui.SEGMENTS,
        "counts": {key: int(counts.get(key, 0)) for key in ui.SEGMENTS},
        "axes": {"x": x_axis, "y": y_axis, "z": z_axis},
        "steps": [s for s in steps if s < monetary.max()] or [0],
        "total": len(points),
    }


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
    {"anchor": "clinic-kpi", "pose": "wave", "text": "Каждая точка ниже: пациент. Наведите на точку, нажмите, откроется карточка."},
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
with st.container(key="card_clinic_rfm"):
    payload = rfm_payload(day)
    total = payload["total"]
    ui.panel_head("Пациенты: давно, часто, дорого",
                  f"{ui.number(total)} {ui.plural(total, 'пациент', 'пациента', 'пациентов')} на {day:%d.%m.%Y}")
    flat = st.toggle("Плоский вид", help="Обычный график на случай, если 3D не работает на проекторе.")
    if flat:
        segments = pd.DataFrame(payload["points"])
        pick = alt.selection_point(name="pick", fields=["id"], on="click")
        flat_data = segments.assign(label=segments["seg"].map(ui.SEGMENTS), m=segments["m"].clip(lower=1000))
        scatter = alt.Chart(flat_data).mark_circle(size=46, opacity=0.7, stroke="#FFFFFF", strokeWidth=0.6).encode(
            x=alt.X("r:Q", title="дней с последнего визита →"),
            y=alt.Y("m:Q", title="потратил, ₽ ↑", scale=alt.Scale(type="log", domain=[1000, flat_data["m"].max()]),
                    axis=alt.Axis(values=[1000, 10000, 100000, 1000000], labelExpr="datum.value >= 1e6 ? datum.value / 1e6 + ' млн' : datum.value / 1e3 + ' тыс.'")),
            color=alt.Color("label:N", title=None, legend=alt.Legend(orient="bottom", direction="horizontal"),
                            scale=alt.Scale(domain=list(ui.SEGMENTS.values()), range=list(ui.SEGMENT_COLORS.values()))),
            tooltip=[alt.Tooltip("name:N", title="Пациент"), alt.Tooltip("label:N", title="Сегмент"),
                     alt.Tooltip("m:Q", title="Потратил", format=",.0f"),
                     alt.Tooltip("f:Q", title="Визитов"), alt.Tooltip("r:Q", title="Дней назад")],
        ).add_params(pick)
        event = st.altair_chart(scatter.properties(height=520), width="stretch", on_select="rerun", key="flat")
        picked = event.selection.get("pick") if event else None
        if picked:
            ui.open_patient(picked[0]["id"])
    else:
        result = ui.scene("ilfa_rfm", "rfm3d.js", payload, key="rfm", height=620, on_pick=lambda: None)
        if result and result.pick:
            ui.open_patient(result.pick)
    st.html('<p class="note">Наведите на точку: линии покажут её давность и число визитов на осях. Фильтры сверху '
            'скрывают сегменты и пациентов с меньшей суммой. '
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
        }, key="bars", height=520)
        st.html('<p class="note">Галочки в легенде оставляют на сцене нужные направления, их можно сравнивать между собой.</p>')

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
        # Narrow charts (phones) keep only colour and tooltip: the percentages would run together.
        text = base.mark_text(fontSize=10).encode(
            text=alt.Text("share:Q", format=".0%"),
            opacity=alt.condition("width < 300", alt.value(0), alt.value(1)),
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
            key=days.dt.strftime("%Y-%m-%d"),
        )
        daily["week_end"] = daily["week_start"] + pd.Timedelta(days=7)
        daily["week"] = daily["week_start"].dt.strftime("%Y-%m-%d")
        daily["wd"] = daily["weekday"].map(dict(enumerate(WEEKDAYS)))
        months = str(ui.MONTHS).replace("'", '"')
        shade = alt.Scale(range=["#EEF1FD", "#2536B8"])
        tooltip = [alt.Tooltip("date:T", title="День", format="%d.%m.%Y"), alt.Tooltip("visits:Q", title="Визитов"),
                   alt.Tooltip("revenue:Q", title="Выручка, ₽", format=",.0f")]

        def cells(pick):
            # The clicked day gets a dark outline; the panel below the calendar shows it.
            return alt.Chart(daily).mark_rect(cornerRadius=2, cursor="pointer").encode(
                stroke=alt.condition(pick, alt.value("#10162B"), alt.value("#FFFFFF")),
                strokeWidth=alt.condition(pick, alt.value(2), alt.value(2)),
                tooltip=tooltip,
            ).add_params(pick)

        # GitHub-style: weeks as columns, small fixed squares; narrow screens scroll the calendar sideways.
        pick = alt.selection_point(name="day", fields=["key"], on="click", empty=False)
        parse = "timeParse(datum.value, '%Y-%m-%d')"
        calendar = cells(pick).encode(
            x=alt.X("week:O", title=None, sort="ascending",
                    axis=alt.Axis(orient="top", labelAngle=0, domain=False, ticks=False, labelAlign="left",
                                  labelExpr=f"date({parse}) <= 7 ? {months}[month({parse})] : ''")),
            y=alt.Y("wd:O", title=None, sort=WEEKDAYS, axis=alt.Axis(domain=False, ticks=False)),
            color=alt.Color("visits:Q", title="визитов", scale=shade,
                            legend=alt.Legend(orient="bottom", gradientLength=120, titleOrient="left")),
        ).properties(width=alt.Step(CELL), height=alt.Step(CELL))
        with st.container(key="cal_scroll"):
            event = st.altair_chart(calendar, width="content", on_select="rerun", key="cal_w")
        st.html("""<style>
            .st-key-cal_scroll { overflow-x: auto; overflow-y: hidden; }
            .day-panel { border-top: 1px solid var(--line); padding-top: .9rem; }
            .day-panel h4 { margin: 0 0 .6rem; font-size: 1rem; font-weight: 620; color: var(--ink); }
            .day-panel dl { display: flex; flex-wrap: wrap; gap: .5rem 2rem; margin: 0 0 .8rem; padding: 0; }
            .day-panel dl > div { margin: 0; padding: 0; }
            .day-panel dt { color: var(--ink-3); font-size: .8rem; }
            .day-panel dd { margin: 0; font-size: 1.2rem; font-weight: 650; color: var(--ink); font-feature-settings: "tnum" 1; }
            </style>""")
        picked = chosen_day(event)
        if picked:
            day_panel(picked)
        else:
            busiest = daily.groupby("wd")["visits"].mean().reindex(WEEKDAYS)
            st.html('<p class="note">Нажмите на день, чтобы увидеть его визиты, выручку и услуги. '
                    f'Самый загруженный день недели: <b>{busiest.idxmax()}</b>, в среднем '
                    + f'{busiest.max():.1f}'.replace(".", ",") + ' визита. Пустые клетки: дни без приёма.</p>')

# Patient economics: lifetime value by entry point and how concentrated revenue is.
ui.anchor("clinic-economics")
ltv_box, pareto_box = st.columns([1.15, 1], gap="medium")
with ltv_box, st.container(key="card_clinic_ltv"):
    ui.panel_head("LTV пациента", "выручка на пациента за всю историю · пациентов в группе")
    by = st.segmented_control("Группировка", ["Первый визит", "Сегмент"], default="Первый визит",
                                  label_visibility="collapsed")
    if by == "Сегмент":
        seg = ui.segments(day).assign(monetary=lambda f: f["monetary"].astype(float))
        ltv = (seg.groupby("segment").agg(patients=("patient_id", "count"), ltv=("monetary", "mean")).reset_index()
               .assign(category=lambda f: f["segment"].map(ui.SEGMENTS)).sort_values("ltv", ascending=False))
        colors = alt.Color("segment:N", legend=None, scale=alt.Scale(domain=list(ui.SEGMENT_COLORS),
                                                                     range=list(ui.SEGMENT_COLORS.values())))
    else:
        ltv = ltv_by_first(day)
        ltv = ltv[ltv["patients"] >= 10]  # tiny groups give noisy averages
        colors = alt.value("#3346D3")
    if ltv.empty:
        ui.mascot_status("think", "Для LTV пока мало визитов.")
    else:
        ltv = ltv.assign(text=[f"{short_money(v)} · {ui.number(n)}" for v, n in zip(ltv["ltv"], ltv["patients"])])
        base = alt.Chart(ltv).encode(y=alt.Y("category:N", title=None, sort=None, axis=alt.Axis(domain=False, ticks=False, labelLimit=130)),
                                     x=alt.X("ltv:Q", title=None, axis=None, scale=alt.Scale(domainMax=float(ltv["ltv"].max()) * 2.2)))
        bars = base.mark_bar(cornerRadiusEnd=3, height={"band": 0.66}).encode(
            color=colors, tooltip=[alt.Tooltip("category:N", title="Группа"), alt.Tooltip("patients:Q", title="Пациентов"),
                                   alt.Tooltip("ltv:Q", title="LTV, ₽", format=",.0f")])
        labels = base.mark_text(align="left", dx=5, fontSize=11.5, color="#48526E").encode(text="text:N")
        st.altair_chart((bars + labels).properties(height=34 * len(ltv) + 10), width="stretch")
        # Compare the richest group with the most common one: that is where most patients come in.
        top, low = ltv.iloc[0], ltv.loc[ltv["patients"].idxmax()]
        ratio = top["ltv"] / low["ltv"] if low["ltv"] else 0
        group = "сегмента" if by == "Сегмент" else "с первым визитом в направлении"
        st.html(f'<p class="note">Пациенты {group} <b>{top["category"]}</b> приносят в среднем {ui.money(top["ltv"])}, '
                f'это в <b>{ratio:.1f}</b>'.replace(".", ",", 1) + f' раза больше, чем самой многочисленной группы <b>{low["category"]}</b> '
                f'({ui.number(low["patients"])} пац., {ui.money(low["ltv"])}).</p>' if ratio > 1 else "")

with pareto_box, st.container(key="card_clinic_pareto"):
    ui.panel_head("Концентрация выручки", "доля выручки от доли пациентов, по убыванию трат")
    curve, top80 = concentration(day)
    if top80:
        step = max(1, len(curve) // 200)
        thin = pd.concat([curve.iloc[::step], curve.iloc[[-1]]]).drop_duplicates()
        area = alt.Chart(thin).mark_area(line={"color": "#3346D3", "strokeWidth": 2}, color="#3346D3", opacity=0.14).encode(
            x=alt.X("patient_share:Q", title="доля пациентов", axis=alt.Axis(format="%", tickCount=5)),
            y=alt.Y("revenue_share:Q", title="доля выручки", axis=alt.Axis(format="%", tickCount=5)),
            tooltip=[alt.Tooltip("patient_share:Q", title="Пациентов", format=".0%"),
                     alt.Tooltip("revenue_share:Q", title="Выручки", format=".0%")])
        mark = pd.DataFrame({"x": [top80], "y": [0.8]})
        rules = (alt.Chart(mark).mark_rule(color="#D9534F", strokeDash=[4, 3]).encode(x="x:Q")
                 + alt.Chart(mark).mark_rule(color="#D9534F", strokeDash=[4, 3]).encode(y="y:Q")
                 + alt.Chart(mark).mark_point(color="#D9534F", filled=True, size=70).encode(x="x:Q", y="y:Q")
                 + alt.Chart(mark).mark_text(align="left", dx=8, dy=14, color="#10162B", fontWeight=600).encode(
                     x="x:Q", y="y:Q", text=alt.value(f"{top80:.0%} пациентов → 80% выручки")))
        st.altair_chart((area + rules).properties(height=260), width="stretch")
        st.html(f'<p class="note"><b>{top80:.0%}</b> пациентов дают 80% выручки. Удержать их дешевле, '
                'чем найти новых: это первые в списке звонков.</p>')
    else:
        ui.mascot_status("think", "За период нет выручки.")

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
        f"<tr><td>{display_service(row.service_name)}</td><td>{int(row.quantity)}</td>"
        f'<td><span class="full">{ui.money(row.revenue)}</span><span class="short">{short_money(row.revenue)}</span></td></tr>'
        for row in data["top_services"].itertuples()
    )
    # Phones show sums in тыс./млн so the revenue column always fits.
    st.html("""<style>.st-key-card_clinic_services .short { display: none; }
        @media (max-width: 700px) { .st-key-card_clinic_services .full { display: none; }
          .st-key-card_clinic_services .short { display: inline; } }</style>""")
    st.html(f"""<table class="plain"><thead><tr><th>Услуга</th><th>Раз</th><th>Выручка</th></tr></thead>
        <tbody>{rows}</tbody></table>""")
