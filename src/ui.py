"""Shared pieces of the Streamlit interface: styles, labels, formatting and cached data."""

from datetime import date
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.analytics import get_dashboard, get_segments
from src.db.connection import get_engine
from src.db.models import ImportRun, Visit
from src.patients import get_patient_history, search_patients
from src.personalization import TONES, get_offers, load_history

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
SEGMENT_COLORS = {"high_value": "#3346D3", "regular": "#2E9C7E", "one_time": "#D99A26", "inactive": "#D63B63"}
PINK, PINK_SOFT, MINT, MINT_SOFT = "#D63B63", "#F7D9E1", "#2E9C7E", "#D7F0E7"
RULES = {
    "stage_review": "Открытый этап лечения",
    "unfinished": "Лечение не завершено",
    "implant_hygiene": "Гигиена после импланта",
    "hygiene_only": "Только гигиена",
    "inactive": "Давно не были",
}
TONE_LABELS = TONES

CSS = """
<style>
html, body, [class*="st-"] { font-feature-settings: "tnum" 1, "cv11" 1; }
::selection { background: #D63B63; color: #FAF6EE; }
* { scrollbar-color: #CFC8BC transparent; }
:focus-visible { outline: 2px solid #D63B63; outline-offset: 2px; }
.block-container { padding-top: 4.6rem; max-width: 1240px; }
h1, h2, h3 { letter-spacing: -0.02em; text-wrap: balance; }
h1 { font-weight: 650 !important; }
p, li { text-wrap: pretty; }

.page-rule { border: 0; border-top: 1px solid #E6DFD3; margin: .2rem 0 1.4rem; }
.page-head h1 { font-size: 2.1rem; line-height: 1.1; margin: 0; padding: 0; }
.page-head p { margin: .45rem 0 0; color: #5D6168; font-size: 1.02rem; max-width: 62ch; }

.lead-number { font-size: 4.6rem; font-weight: 650; letter-spacing: -0.035em; line-height: .95; margin: .2rem 0 .8rem; }
.lead-number small { font-size: 2rem; font-weight: 500; letter-spacing: -0.02em; color: #5D6168; }
.lead-text { font-size: 1.12rem; line-height: 1.55; max-width: 48ch; color: #33383E; }
.muted { color: #5D6168; }
.note { color: #5D6168; font-size: .9rem; line-height: 1.5; max-width: 70ch; }

.chip { display: inline-block; padding: .14rem .55rem; border-radius: 999px; font-size: .8rem;
  font-weight: 550; border: 1px solid currentColor; white-space: nowrap; }
.chip.solid { color: #FAF6EE !important; border: none; }

.facts { display: grid; grid-template-columns: repeat(4, 1fr); border-top: 1px solid #E6DFD3;
  border-bottom: 1px solid #E6DFD3; margin: 1.6rem 0; }
.facts div { padding: 1rem 1.2rem 1.1rem 0; }
.facts div + div { padding-left: 1.2rem; border-left: 1px solid #E6DFD3; }
.facts b { display: block; font-size: 1.65rem; font-weight: 620; letter-spacing: -0.02em; }
.facts span { color: #5D6168; font-size: .88rem; }

.call.head { padding: .2rem 0; color: #5D6168; font-size: .82rem; border-bottom: 1px solid #E6DFD3; }
.call { display: grid; grid-template-columns: 2rem 1.7fr 2.3fr 7.5rem; gap: 1rem; align-items: baseline;
  padding: .85rem 0; border-bottom: 1px solid #E6DFD3; }
.call .n { color: #9A9387; font-size: .9rem; }
.call .who b { font-weight: 600; white-space: nowrap; }
.call .who span, .call .why span { display: block; color: #5D6168; font-size: .85rem; margin-top: .15rem; }
.call .sum { text-align: right; font-weight: 600; }
.call .sum span { display: block; color: #5D6168; font-weight: 400; font-size: .8rem; }

.message { background: #FFFFFF; border: 1px solid #E6DFD3; border-radius: 14px; padding: 1.1rem 1.25rem;
  font-size: 1.02rem; line-height: 1.6; box-shadow: 0 6px 18px -12px rgba(31, 35, 40, .25); }
.formula { font-size: .95rem; color: #33383E; border-top: 1px solid #E6DFD3; padding-top: .8rem; }

.st-key-hero { background: #F7D9E1; border-radius: 22px; padding: 2.2rem 2.4rem 1.6rem; }
.st-key-hero .kinds td { border-top-color: rgba(214, 59, 99, .22); }
.mascot { display: flex; align-items: flex-end; gap: .9rem; margin: .4rem 0 1rem; }
.mascot img { flex: none; filter: drop-shadow(0 10px 14px rgba(60, 40, 30, .12)); }
.bubble { position: relative; background: #FFFFFF; border: 1px solid #E6DFD3; border-radius: 16px 16px 16px 4px;
  padding: .8rem 1rem; max-width: 46ch; font-size: .98rem; line-height: 1.5; margin-bottom: 1.6rem;
  box-shadow: 0 8px 20px -14px rgba(29, 31, 36, .35); }
.bubble b { display: block; font-size: .78rem; font-weight: 600; color: #D63B63; margin-bottom: .15rem; }

div[data-testid="stMetricValue"] { font-weight: 620; letter-spacing: -0.02em; }
[data-testid="stHeader"] { background: transparent; }
@media (max-width: 900px) {
  .facts { grid-template-columns: repeat(2, 1fr); }
  .call { grid-template-columns: 1fr; gap: .2rem; }
  .call .sum { text-align: left; }
  .lead-number { font-size: 3.2rem; }
}
</style>
"""


def setup() -> None:
    st.html(CSS)
    alt.theme.enable("ilfa")


@alt.theme.register("ilfa", enable=False)
def _altair_theme():
    axis = {"labelColor": "#5D6168", "titleColor": "#5D6168", "labelFont": "Onest", "titleFont": "Onest",
            "labelFontSize": 12, "titleFontSize": 12, "titleFontWeight": 500, "domainColor": "#CFC8BC",
            "tickColor": "#CFC8BC", "gridColor": "#ECE7DF"}
    return alt.theme.ThemeConfig({"config": {
        "background": "transparent",
        "font": "Onest",
        "view": {"stroke": None},
        "axis": axis,
        "axisX": {"grid": False},
        "legend": {"labelFont": "Onest", "titleFont": "Onest", "labelColor": "#33383E", "titleColor": "#5D6168"},
        "range": {"category": list(SEGMENT_COLORS.values()) + ["#5D6168"]},
    }})


def as_of() -> date:
    return st.session_state.get("as_of", ARCHIVE_END)


def header(title: str, question: str) -> None:
    text, date_box = st.columns([5, 1], vertical_alignment="bottom")
    text.html(f'<div class="page-head"><h1>{title}</h1><p>{question}</p></div>')
    with date_box.popover(f"на {as_of():%d.%m.%Y}", width="stretch"):
        # A separate widget key keeps the chosen date when the user switches pages.
        st.date_input("Дата анализа", value=as_of(), key="as_of_input", format="DD.MM.YYYY",
                      on_change=lambda: st.session_state.update(as_of=st.session_state.as_of_input))
        st.caption("Архив заканчивается 30.09.2026. Дата позже покажет, кому пора напомнить о визите.")
    st.html('<hr class="page-rule">')


def money(value, short: bool = False) -> str:
    value = float(value or 0)
    if short and abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.1f} млн ₽".replace(".", ",")
    return f"{value:,.0f} ₽".replace(",", " ")


def number(value) -> str:
    return f"{int(value):,}".replace(",", " ")


def plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def mascot(pose: str, text: str, size: int = 132) -> None:
    """Molar Molyarovich, the clinic's assistant: a short hint next to the task it is about."""
    st.html(f"""<div class="mascot"><img src="/app/static/mascot-{pose}.png" alt="" width="{size}">
        <div class="bubble"><b>Моляр Молярович</b>{text}</div></div>""")


def chip(text: str, color: str, solid: bool = False) -> str:
    style = f"background:{color}" if solid else f"color:{color}"
    return f'<span class="chip{" solid" if solid else ""}" style="{style}">{text}</span>'


# Cached data. The cache is cleared after a new import.

@st.cache_data(show_spinner=False)
def archive_range() -> tuple[date, date] | None:
    with Session(get_engine()) as session:
        first, last = session.execute(select(func.min(Visit.visit_date), func.max(Visit.visit_date))).one()
    return (first, last) if first else None


@st.cache_data(show_spinner=False)
def dashboard(start: date, end: date) -> dict:
    with Session(get_engine()) as session:
        return get_dashboard(start, end, session=session)


@st.cache_data(show_spinner=False)
def segments(day: date) -> pd.DataFrame:
    with Session(get_engine()) as session:
        return get_segments(day, session=session)


@st.cache_data(show_spinner=False)
def offers(day: date) -> pd.DataFrame:
    with Session(get_engine()) as session:
        result = get_offers(day, session=session)
    return result.merge(patient_names(), on="patient_id", how="left")


@st.cache_data(show_spinner=False)
def history(day: date) -> pd.DataFrame:
    with Session(get_engine()) as session:
        return load_history(day, session=session)


@st.cache_data(show_spinner=False)
def patient_names() -> pd.DataFrame:
    from src.db.models import Patient

    with Session(get_engine()) as session:
        return pd.DataFrame(session.execute(select(Patient.id, Patient.full_name)).all(),
                            columns=["patient_id", "full_name"])


def patient_card(patient_id: int) -> dict | None:
    with Session(get_engine()) as session:
        return get_patient_history(patient_id, session=session)


def find_patients(query: str) -> pd.DataFrame:
    with Session(get_engine()) as session:
        return search_patients(query, session=session)


def import_runs() -> list[ImportRun]:
    with Session(get_engine(), expire_on_commit=False) as session:
        return session.scalars(select(ImportRun).order_by(ImportRun.id.desc())).all()


def open_patient(patient_id: int) -> None:
    st.session_state["patient_id"] = int(patient_id)
    st.switch_page("pages/patient.py")


SCENE_CSS = """
.scene { position: relative; width: 100%; border-radius: 14px; overflow: hidden; font-family: Onest, sans-serif; }
.scene canvas { display: block; touch-action: none; }
.labels span { position: absolute; transform: translate(-50%, -50%); color: #C9CED4; font-size: 12px;
  white-space: nowrap; pointer-events: none; letter-spacing: .01em; }
.tip { position: absolute; pointer-events: none; opacity: 0; transition: opacity .15s ease-out;
  background: #FAF6EE; color: #1D1F24; border-radius: 10px; padding: 8px 11px; font-size: 12.5px;
  line-height: 1.45; box-shadow: 0 8px 22px -8px rgba(0,0,0,.5); max-width: 260px; }
.tip b { display: block; font-size: 13.5px; font-weight: 600; }
.fallback { color: #C9CED4; padding: 2rem; }
"""


def scene(name: str, script: str, data: dict, key: str, height: int, on_pick=None):
    """Mount a three.js scene written as a CCv2 component (static/<script>)."""
    component = st.components.v2.component(
        name,
        html=f'<div class="scene" style="height:{height}px"></div>',
        css=SCENE_CSS,
        js=(STATIC / script).read_text(encoding="utf-8"),
    )
    kwargs = {"on_pick_change": on_pick} if on_pick else {}
    return component(data=data, key=key, **kwargs)
