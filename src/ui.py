"""Shared pieces of the Streamlit interface: shell, labels, formatting, cached data and component mounts.
Styles live in static/style.css (page) and static/<component>.css (components)."""

import functools
import os
import threading
from datetime import date, datetime
from html import escape
from urllib.parse import quote
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.analytics import (NO_RETURN, get_cohorts, get_daily_visits, get_dashboard, get_month_direction,
                           get_segments, get_treatment_flows)
from src.calls import CALL_COLUMNS, PATIENT_CALL_COLUMNS
from src.db.connection import get_engine
from src.db.models import ImportRun, Visit
from src.patients import get_patient_history, search_patients
from src.patients import patient_names as display_names
from src.personalization import RULE_LABELS, TONES, get_offers, load_history

STATIC = Path(__file__).resolve().parents[1] / "static"
ARCHIVE_END = date(2026, 9, 30)

SEGMENTS = {
    "high_value": "Дорогое лечение",
    "regular": "Регулярные",
    "one_time": "Пришли один раз",
    "inactive": "Давно не были",
}
SEGMENT_HINTS = {
    "high_value": "Потратили больше, чем 75% пациентов",
    "regular": "Два визита и больше, были недавно",
    "one_time": "Один визит, ещё не пропали",
    "inactive": "Не приходили 180 дней и дольше",
}
SEGMENT_COLORS = {"high_value": "#3346D3", "regular": "#1F9C83", "one_time": "#D98E1F", "inactive": "#D9534F"}
# Brighter twins for the dark 3D stage, where points glow.
SEGMENT_GLOW = {"high_value": "#7C8CFF", "regular": "#34E0BC", "one_time": "#FFB84D", "inactive": "#FF6F6A"}
# Chart theme. Views take colors from here instead of hex literals; the Altair theme "ilfa" below sets the defaults
# (single-color marks are cobalt, quantitative color uses RAMP, legends sit under the chart).
COLORS = {"cobalt": "#3346D3", "cobalt_ink": "#2536B8", "cobalt_soft": "#C5CDF3", "ink": "#10162B", "ink_2": "#48526E",
          "ink_3": "#69728C", "line": "#D5DBE6", "grid": "#EDF0F5", "ok": "#138A6E", "warn": "#B76E00", "bad": "#C8403D"}
RAMP = ["#EEF1FD", "#2536B8"]  # sequential: zero to the maximum
# Vega labelExpr for ruble axes and legends: 185000 -> "185 000 ₽".
RUB_LABEL = "replace(format(datum.value, ',.0f'), /,/g, ' ') + ' ₽'"
SERIES = ["#3346D3", "#1F9C83", "#D98E1F", "#D9534F", "#7A5AD8", "#2F8FD8", "#8A93A8"]
SERIES_GLOW = ["#7C8CFF", "#34E0BC", "#FFB84D", "#FF6F6A", "#B19BFF", "#5CC2FF", "#AEB6CC"]
RULES = RULE_LABELS
RULE_COLORS = {"stage_review": "#3346D3", "unfinished": "#D9534F", "implant_hygiene": "#1F9C83",
               "treatment_control": "#7A5AD8", "kids_checkup": "#D98E1F", "hygiene_only": "#2F8FD8",
               "hygiene_recall": "#2F8FD8", "one_visit": "#69728C", "inactive": "#8A93A8"}
TONE_LABELS = TONES
MONTHS = ["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]

PAGES = {
    "views/today.py": ("Сегодня", ":material/call:"),
    "views/clinic.py": ("Клиника", ":material/monitoring:"),
    "views/patient.py": ("Пациент", ":material/person:"),
    "views/campaign.py": ("Рассылка", ":material/campaign:"),
    "views/import_report.py": ("Импорт", ":material/upload_file:"),
    "views/about.py": ("О проекте", ":material/info:"),
}
# Role: name, start screen, screens in the menu, what the role is for. Other screens are not registered at all.
ROLES = {
    "demo": ("Демо", "views/today.py", list(PAGES), "Все экраны, чтобы пройти сценарий целиком"),
    "admin": ("Администратор", "views/today.py", ["views/today.py", "views/patient.py", "views/about.py"],
              "Звонки и карточка пациента"),
    "marketer": ("Маркетолог", "views/campaign.py",
                 ["views/campaign.py", "views/clinic.py", "views/patient.py", "views/about.py"],
                 "Рассылки, сегменты и карточка пациента"),
    "chief": ("Главврач", "views/clinic.py",
              ["views/clinic.py", "views/patient.py", "views/import_report.py", "views/about.py"],
              "Аналитика клиники, пациенты и отчёт об импорте"),
}
CACHE = {"show_spinner": False, "ttl": "12h", "max_entries": 16}  # Restart the app after a CLI import to refresh cached data.


@functools.cache
def _css(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


def setup() -> None:
    st.html(f"<style>{_css('style.css')}</style>")
    alt.theme.enable("ilfa")
    motion = st.components.v2.component("ilfa_motion", html="", js=_css("motion.js"))
    motion(key="motion")


@alt.theme.register("ilfa", enable=False)
def _altair_theme():
    axis = {"labelColor": COLORS["ink_2"], "titleColor": COLORS["ink_3"], "labelFont": "Onest", "titleFont": "Onest",
            "labelFontSize": 12, "titleFontSize": 12, "titleFontWeight": 500, "domainColor": COLORS["line"],
            "tickColor": COLORS["line"], "gridColor": COLORS["grid"]}
    return alt.theme.ThemeConfig({"config": {
        "background": "transparent",
        "font": "Onest",
        "view": {"stroke": None},
        "axis": axis,
        "axisX": {"grid": False},
        "legend": {"labelFont": "Onest", "titleFont": "Onest", "labelColor": COLORS["ink"], "titleColor": COLORS["ink_3"],
                   "labelFontSize": 12, "titleFontSize": 12, "titleFontWeight": 500, "orient": "bottom"},
        "mark": {"color": COLORS["cobalt"]},
        "bar": {"cornerRadiusTopLeft": 3, "cornerRadiusTopRight": 3},
        "circle": {"stroke": "#FFFFFF", "strokeWidth": 1},
        "range": {"category": SERIES, "ramp": RAMP, "heatmap": RAMP},
    }})


def skeleton(height: int):
    """A grey placeholder of the block's height while its data loads; fill it with `with slot.container():`."""
    slot = st.empty()
    slot.html(f'<div class="skeleton" style="height:{height}px" aria-busy="true" aria-label="Загрузка"></div>')
    return slot


# Shell

def role() -> str:
    """The role lives in the session and in the address (?role=...), so a reload or a shared link keeps it."""
    if "role" not in st.session_state:
        key = st.query_params.get("role", "demo")
        st.session_state["role"] = key if key in ROLES else "demo"
    return st.session_state["role"]


def keep_role_in_url() -> None:
    if role() == "demo":
        st.query_params.pop("role", None)
    elif st.query_params.get("role") != role():
        st.query_params["role"] = role()


def topbar() -> None:
    """Right side of the top bar: one control that shows the role and the analysis date and opens the settings."""
    name, _, pages, _ = ROLES[role()]
    with st.container(key="topbar"):
        with st.popover(f"**{name}** *· {as_of():%d.%m.%Y}*", icon=":material/badge:"):
            st.radio("Роль", list(ROLES), index=list(ROLES).index(role()), key="role_input",
                     format_func=lambda key: ROLES[key][0], captions=[ROLES[key][3] for key in ROLES],
                     on_change=_switch_role)
            st.caption("В меню только экраны роли, смена роли открывает её стартовый экран.")
            # A separate widget key keeps the chosen date when the user switches pages.
            st.session_state.setdefault("as_of_input", as_of())
            st.date_input("Дата анализа", key="as_of_input", format="DD.MM.YYYY",
                          on_change=lambda: st.session_state.update(as_of=st.session_state.as_of_input))
            st.caption("Архив до 30.09.2026. Дата позже покажет, кому пора напомнить о визите.")
            if "views/today.py" in pages and os.environ.get("ILFA_DEMO_ALLOW_RESET") == "1":
                if st.button("Удалить результаты звонков", icon=":material/restart_alt:", width="stretch",
                             help="Очистить историю звонков текущей сессии и пройти сценарий заново."):
                    removed = reset_demo()
                    for key in [key for key in st.session_state if str(key).startswith("call_")]:
                        del st.session_state[key]
                    st.toast(f"Удалено результатов: {removed}.", icon=":material/check:")


def _switch_role() -> None:
    st.session_state["role"] = st.session_state.role_input
    st.session_state["go_home"] = True


def as_of() -> date:
    return st.session_state.get("as_of", ARCHIVE_END)


def header(title: str, question: str) -> None:
    st.html(f'<div class="page-head"><div><h1>{escape(title)}</h1><p>{escape(question)}</p></div>'
            f'<div class="as-of">Данные на <b>{as_of():%d.%m.%Y}</b></div></div>')


# Formatting

def money(value, short: bool = False) -> str:
    value = float(value or 0)
    if short and abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.1f} млн ₽".replace(".", ",")
    return f"{value:,.0f}".replace(",", " ") + " ₽"


def number(value) -> str:
    return f"{int(value):,}".replace(",", " ")


def plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def local_time(moment):
    """A saved timestamp (datetime or pandas Timestamp, timezone aware) in the server's local zone."""
    if hasattr(moment, "to_pydatetime"):
        moment = moment.to_pydatetime()
    return moment.astimezone()


def month_label(day) -> str:
    return f"{MONTHS[day.month - 1]} {day:%y}"


def trend(monthly: pd.DataFrame, column: str) -> dict:
    """Sparkline values and the change of the last month against the one before, for kpis()."""
    values = [float(v) for v in monthly.sort_values("month")[column].fillna(0)]
    delta = (values[-1] / values[-2] - 1) if len(values) > 1 and values[-2] else None
    return {"spark": values, "delta": delta}


# Small HTML pieces

def _spark(values: list[float], color: str = "#3346D3") -> str:
    """A tiny SVG line drawn as a CSS background image."""
    if len(values) < 2:
        return ""
    low, high = min(values), max(values)
    span = (high - low) or 1
    step = 200 / (len(values) - 1)
    points = " ".join(f"{i * step:.1f},{30 - (v - low) / span * 26:.1f}" for i, v in enumerate(values))
    last_x, last_y = points.split(" ")[-1].split(",")
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-3 -3 206 38">'
           f'<polygon points="0,34 {points} 200,34" fill="{color}" fill-opacity=".09"/>'
           f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round"/>'
           f'<circle cx="{last_x}" cy="{last_y}" r="3.2" fill="{color}"/></svg>')
    return f'<i class="spark" aria-hidden="true" style="background-image:url(&quot;data:image/svg+xml;utf8,{quote(svg)}&quot;)"></i>'


def kpis(items: list[dict]) -> None:
    """KPI strip in one panel. Item keys: value, label, hint, color, spark (list of numbers), delta (fraction)."""
    cells = []
    for item in items:
        tip = f' data-hint="{escape(item["hint"])}" tabindex="0"' if item.get("hint") else ""
        style = f' style="color:{item["color"]}"' if item.get("color") else ""
        delta = ""
        if item.get("delta") is not None:
            sign = "up" if item["delta"] >= 0 else "down"
            delta = f'<em class="delta {sign}">{"+" if item["delta"] >= 0 else "−"}{abs(item["delta"]):.0%}</em>'
        spark = _spark(item["spark"], item.get("color", "#3346D3")) if item.get("spark") else ""
        cells.append(f'<div class="kpi"{tip}><b{style}>{escape(item["value"])}</b>'
                     f'<span>{escape(item["label"])}{delta}</span>{spark}</div>')
    st.html(f'<div class="kpis" style="--n:{len(items)}">{"".join(cells)}</div>')


def mascot_status(pose: str, title: str, detail: str = "") -> None:
    """Empty state or confirmation with a short next step. The only place the mascot appears inside content."""
    description = f"<p>{escape(detail)}</p>" if detail else ""
    st.html(f"""<div class="mascot" role="status">
        <img src="app/static/mascot-{pose}.png" alt="" width="72">
        <div><strong>{escape(title)}</strong>{description}</div></div>""")


def chip(text: str, color: str, solid: bool = False) -> str:
    style = f"background:{color}" if solid else f"color:{color};background:{color}14"
    return f'<span class="chip{" solid" if solid else ""}" style="{style}">{escape(text)}</span>'


def panel_head(title: str, aside: str = "") -> None:
    st.html(f'<div class="panel-head"><h3>{escape(title)}</h3><span>{escape(aside)}</span></div>')


def anchor(name: str) -> None:
    st.html(f'<span id="sec-{name}"></span>')


# Cached data. The cache is cleared after a new import.

@st.cache_data(**CACHE)
def archive_range() -> tuple[date, date] | None:
    with Session(get_engine()) as session:
        first, last = session.execute(select(func.min(Visit.visit_date), func.max(Visit.visit_date))).one()
    return (first, last) if first else None


@st.cache_data(**CACHE)
def dashboard(start: date, end: date) -> dict:
    with Session(get_engine()) as session:
        return get_dashboard(start, end, session=session)


@st.cache_data(**CACHE)
def segments(day: date) -> pd.DataFrame:
    with Session(get_engine()) as session:
        return get_segments(day, session=session)


@st.cache_data(**CACHE)
def offers(day: date) -> pd.DataFrame:
    with Session(get_engine()) as session:
        return get_offers(day, session=session)


@st.cache_data(**CACHE)
def history(day: date) -> pd.DataFrame:
    with Session(get_engine()) as session:
        return load_history(day, session=session)


@st.cache_data(**CACHE)
def patient_names() -> pd.DataFrame:
    with Session(get_engine()) as session:
        return display_names(session=session)


@st.cache_data(**CACHE)
def month_direction(start: date, end: date) -> pd.DataFrame:
    with Session(get_engine()) as session:
        return get_month_direction(start, end, session=session)


@st.cache_data(**CACHE)
def cohorts(day: date) -> pd.DataFrame:
    with Session(get_engine()) as session:
        return get_cohorts(day, session=session)


@st.cache_data(**CACHE)
def treatment_flows(day: date) -> pd.DataFrame:
    with Session(get_engine()) as session:
        return get_treatment_flows(day, session=session)


@st.cache_data(**CACHE)
def daily_visits(start: date, end: date) -> pd.DataFrame:
    with Session(get_engine()) as session:
        return get_daily_visits(start, end, session=session)


@st.cache_resource(show_spinner=False)
def warm_up() -> threading.Thread:
    """Once per server: compute the shared heavy tables in the background, so the first visitor
    who opens another screen does not wait for them. Values land in the same st.cache_data entries."""
    def work():
        try:
            day = ARCHIVE_END
            first, last = archive_range() or (day, day)
            end = max(first, min(day, last))
            for job in (lambda: offers(day), lambda: segments(day), lambda: dashboard(first, end),
                        lambda: history(end), lambda: history(day), patient_names, lambda: month_direction(first, end),
                        lambda: cohorts(end), lambda: treatment_flows(end), lambda: daily_visits(first, end)):
                job()
        except Exception:  # a cold page computes the same values itself
            pass
    thread = threading.Thread(target=work, name="ilfa-warm-up", daemon=True)
    thread.start()
    return thread


# Keep the demo history inside one Streamlit session, across pages and role changes.

def calls_state() -> pd.DataFrame:
    calls = pd.DataFrame(st.session_state.get("demo_calls", []), columns=CALL_COLUMNS)
    return calls.drop_duplicates("patient_id", keep="last")


def calls_today() -> tuple[int, int]:
    today = date.today()
    current_role = ROLES[role()][0]
    calls = [call for call in st.session_state.get("demo_calls", [])
             if call["called_at"].date() == today and call["role"] == current_role]
    return len(calls), sum(call["outcome"] == "Записался" for call in calls)


def calls_of(patient_id: int) -> pd.DataFrame:
    calls = [call for call in reversed(st.session_state.get("demo_calls", []))
             if call["patient_id"] == patient_id]
    return pd.DataFrame(calls, columns=PATIENT_CALL_COLUMNS)


def store_call(patient_id: int, outcome: str, message: str | None = None) -> datetime:
    now = datetime.now().astimezone()
    st.session_state.setdefault("demo_calls", []).append({
        "patient_id": int(patient_id),
        "outcome": outcome,
        "role": ROLES[role()][0],
        "message": message,
        "called_at": now,
    })
    return now


def reset_demo() -> int:
    return len(st.session_state.pop("demo_calls", []))


def patient_card(patient_id: int) -> dict | None:
    with Session(get_engine()) as session:
        return get_patient_history(patient_id, session=session)


def find_patients(query: str) -> pd.DataFrame:
    with Session(get_engine()) as session:
        return search_patients(query, session=session)


def import_runs() -> list[ImportRun]:
    with Session(get_engine(), expire_on_commit=False) as session:
        return session.scalars(select(ImportRun).order_by(ImportRun.id.desc())).all()


def open_patient(patient_id: int, source: str | None = None) -> None:
    """source: a short note on the patient screen about where the card was opened from."""
    st.session_state["patient_id"] = int(patient_id)
    st.session_state["patient_source"] = source
    st.switch_page("views/patient.py")


# Components

def hero(total: float, decimals: int, unit: str, label: str, caption: str, rows: list, image: str) -> None:
    """rows: [kind, count, formatted sum, numeric sum, color]."""
    component = st.components.v2.component(
        "ilfa_hero", html='<div class="hero"></div>', css=_css("hero.css"), js=_css("hero.js"),
    )
    component(data={"total": total, "decimals": decimals, "unit": unit, "label": label, "caption": caption,
                    "rows": rows, "image": image}, key="hero")


def companion(steps: list[dict], faq: list[tuple[str, str]] | None = None) -> None:
    """Steps: {"anchor": name from anchor(), "pose": mascot pose, "text": hint}. The first one is the default.
    faq: preset (question, answer) pairs shown as chips when the mascot is clicked."""
    component = st.components.v2.component(
        "ilfa_companion", html='<div class="companion"></div>', css=_css("companion.css"), js=_css("companion.js"),
    )
    component(data={"steps": steps, "faq": faq or []}, key="companion")


def scene(name: str, script: str, data: dict, key: str, height: int, on_pick=None):
    """Mount a three.js scene written as a CCv2 component (static/<script>)."""
    component = st.components.v2.component(
        name,
        html=f'<div class="scene" style="height:{height}px"></div>',
        css=_css("scene.css"),
        js=_css(script),
    )
    kwargs = {"on_pick_change": on_pick} if on_pick else {}
    return component(data=data, key=key, **kwargs)
