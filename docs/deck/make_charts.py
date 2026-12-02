"""Charts and key numbers for the pitch deck, built from the local PostgreSQL archive.

Run from the repo root with POSTGRES_* in the environment:
    python -m docs.deck.make_charts
Writes PNG files to docs/deck/assets/charts and numbers to docs/deck/facts.json.
No names leave the database: patients are shown by ID, doctors are not shown.
The slides are dark, so charts use light text on a transparent background.
"""

import json
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from src.analytics import get_segments  # noqa: E402
from src.db.connection import get_engine  # noqa: E402
from src.economics import in_control_group  # noqa: E402
from src.personalization import RULE_LABELS, get_offers, load_history  # noqa: E402

OUT = Path(__file__).parent / "assets" / "charts"
AS_OF = date(2026, 9, 30)

TEXT, MUTED, LINE = "#F2F4FF", "#AEB8DE", "#3A4775"
BLUE, AMBER = "#7D96FF", "#F0A93B"
SEGMENTS = {
    "high_value": ("Ценные", "#6E8BFF"),
    "regular": ("Постоянные", "#5CC8E6"),
    "one_time": ("Разовые", "#9AA3C7"),
    "inactive": ("Давно не были", AMBER),
}

plt.rcParams.update({
    "font.family": "Arial", "font.size": 12, "text.color": TEXT, "axes.labelcolor": MUTED,
    "xtick.color": MUTED, "ytick.color": MUTED, "savefig.dpi": 250, "savefig.transparent": True,
})


def save(fig, name):
    fig.savefig(OUT / f"{name}.png", bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    print("saved", name)


MONTHS = ["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]
UPLIFT, UPLIFT_RANGE = 0.05, (0.03, 0.08)  # the campaign screen default and its "careful" range


def monthly(session):
    rows = session.execute(text(
        "select date_trunc('month', visit_date)::date, count(*), sum(total_amount) from visits group by 1 order by 1"
    )).all()
    months = [r[0] for r in rows]
    revenue = [float(r[2]) / 1e6 for r in rows]
    fig, ax = plt.subplots(figsize=(8.4, 3.4))
    peak = int(np.argmax(revenue))
    ax.bar(range(len(rows)), revenue, width=0.66, color=[BLUE if i == peak else "#4A5C9E" for i in range(len(rows))])
    for i, v in enumerate(revenue):
        ax.text(i, v + 0.25, f"{v:.1f}".replace(".", ","), ha="center", va="bottom", fontsize=12,
                color=TEXT if i == peak else MUTED, fontweight="bold" if i == peak else "normal")
    ax.set_xticks(range(len(rows)), [MONTHS[m.month - 1] for m in months], fontsize=12)
    ax.set_yticks([])
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(LINE)
    ax.tick_params(length=0, colors=MUTED)
    ax.set_ylim(0, max(revenue) * 1.18)
    save(fig, "monthly")
    return {"peak_month": MONTHS[months[peak].month - 1], "peak_revenue": revenue[peak],
            "low_month": MONTHS[months[int(np.argmin(revenue))].month - 1], "low_revenue": min(revenue),
            "first": f"{months[0]:%m.%Y}", "last": f"{months[-1]:%m.%Y}"}


SHORT_REASONS = {"one_visit": "Пришли один раз", "kids_checkup": "Детский осмотр", "unfinished": "Лечение\nне завершено",
                 "hygiene_only": "Только гигиена", "inactive": "Давно не были", "hygiene_recall": "Профгигиена",
                 "stage_review": "Открытый этап", "treatment_control": "Контроль после лечения",
                 "implant_hygiene": "Гигиена после импланта"}


def reasons(offers):
    """The six most frequent reasons, sized for the slide: labels and numbers print at 13 pt."""
    counts = offers["rule"].value_counts()
    top = counts.head(6).sort_values()
    fig, ax = plt.subplots(figsize=(3.2, 3.3))
    ax.barh([SHORT_REASONS.get(r, RULE_LABELS[r]) for r in top.index], top.values, height=0.62, color="#4A5C9E")
    for i, v in enumerate(top.values):
        ax.text(v + top.max() * 0.03, i, str(v), va="center", fontsize=13, color=TEXT)
    ax.set_xticks([])
    for side in ("top", "right", "bottom"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color(LINE)
    ax.tick_params(length=0, labelsize=13, colors=TEXT)
    ax.set_xlim(0, top.max() * 1.22)
    save(fig, "reasons")
    return {RULE_LABELS[r]: int(v) for r, v in counts.sort_values().items()}


def economics(offers, segments):
    """The campaign screen's forecast on the whole audience: 80% get a message, 20% stay as control."""
    audience = offers.merge(segments[["patient_id", "monetary", "frequency"]], on="patient_id")
    control = audience["patient_id"].map(in_control_group)
    test = int((~control).sum())
    check = float((audience["monetary"].astype(float) / audience["frequency"]).median())
    extra = test * UPLIFT
    fig, ax = plt.subplots(figsize=(5.6, 1.7))
    ax.barh([1], [test], height=0.5, color="#4A5C9E")
    ax.barh([1], [extra], left=[test - extra], height=0.5, color=AMBER)
    ax.barh([0], [int(control.sum())], height=0.5, color="#2A3563")
    ax.set_yticks([0, 1], ["Контроль 20 %", "Получат сообщение"])
    ax.text(test + 15, 1, f"{test}, из них +{extra:.0f} вернутся", va="center", fontsize=12, color=TEXT)
    ax.text(int(control.sum()) + 15, 0, f"{int(control.sum())}, без сообщения", va="center", fontsize=12, color=MUTED)
    ax.set_xticks([])
    for side in ("top", "right", "bottom"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color(LINE)
    ax.tick_params(length=0, labelsize=12, colors=TEXT)
    ax.set_xlim(0, test * 1.75)
    save(fig, "economics")
    return {"audience": int(len(audience)), "test": test, "control": int(control.sum()), "check": check,
            "uplift": UPLIFT, "extra": extra, "revenue": extra * check,
            "revenue_low": test * UPLIFT_RANGE[0] * check, "revenue_high": test * UPLIFT_RANGE[1] * check}


def rfm_3d(segments):
    seg = segments.copy()
    seg["monetary"] = seg["monetary"].astype(float)
    fig = plt.figure(figsize=(7.2, 6.0))
    ax = fig.add_subplot(projection="3d")
    ax.set_facecolor("none")
    rng = np.random.default_rng(7)
    for key, (label, color) in SEGMENTS.items():
        part = seg[seg["segment"] == key]
        freq = part["frequency"] + rng.uniform(-0.25, 0.25, len(part))
        ax.scatter(part["recency_days"], np.log10(freq.clip(lower=0.8)), np.log10(part["monetary"].clip(lower=500)),
                   s=11, color=color, alpha=0.85, depthshade=True, label=f"{label}  {len(part)}", linewidths=0)
    ax.set_xlabel("давность, дни", labelpad=8, fontsize=11)
    ax.set_ylabel("визиты", labelpad=8, fontsize=11)
    ax.set_zlabel("сумма, руб.", labelpad=8, fontsize=11)
    ax.set_yticks(np.log10([1, 2, 5, 10, 20]), ["1", "2", "5", "10", "20"])
    ax.set_zticks([3, 4, 5, 6], ["1 тыс", "10 тыс", "100 тыс", "1 млн"])
    ax.tick_params(labelsize=10, colors=MUTED)
    for axis in (ax.xaxis, ax.yaxis, ax.zaxis):
        axis.set_pane_color((1, 1, 1, 0.03))
        axis.line.set_color(LINE)
        axis._axinfo["grid"]["color"] = (0.6, 0.66, 0.9, 0.18)
    ax.view_init(elev=20, azim=-58)
    legend = ax.legend(loc="upper left", bbox_to_anchor=(0.02, 0.98), frameon=False, fontsize=12, markerscale=2.6)
    for t in legend.get_texts():
        t.set_color(TEXT)
    save(fig, "rfm3d")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.png"):
        old.unlink()
    with Session(get_engine()) as session:
        visits = session.execute(text("select count(*), sum(total_amount) from visits")).one()
        history = load_history(AS_OF, session=session)
        offers = get_offers(AS_OF, session=session)
        segments = get_segments(AS_OF, session=session)
        counts = dict(session.execute(text(
            "select 'patients', count(*) from patients union all select 'services', count(*) from services "
            "union all select 'lines', count(*) from visit_services "
            "union all select 'no_lines', count(*) from visits v where not exists "
            "(select 1 from visit_services x where x.visit_id = v.id)")).all())
        facts_month = monthly(session)
        # Pareto as on the "Clinic" screen: the smallest share of patients that brings 80% of revenue.
        pareto = session.execute(text(
            "with p as (select patient_id, greatest(sum(total_amount), 0) a from visits group by 1), "
            "r as (select sum(a) over (order by a desc rows unbounded preceding) / sum(a) over () c, "
            "row_number() over (order by a desc) n, count(*) over () t from p) "
            "select min(n)::float / max(t) from r where c >= 0.8")).scalar()
    facts = {"visits": int(visits[0]), "revenue": float(visits[1]), **{k: int(v) for k, v in counts.items()}}
    lines = history[history["service"] != ""]
    by_cat = lines.groupby("category")["amount"].sum().astype(float)
    facts["ortho_share"] = round(by_cat.get("Ортодонтия", 0) / by_cat.sum() * 100)
    with_signal = offers[offers["signal"] != ""]
    facts["signals"] = {k: {"patients": int(len(g)), "money": float(g["expected_payment"].sum())}
                        for k, g in with_signal.groupby("signal")}
    facts["tones"] = {k: int(v) for k, v in offers["tone"].value_counts().items()}
    facts["offers"] = int(len(offers))
    facts["monthly"] = facts_month
    facts["pareto_share"] = round(float(pareto) * 100)
    facts["reasons"] = reasons(offers)
    facts["economics"] = economics(offers, segments)
    rfm_3d(segments)
    facts["segments"] = {SEGMENTS[k][0]: int(v) for k, v in segments["segment"].value_counts().items()}
    (OUT.parent.parent / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2))
    print(json.dumps(facts, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
