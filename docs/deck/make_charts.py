"""Charts and key numbers for the pitch deck, built from the local PostgreSQL archive.

Run from the repo root with POSTGRES_* in the environment:
    python -m docs.deck.make_charts
Writes PNG files to docs/deck/assets/charts and numbers to docs/deck/facts.json.
No names leave the database: patients are shown by ID, doctors are not shown.
The slides are dark, so charts use light text on a transparent background.
"""

import json
from collections import Counter
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from src.analytics import get_segments  # noqa: E402
from src.db.connection import get_engine  # noqa: E402
from src.personalization import IMPLANT, IMPLANT_CROWN, get_offers, load_history  # noqa: E402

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


def patient_example(history, offers):
    """Timeline of one real patient whose implant has no crown yet."""
    lower = history["service"].str.lower()
    candidates = offers[offers["signal"] == "Нет коронки на импланте"]["patient_id"]
    best = None
    for pid in candidates:
        n = history.loc[history["patient_id"] == pid, "visit_id"].nunique()
        if 5 <= n <= 9 and (best is None or n > best[1]):
            best = (pid, n)
    pid = best[0] if best else int(candidates.iloc[0])
    rows = history[history["patient_id"] == pid].copy()
    rows["lower"] = lower.loc[rows.index]
    per_visit = rows.groupby("visit_date").agg(
        cats=("category", lambda s: [c for c in s if c != "Прочее"]),
        implant=("lower", lambda s: s.str.contains(IMPLANT).any()),
        crown=("lower", lambda s: s.str.contains(IMPLANT_CROWN).any()),
    ).reset_index()

    fig, ax = plt.subplots(figsize=(13.5, 2.3))
    dates = pd.to_datetime(per_visit["visit_date"])
    end = pd.Timestamp(AS_OF)
    n = len(per_visit)
    xs = list(range(n)) + [n + 0.6]  # even spacing, the analysis date last
    ax.plot([-0.4, xs[-1]], [0, 0], color=LINE, lw=2, zorder=1)
    implant_date, implant_x = None, None
    for i, row in per_visit.iterrows():
        d = dates[i]
        is_implant = row["implant"]
        ax.scatter([i], [0], s=300 if is_implant else 130, color=AMBER if is_implant else BLUE, zorder=3, linewidth=0)
        label = Counter(row["cats"]).most_common(1)[0][0] if row["cats"] else "приём"
        if is_implant:
            label, implant_date, implant_x = "Имплант", d, i
        up = i % 2 == 0
        ax.text(i, 0.72 if up else -0.42, f"{d:%d.%m.%y}\n{label}", ha="center", va="bottom" if up else "top",
                fontsize=12, color=TEXT if is_implant else MUTED, fontweight="bold" if is_implant else "normal")
    if implant_date is not None:
        days = (end - implant_date).days
        ax.annotate("", xy=(xs[-1], 0.2), xytext=(implant_x, 0.2),
                    arrowprops=dict(arrowstyle="-|>", color=AMBER, lw=2.2, shrinkA=10, shrinkB=10, ls=(0, (4, 3))))
        ax.text((implant_x + xs[-1]) / 2, 0.3, f"{days} дней без коронки", ha="center", va="bottom",
                fontsize=13, color=AMBER, fontweight="bold")
        ax.scatter([xs[-1]], [0], s=200, marker="D", color="none", edgecolor=AMBER, linewidth=2.4, zorder=3)
        ax.text(xs[-1], -0.42, f"{AS_OF:%d.%m.%y}\nзвонок", ha="center", va="top",
                fontsize=12, color=AMBER, fontweight="bold")
    ax.set_xlim(-0.6, xs[-1] + 0.6)
    ax.set_ylim(-1.25, 1.5)
    ax.axis("off")
    save(fig, "patient_timeline")
    return {"patient_id": int(pid), "visits": int(len(per_visit)),
            "days_without_crown": int((end - implant_date).days) if implant_date is not None else None}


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
    facts = {"visits": int(visits[0]), "revenue": float(visits[1]), **{k: int(v) for k, v in counts.items()}}
    lines = history[history["service"] != ""]
    by_cat = lines.groupby("category")["amount"].sum().astype(float)
    facts["ortho_share"] = round(by_cat.get("Ортодонтия", 0) / by_cat.sum() * 100)
    with_signal = offers[offers["signal"] != ""]
    facts["signals"] = {k: {"patients": int(len(g)), "money": float(g["expected_payment"].sum())}
                        for k, g in with_signal.groupby("signal")}
    facts["tones"] = {k: int(v) for k, v in offers["tone"].value_counts().items()}
    facts["offers"] = int(len(offers))
    facts["example"] = patient_example(history, offers)
    rfm_3d(segments)
    facts["segments"] = {SEGMENTS[k][0]: int(v) for k, v in segments["segment"].value_counts().items()}
    (OUT.parent.parent / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2))
    print(json.dumps(facts, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
