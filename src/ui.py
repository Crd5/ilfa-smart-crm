"""Shared pieces of the Streamlit interface: styles, labels, formatting and cached data."""

from datetime import date
from html import escape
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
SEGMENT_COLORS = {"high_value": "#3346D3", "regular": "#22A88E", "one_time": "#E9A23B", "inactive": "#EF6461"}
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
/* Tabular figures only where numbers line up: in headings they open gaps ("Топ-1 0"). */
.facts b, .call, .plain td, .lead-number, .formula, [data-testid="stSliderThumbValue"], [data-testid="stNumberInputField"] { font-feature-settings: "tnum" 1; }
.stApp { background: radial-gradient(1100px 520px at 12% -8%, #FFFFFF 0%, rgba(255,255,255,0) 70%),
  radial-gradient(900px 600px at 100% 0%, #E3E9FF 0%, rgba(227,233,255,0) 60%), #EDF1F7; }
::selection { background: #3346D3; color: #FFFFFF; }
* { scrollbar-color: #C3CBDB transparent; }
:focus-visible { outline: 2px solid #3346D3; outline-offset: 2px; }
.block-container { padding-top: 5rem; padding-bottom: 6rem; max-width: 1240px; }
/* Section rhythm: generous between page blocks, tighter inside cards. */
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] { gap: 1.6rem; }
[data-testid="stHeadingWithActionElements"] h2, [data-testid="stHeadingWithActionElements"] h3 { padding-top: .25rem; }
h1, h2, h3 { letter-spacing: -0.02em; text-wrap: balance; color: #141A2E; }
h1 { font-weight: 680 !important; }
p, li { text-wrap: pretty; }
/* No fullscreen buttons: they make charts and tables flicker. */
[data-testid="stElementToolbar"], [data-testid="StyledFullScreenButton"] { display: none !important; }
[data-testid="stPopover"] button p { white-space: nowrap; overflow: visible; text-overflow: clip; }
[data-testid="stHeader"] { background: #EDF1F7; box-shadow: 0 1px 0 #D9DFEB, 0 8px 18px -14px rgba(30,50,130,.35); }

.page-head h1 { font-size: 2.3rem; line-height: 1.05; margin: 0; padding: 0; }
.page-head p { margin: .4rem 0 0; color: #5B6478; font-size: 1.02rem; }
[data-testid="stElementContainer"]:is(:has([id^="sec-"]), :has(style), .st-key-motion, .st-key-companion) { height: 0; margin-bottom: -1.6rem; }
[id^="sec-"] { display: block; }

[class*="st-key-card_"] { background: #FFFFFF; border-radius: 22px; padding: 1.9rem 2.1rem; gap: 1.1rem;
  box-shadow: 0 1px 2px rgba(20, 30, 60, .05), 0 18px 40px -22px rgba(30, 50, 130, .35); }

.lead-number { font-size: 5.2rem; font-weight: 700; letter-spacing: -0.04em; line-height: .95; margin: 0 0 .7rem; }
.lead-number small { font-size: 2rem; font-weight: 550; letter-spacing: -0.02em; color: #5B6478; }
.lead-text { font-size: 1.15rem; line-height: 1.5; max-width: 34ch; }
.note { color: #5B6478; font-size: .9rem; line-height: 1.5; max-width: 70ch; }
.kinds { border-collapse: collapse; margin-top: 1.2rem; width: 100%; max-width: 30rem; font-size: .95rem; }
.kinds td { padding: .5rem 0; }
.kinds td:nth-child(2), .kinds td:nth-child(3) { text-align: right; width: 6rem; }

.chip { display: inline-block; padding: .18rem .6rem; border-radius: 999px; font-size: .8rem;
  font-weight: 600; white-space: nowrap; background: #EEF1FA; color: #39425A; }
.chip.solid { color: #FFFFFF !important; }

.facts { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 1.1rem; margin: 0; }
.facts > div { position: relative; background: #FFFFFF; border-radius: 20px; padding: 1.35rem 1.4rem 1.4rem;
  box-shadow: 0 1px 2px rgba(20, 30, 60, .05), 0 14px 30px -20px rgba(30, 50, 130, .3);
  display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; }
.facts b, .facts span { grid-column: 1; }
.facts img { width: 48px; height: 48px; object-fit: contain; grid-column: 2; grid-row: 1 / span 2; filter: drop-shadow(0 8px 10px rgba(20, 30, 80, .18)); }
.facts b { display: block; font-size: 1.7rem; font-weight: 680; letter-spacing: -0.025em; color: #141A2E; }
.facts span { color: #5B6478; font-size: .86rem; margin-top: .2rem; }
/* Hover or focus a number to see how it is calculated. */
.facts > [data-hint] { cursor: help; }
.facts > [data-hint]::after { content: attr(data-hint); position: absolute; left: .8rem; right: .8rem; top: calc(100% + 6px);
  z-index: 40; background: #FFFFFF; color: #39425A; font-size: .82rem; line-height: 1.45; padding: .65rem .8rem;
  border-radius: 14px; border: 1px solid #DCE2EE; box-shadow: 0 16px 32px -14px rgba(30,50,130,.45); opacity: 0; translate: 0 -4px;
  pointer-events: none; transition: opacity .16s ease-out, translate .16s ease-out; }
.facts > [data-hint]:is(:hover, :focus-visible) { z-index: 30; }
.facts > [data-hint]:is(:hover, :focus-visible)::after { opacity: 1; translate: 0 0; }
@media (hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference) {
  :is(.facts > div, [class*="st-key-card_"]) { transition: translate .18s ease-out, box-shadow .18s ease-out; }
  :is(.facts > div, [class*="st-key-card_"]):hover { translate: 0 -2px;
    box-shadow: 0 2px 4px rgba(20,30,60,.08), 0 22px 40px -20px rgba(30,50,130,.39); }
}

.call { display: grid; grid-template-columns: 2rem 1.7fr 2.3fr 7.5rem; gap: 1rem; align-items: baseline;
  padding: .8rem 0; border-bottom: 1px solid #EDF0F6; }
.call.head { padding: .1rem 0 .5rem; color: #5B6478; font-size: .8rem; }
.call.head .sum { font-weight: inherit; }
.st-key-card_calls [data-testid="stSelectbox"] { min-width: 8.5rem; }
[data-testid="stSliderThumbValue"], [data-testid="stSliderThumbValue"] p, [data-testid="stSliderTickBar"] p { white-space: nowrap; }
.call .n { color: #9AA3B5; font-size: .9rem; }
.call .who b { font-weight: 620; white-space: nowrap; }
.call .who span, .call .why span { display: block; color: #5B6478; font-size: .84rem; margin-top: .15rem; }
.call .sum { text-align: right; font-weight: 650; }

.bars { display: grid; gap: .55rem; margin-top: .3rem; }
.bar-row { display: grid; grid-template-columns: minmax(6rem, 9.5rem) minmax(0, 1fr) auto; align-items: center; gap: .8rem;
  padding: .3rem .5rem; margin: 0 -.5rem; border-radius: 10px; font-size: .88rem; transition: background .15s ease-out; }
.bar-row span { color: #5B6478; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.bar-row i { display: block; height: 14px; width: var(--w); min-width: 3px; border-radius: 4px; background: #3346D3;
  transition: background .15s ease-out; }
.bar-row b { font-weight: 600; font-feature-settings: "tnum" 1; white-space: nowrap; }
.bar-row:hover { background: #F1F4FC; }
.bar-row:hover i { background: #22A88E; }
.plain tbody tr { transition: background .15s ease-out; }
.plain tbody tr:hover { background: #F6F8FD; }
.plain { width: 100%; border-collapse: collapse; font-size: .92rem; }
.plain th { text-align: left; font-weight: 500; color: #5B6478; font-size: .8rem; padding: 0 0 .5rem; border-bottom: 1px solid #EDF0F6; }
.plain td { padding: .55rem 0; border-bottom: 1px solid #EDF0F6; vertical-align: top; }
.plain td + td, .plain th + th { text-align: right; padding-left: 1rem; white-space: nowrap; }

.message-row { display: grid; grid-template-columns: minmax(9rem, 1fr) 3fr; gap: 1rem;
  padding: .8rem 0; border-bottom: 1px solid #E3E8F2; }
.table-scroll { overflow-x: auto; }
.visits td:nth-child(2), .visits th:nth-child(2) { text-align: left; white-space: normal; }
.visits td:nth-child(2) { min-width: 9rem; }
.message { background: #F4F6FD; border-radius: 18px; padding: 1.1rem 1.25rem; font-size: 1.02rem; line-height: 1.6; }
.say-card { display: grid; grid-template-columns: auto 1fr; gap: .9rem; align-items: start; }
.say-card img { filter: drop-shadow(0 10px 12px rgba(20,30,80,.2)); margin-top: .2rem; }
.say-card .message { border-radius: 4px 18px 18px 18px; }
.formula { font-size: .88rem; color: #5B6478; line-height: 1.6; margin: 1.2rem 0 0; padding-top: 1rem; border-top: 1px solid #EDF0F6; }
.roi .lead-number { font-size: 3.6rem; margin-bottom: .6rem; }
.roi .lead-text { margin: 0; }
.roi-pair { display: flex; gap: 2.5rem; margin-top: 1.3rem; }
.roi-pair b { display: block; font-size: 1.5rem; font-weight: 680; letter-spacing: -0.02em; font-feature-settings: "tnum" 1; }
.roi-pair span { color: #5B6478; font-size: .86rem; }

.mascot { display: flex; align-items: center; gap: 1rem; padding: .8rem 0; }
.mascot img { flex: none; filter: drop-shadow(0 14px 16px rgba(20, 30, 80, .18)); }
.mascot p { margin: .25rem 0 0; color: #5B6478; }

button[kind="primary"] { box-shadow: 0 10px 22px -10px rgba(51, 70, 211, .8); }
@media (max-width: 1280px) {
  /* Narrower rows: number, patient and sum on the first line, the reason under the patient. */
  .call { grid-template-columns: 1.6rem minmax(0, 1fr) auto; row-gap: .45rem; }
  .call .why { grid-column: 2 / -1; grid-row: 2; }
  .call.head .why { display: none; }
}
@media (max-width: 900px) {
  .facts { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .lead-number { font-size: 3.4rem; }
}
@media (max-width: 640px) {
  .page-head h1 { font-size: 2rem; }
  [class*="st-key-card_"] { padding: 1rem; }
  .facts { gap: .65rem; }
  .facts > div { padding: .8rem; }
  .facts b { font-size: 1.25rem; }
  .facts img { width: 34px; height: 34px; grid-row: 1; }
  .facts span { grid-column: 1 / -1; }
  .message-row { grid-template-columns: 1fr; gap: .35rem; }
  .call.head { display: none !important; }
  .call .who b { white-space: normal; }
  .plain td + td, .plain th + th { padding-left: .5rem; }
  .plain td:first-child { overflow-wrap: anywhere; }
}
</style>
"""


def setup() -> None:
    st.html(CSS)
    alt.theme.enable("ilfa")
    motion = st.components.v2.component(
        "ilfa_motion", html="", js=(STATIC / "motion.js").read_text(encoding="utf-8"),
    )
    motion(key="motion")


@alt.theme.register("ilfa", enable=False)
def _altair_theme():
    axis = {"labelColor": "#5B6478", "titleColor": "#5B6478", "labelFont": "Onest", "titleFont": "Onest",
            "labelFontSize": 12, "titleFontSize": 12, "titleFontWeight": 500, "domainColor": "#CFC8BC",
            "tickColor": "#CFC8BC", "gridColor": "#ECE7DF"}
    return alt.theme.ThemeConfig({"config": {
        "background": "transparent",
        "font": "Onest",
        "view": {"stroke": None},
        "axis": axis,
        "axisX": {"grid": False},
        "legend": {"labelFont": "Onest", "titleFont": "Onest", "labelColor": "#33383E", "titleColor": "#5B6478"},
        "range": {"category": list(SEGMENT_COLORS.values()) + ["#5B6478"]},
    }})


def as_of() -> date:
    return st.session_state.get("as_of", ARCHIVE_END)


def header(title: str, question: str) -> None:
    text, date_box = st.columns([4, 1.25], vertical_alignment="bottom")
    text.html(f'<div class="page-head"><h1>{title}</h1><p>{question}</p></div>')
    with date_box.popover(f"на {as_of():%d.%m.%Y}", width="stretch"):
        # A separate widget key keeps the chosen date when the user switches pages.
        st.date_input("Дата анализа", value=as_of(), key="as_of_input", format="DD.MM.YYYY",
                      on_change=lambda: st.session_state.update(as_of=st.session_state.as_of_input))
        st.caption("Архив заканчивается 30.09.2026. Дата позже покажет, кому пора напомнить о визите.")


def money(value, short: bool = False) -> str:
    value = float(value or 0)
    if short and abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.1f} млн ₽".replace(".", ",")
    return f"{value:,.0f}".replace(",", " ") + " ₽"


def number(value) -> str:
    return f"{int(value):,}".replace(",", " ")


def plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def facts(items: list[tuple], *, colors: list[str] | None = None) -> None:
    """Карточки показателей: значение, подпись, необязательная PNG-иконка и подсказка «как считается»."""
    cells = []
    for index, (value, label, icon, *hint) in enumerate(items):
        style = f' style="color:{colors[index]}"' if colors else ""
        image = (f'<img src="/app/static/icon-{icon}.png" alt="" width="48" height="48">'
                 if icon and (STATIC / f"icon-{icon}.png").exists() else "")
        tip = f' data-hint="{escape(hint[0])}" tabindex="0"' if hint else ""
        cells.append(f"<div{tip}><b{style}>{escape(value)}</b><span>{escape(label)}</span>{image}</div>")
    st.html(f'<div class="facts">{"".join(cells)}</div>')


def mascot_status(pose: str, title: str, detail: str = "") -> None:
    """Подтверждение действия или пустое состояние с коротким следующим шагом."""
    description = f"<p>{escape(detail)}</p>" if detail else ""
    st.html(f"""<div class="mascot" role="status">
        <img src="/app/static/mascot-{pose}.png" alt="" width="76">
        <div><strong>{escape(title)}</strong>{description}</div></div>""")


def chip(text: str, color: str, solid: bool = False) -> str:
    style = f"background:{color}" if solid else f"color:{color}"
    return f'<span class="chip{" solid" if solid else ""}" style="{style}">{text}</span>'


# Cached data. The cache is cleared after a new import.

@st.cache_data(show_spinner=False, ttl="10m")
def archive_range() -> tuple[date, date] | None:
    with Session(get_engine()) as session:
        first, last = session.execute(select(func.min(Visit.visit_date), func.max(Visit.visit_date))).one()
    return (first, last) if first else None


@st.cache_data(show_spinner=False, ttl="10m")
def dashboard(start: date, end: date) -> dict:
    with Session(get_engine()) as session:
        return get_dashboard(start, end, session=session)


@st.cache_data(show_spinner=False, ttl="10m")
def segments(day: date) -> pd.DataFrame:
    with Session(get_engine()) as session:
        return get_segments(day, session=session)


@st.cache_data(show_spinner=False, ttl="10m")
def offers(day: date) -> pd.DataFrame:
    with Session(get_engine()) as session:
        result = get_offers(day, session=session)
    return result.merge(patient_names(), on="patient_id", how="left")


@st.cache_data(show_spinner=False, ttl="10m")
def history(day: date) -> pd.DataFrame:
    with Session(get_engine()) as session:
        return load_history(day, session=session)


@st.cache_data(show_spinner=False, ttl="10m")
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
    st.switch_page("views/patient.py")


SCENE_CSS = """
.scene { position: relative; width: 100%; border-radius: 14px; overflow: hidden; font-family: Onest, sans-serif; }
.scene canvas { display: block; touch-action: none; }
@media (max-width: 640px) { .scene { max-height: 340px; } }
.scene { box-shadow: inset 0 0 0 1px #E1E6F0; }
.labels span { position: absolute; transform: translate(-50%, -50%); color: #3E4760; font-size: 12px; font-weight: 500;
  white-space: nowrap; pointer-events: none; background: rgba(255,255,255,.92); padding: 2px 8px; border-radius: 999px;
  box-shadow: 0 1px 3px rgba(20,30,60,.12); }
.tip { position: absolute; pointer-events: none; opacity: 0; transition: opacity .15s ease-out;
  background: #FFFFFF; color: #141A2E; border-radius: 10px; padding: 8px 11px; font-size: 12.5px;
  line-height: 1.45; box-shadow: 0 2px 6px rgba(20,30,60,.1), 0 12px 28px -10px rgba(30,50,130,.35); max-width: 260px; }
.tip b { display: block; font-size: 13.5px; font-weight: 600; }
.fallback { color: #5B6478; padding: 2rem; }
"""


HERO_CSS = """
.hero { display: grid; grid-template-columns: 1.25fr 1fr; align-items: center; gap: 2rem; color: #FFFFFF;
  font-family: Onest, sans-serif; font-feature-settings: "tnum" 1; padding: 2.4rem 2.6rem; border-radius: 28px;
  background: radial-gradient(700px 380px at 85% 30%, #5B6CF0 0%, rgba(91,108,240,0) 70%),
    linear-gradient(135deg, #2C3FD0 0%, #1B2A94 100%);
  box-shadow: 0 30px 60px -28px rgba(27, 42, 148, .7); overflow: hidden; }
.number { font-size: 5.4rem; font-weight: 700; letter-spacing: -0.04em; line-height: .95; }
.number small { font-size: 2rem; font-weight: 550; letter-spacing: -0.02em; color: #B9C3FF; margin-left: .4rem; }
.caption { font-size: 1.2rem; line-height: 1.45; margin: .8rem 0 1.2rem; max-width: 30ch; }
table { border-collapse: collapse; width: 100%; max-width: 30rem; font-size: .95rem; }
td { padding: .5rem 0; border-top: 1px solid rgba(255,255,255,.16); }
tr { animation: rise .45s cubic-bezier(.16,1,.3,1) backwards; }
.n { color: #B9C3FF; text-align: right; width: 4rem; }
.sum { text-align: right; width: 6.5rem; font-weight: 600; }
.stage { position: relative; height: 360px; perspective: 900px; display: flex; align-items: flex-end; justify-content: center; }
.buddy { position: relative; z-index: 2; border: 0; padding: 0; background: none; cursor: pointer;
  animation: bob 4.6s ease-in-out infinite; transform-style: preserve-3d; }
.buddy:focus-visible { outline: 2px solid #FFFFFF; outline-offset: 6px; border-radius: 20px; }
.buddy.jump { animation: jump .62s cubic-bezier(.3,1.5,.5,1), bob 4.6s ease-in-out .62s infinite; }
.stage img { display: block; max-height: 330px; max-width: 100%; will-change: transform;
  filter: drop-shadow(-10px 26px 22px rgba(8, 14, 60, .5)) drop-shadow(14px -6px 18px rgba(170, 190, 255, .35)); }
.glow { position: absolute; z-index: 0; width: 70%; aspect-ratio: 1; top: 6%; left: 15%; border-radius: 50%;
  background: radial-gradient(closest-side, rgba(190, 205, 255, .55), rgba(190, 205, 255, 0)); pointer-events: none; }
.say { position: absolute; z-index: 3; top: 4%; left: -6%; max-width: 15rem; margin: 0; padding: .7rem .9rem;
  background: #FFFFFF; color: #141A2E; border-radius: 16px 16px 16px 4px; font-size: .88rem; line-height: 1.4;
  box-shadow: 0 16px 30px -12px rgba(8, 14, 60, .6); opacity: 0; translate: 0 6px; pointer-events: none;
  transition: opacity .2s ease-out, translate .2s ease-out; }
.say.on { opacity: 1; translate: 0 0; }
@keyframes bob { 50% { translate: 0 -8px; } }
@keyframes jump { 0% { translate: 0 0; scale: 1; } 25% { translate: 0 4px; scale: 1.05 .93; }
  55% { translate: 0 -34px; scale: .96 1.05; } 80% { translate: 0 2px; scale: 1.03 .97; } 100% { translate: 0 0; scale: 1; } }
.orb { position: absolute; border-radius: 50%; pointer-events: none;
  background: radial-gradient(circle at 30% 23%, #A6B9FF, #6379EA 42%, #3C51CA 77%);
  box-shadow: inset -7px -10px 15px #2437AE66, 0 18px 24px -12px #101D7955; }
.orb:nth-of-type(1) { width: 27%; aspect-ratio: 1; top: 8%; left: 5%; }
.orb:nth-of-type(2) { width: 18%; aspect-ratio: 1; top: 5%; right: 1%; }
.orb:nth-of-type(3) { width: 12%; aspect-ratio: 1; bottom: 14%; right: 0; }
.floor { position: absolute; bottom: 6px; width: 46%; height: 26px; border-radius: 50%; z-index: 1;
  background: radial-gradient(closest-side, rgba(6, 10, 50, .75), rgba(6, 10, 50, 0)); }
@keyframes rise { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
@media (max-width: 740px) {
  .hero { grid-template-columns: minmax(0, 1fr); padding: 1.35rem; gap: .35rem; }
  .number { font-size: 3.6rem; }
  .stage { height: 190px; }
  .stage img { max-height: 100%; }
  .orb:nth-of-type(1) { left: 14%; width: 22%; }
  .orb:nth-of-type(2) { right: 16%; width: 15%; }
  .orb:nth-of-type(3) { right: 10%; }
  .hero td { font-size: .85rem; }
  .n { width: 1.8rem; }
  .sum { width: 5.3rem; white-space: nowrap; }
}
@media (prefers-reduced-motion: reduce) { tr, .buddy { animation: none !important; } }
"""

COMPANION_CSS = """
.companion { position: fixed; right: 18px; bottom: 14px; z-index: 50;
  font-family: Onest, sans-serif; }
.trigger { display: block; margin-left: auto; padding: 0; border: 0; background: transparent;
  cursor: pointer; border-radius: 14px; }
.trigger:focus-visible { outline: 2px solid #3346D3; outline-offset: 3px; }
.trigger img { display: block; width: 90px;
  filter: drop-shadow(0 8px 10px rgba(20,30,80,.23)); }
.bubble { position: absolute; bottom: calc(100% + 8px); right: 0;
  width: min(240px, calc(100vw - 36px)); background: #FFFFFF; color: #141A2E;
  border-radius: 16px; padding: .7rem .9rem; font-size: .88rem; line-height: 1.45;
  box-shadow: 0 2px 5px rgba(20,30,60,.08), 0 14px 34px -12px rgba(30,50,130,.38);
  opacity: 0; transform: translateY(5px); visibility: hidden; pointer-events: none;
  transition: opacity .18s ease-out, transform .18s ease-out, visibility .18s; }
.bubble b { display: block; font-size: .74rem; color: #3346D3; margin-bottom: .15rem; }
.open .bubble { opacity: 1; transform: none; visibility: visible; }
.chat .bubble { pointer-events: auto; }
.chips { display: none; flex-wrap: wrap; gap: .3rem; margin-top: .55rem; }
.chat .chips { display: flex; }
.chips button { font: inherit; font-size: .78rem; border: 1px solid #D9DFEB; background: #F4F6FB;
  color: #141A2E; border-radius: 999px; padding: .22rem .6rem; cursor: pointer;
  transition: background .15s, border-color .15s, color .15s; }
.chips button:hover { border-color: #3346D3; }
.chips button.on { background: #3346D3; border-color: #3346D3; color: #fff; }
.chips button:focus-visible { outline: 2px solid #3346D3; outline-offset: 2px; }
.trigger img { transition: scale .18s ease-out; }
.trigger { position: relative; }
@media (min-width: 1360px) and (hover: hover) {
  /* A soft blue disc behind the white tooth, so he does not melt into the light page. */
  .trigger::before { content: ""; position: absolute; inset: 14% 6% 0; z-index: -1; border-radius: 50%;
    background: radial-gradient(circle at 40% 35%, #DDE4FF, #A9B8FF 70%); box-shadow: 0 10px 22px -8px rgba(51,70,211,.55); }
}
.trigger:hover img { scale: 1.06; }
@media (min-width: 1360px) and (hover: hover) {
  .companion { top: 0; bottom: auto; will-change: transform; }
  .bubble { bottom: auto; top: 4px; right: calc(100% + 10px); width: 260px; }
}
@media (max-width: 1359px), (hover: none) {
  .companion { top: 5px; right: 12px; bottom: auto; z-index: 1000000; }
  .trigger { background: radial-gradient(circle at 35% 30%, #E6EBFF, #B8C4FF); border: 2px solid #FFFFFF;
    box-shadow: 0 6px 16px -4px rgba(51,70,211,.45); padding: 3px; border-radius: 50%; }
  .trigger img { width: 40px; }
  .bubble { top: calc(100% + 8px); bottom: auto; }
}
@media (prefers-reduced-motion: reduce) { .bubble { transition: none; } }
"""


def hero(total: float, decimals: int, unit: str, caption: str, rows: list, image: str) -> None:
    component = st.components.v2.component(
        "ilfa_hero", html='<div class="hero"></div>', css=HERO_CSS,
        js=(STATIC / "hero.js").read_text(encoding="utf-8"),
    )
    component(data={"total": total, "decimals": decimals, "unit": unit, "caption": caption,
                    "rows": rows, "image": image}, key="hero")


def companion(steps: list[dict], faq: list[tuple[str, str]] | None = None) -> None:
    """Steps: {"anchor": name from anchor(), "pose": mascot pose, "text": hint}. The first one is the default.
    faq: preset (question, answer) pairs shown as chips when the mascot is clicked."""
    component = st.components.v2.component(
        "ilfa_companion", html='<div class="companion"></div>', css=COMPANION_CSS,
        js=(STATIC / "companion.js").read_text(encoding="utf-8"),
    )
    component(data={"steps": steps, "faq": faq or []}, key="companion")


def anchor(name: str) -> None:
    st.html(f'<span id="sec-{name}"></span>')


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
