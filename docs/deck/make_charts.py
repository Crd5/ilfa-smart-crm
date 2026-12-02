"""Charts for the pitch deck, built from the local PostgreSQL archive.

Run from the repo root with POSTGRES_* in the environment:
    python -m docs.deck.make_charts
Writes PNG files to docs/deck/assets/charts and key numbers to facts.json.
No names leave the database: patients are shown by ID, doctors are not shown.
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
from matplotlib.patches import PathPatch  # noqa: E402
from matplotlib.path import Path as MPath  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from src.analytics import get_segments  # noqa: E402
from src.db.connection import get_engine  # noqa: E402
from src.personalization import IMPLANT, IMPLANT_CROWN, get_offers, load_history  # noqa: E402

OUT = Path(__file__).parent / "assets" / "charts"
AS_OF = date(2026, 9, 30)

INK, MUTED, GRID = "#141A33", "#6B7088", "#E3E6EF"
COBALT, COBALT_2, COBALT_3, PALE = "#3346D3", "#6F7FE6", "#A9B3F0", "#DDE1F8"
AMBER, SKY, GRAY = "#E39B2D", "#2F9BC4", "#A3A9BF"
SEGMENTS = {
    "high_value": ("Ценные", COBALT),
    "regular": ("Постоянные", SKY),
    "one_time": ("Разовые", GRAY),
    "inactive": ("Давно не были", AMBER),
}
MONTHS = ["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]

plt.rcParams.update({
    "font.family": "Arial", "font.size": 11, "text.color": INK, "axes.labelcolor": MUTED,
    "axes.edgecolor": GRID, "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False,
    "axes.spines.right": False, "axes.grid": False, "savefig.dpi": 250, "savefig.transparent": True,
})


def save(fig, name):
    fig.savefig(OUT / f"{name}.png", bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    print("saved", name)


def rub(value):
    return f"{value / 1e6:.1f}".replace(".", ",") + " млн руб."


def visit_frame(session):
    rows = session.execute(text("select id, patient_id, visit_date, total_amount from visits")).all()
    frame = pd.DataFrame(rows, columns=["visit_id", "patient_id", "visit_date", "amount"])
    frame["visit_date"] = pd.to_datetime(frame["visit_date"])
    frame["amount"] = frame["amount"].astype(float)
    return frame


def monthly(visits):
    by_month = visits.groupby(visits["visit_date"].dt.to_period("M")).agg(n=("visit_id", "size"), rev=("amount", "sum"))
    fig, ax = plt.subplots(figsize=(6.4, 2.9))
    x = np.arange(len(by_month))
    ax.bar(x, by_month["n"], color=COBALT, width=0.68)
    peak = by_month["n"].idxmax()
    for i, (period, row) in enumerate(by_month.iterrows()):
        ax.text(i, row["n"] + 12, f"{int(row['n'])}", ha="center", va="bottom", fontsize=9,
                color=INK if period == peak else MUTED, fontweight="bold" if period == peak else "normal")
    ax.set_xticks(x, [f"{MONTHS[p.month - 1]}\n{str(p.year)[2:]}" if p.month in (1, 10) else MONTHS[p.month - 1]
                      for p in by_month.index], fontsize=9)
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    ax.set_ylim(0, by_month["n"].max() * 1.15)
    save(fig, "monthly")
    return by_month


def categories(history):
    lines = history[history["service"] != ""]
    by_cat = lines.groupby("category")["amount"].sum().astype(float).sort_values()
    fig, ax = plt.subplots(figsize=(4.6, 3.0))
    colors = [COBALT if v >= by_cat.iloc[-3] else COBALT_3 for v in by_cat]
    ax.barh(by_cat.index, by_cat.values, color=colors, height=0.66)
    for i, v in enumerate(by_cat.values):
        ax.text(v + by_cat.max() * 0.015, i, f"{v / 1e6:.1f}".replace(".", ","), va="center", fontsize=9, color=MUTED)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(axis="y", length=0, labelsize=10, colors=INK)
    ax.set_xlim(0, by_cat.max() * 1.13)
    save(fig, "categories")
    return by_cat


def patient_example(history, offers):
    """Timeline of one real patient whose implant has no crown yet."""
    lower = history["service"].str.lower()
    candidates = offers[offers["signal"] == "Нет коронки на импланте"]["patient_id"]
    best = None
    for pid in candidates:
        visits = history[history["patient_id"] == pid]
        n = visits["visit_id"].nunique()
        if 5 <= n <= 9 and (best is None or n > best[1]):
            best = (pid, n)
    pid = best[0] if best else int(candidates.iloc[0])
    rows = history[history["patient_id"] == pid].copy()
    rows["lower"] = lower.loc[rows.index]
    per_visit = rows.groupby("visit_date").agg(
        amount=("amount", lambda s: float(s.fillna(0).sum())),
        cats=("category", lambda s: [c for c in s if c != "Прочее"]),
        implant=("lower", lambda s: s.str.contains(IMPLANT).any()),
        crown=("lower", lambda s: s.str.contains(IMPLANT_CROWN).any()),
    ).reset_index()

    fig, ax = plt.subplots(figsize=(13.5, 2.4))
    dates = pd.to_datetime(per_visit["visit_date"])
    end = pd.Timestamp(AS_OF)
    n = len(per_visit)
    xs = list(range(n)) + [n + 0.6]  # even spacing, the analysis date last
    ax.plot([-0.4, xs[-1]], [0, 0], color=GRID, lw=2, zorder=1)
    implant_date, implant_x = None, None
    for i, row in per_visit.iterrows():
        d = dates[i]
        is_implant = row["implant"]
        ax.scatter([i], [0], s=280 if is_implant else 130, color=AMBER if is_implant else COBALT, zorder=3,
                   edgecolor="white", linewidth=2)
        label = Counter(row["cats"]).most_common(1)[0][0] if row["cats"] else "приём"
        if is_implant:
            label, implant_date, implant_x = "Установка\nимпланта", d, i
        up = i % 2 == 0
        ax.text(i, 0.72 if up else -0.42, f"{d:%d.%m.%y}\n{label}", ha="center", va="bottom" if up else "top",
                fontsize=10, color=INK if is_implant else MUTED, fontweight="bold" if is_implant else "normal")
    if implant_date is not None:
        days = (end - implant_date).days
        ax.annotate("", xy=(xs[-1], 0.2), xytext=(implant_x, 0.2),
                    arrowprops=dict(arrowstyle="-|>", color=AMBER, lw=2.2, shrinkA=10, shrinkB=10, ls=(0, (4, 3))))
        ax.text((implant_x + xs[-1]) / 2, 0.3, f"{days} дней без коронки на импланте", ha="center", va="bottom",
                fontsize=10, color=AMBER, fontweight="bold")
        ax.scatter([xs[-1]], [0], s=190, marker="D", color="white", edgecolor=AMBER, linewidth=2.4, zorder=3)
        ax.text(xs[-1], -0.42, f"{AS_OF:%d.%m.%y}\nсигнал в списке", ha="center", va="top",
                fontsize=10, color=AMBER, fontweight="bold")
    ax.set_xlim(-0.6, xs[-1] + 0.6)
    ax.set_ylim(-1.25, 1.5)
    ax.axis("off")
    save(fig, "patient_timeline")
    return {"patient_id": int(pid), "visits": int(len(per_visit)),
            "days_without_crown": int((end - implant_date).days) if implant_date is not None else None}


def signals_chart(offers):
    with_signal = offers[offers["signal"] != ""]
    agg = with_signal.groupby("signal").agg(n=("patient_id", "size"), money=("expected_payment", "sum"))
    agg = agg.sort_values("n")
    fig, ax = plt.subplots(figsize=(5.0, 2.0))
    ax.barh(agg.index, agg["n"], color=COBALT, height=0.6)
    for i, (n, money) in enumerate(zip(agg["n"], agg["money"])):
        ax.text(n + agg["n"].max() * 0.02, i, f"{n} пац. · {rub(money)}", va="center", fontsize=9.5, color=MUTED)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(axis="y", length=0, labelsize=10, colors=INK)
    ax.set_xlim(0, agg["n"].max() * 1.75)
    save(fig, "signals")
    return {k: {"patients": int(v["n"]), "money": float(v["money"])} for k, v in agg.iterrows()}


def rfm_3d(segments):
    seg = segments.copy()
    seg["monetary"] = seg["monetary"].astype(float) if "monetary" in seg else seg.iloc[:, 4].astype(float)
    fig = plt.figure(figsize=(6.6, 5.4))
    ax = fig.add_subplot(projection="3d")
    rng = np.random.default_rng(7)
    for key, (label, color) in SEGMENTS.items():
        part = seg[seg["segment"] == key]
        freq = part["frequency"] + rng.uniform(-0.25, 0.25, len(part))
        ax.scatter(part["recency_days"], np.log10(freq.clip(lower=0.8)), np.log10(part["monetary"].clip(lower=500)),
                   s=10, color=color, alpha=0.75, depthshade=True, label=f"{label} ({len(part)})", linewidths=0)
    ax.set_xlabel("Давность, дни", labelpad=6, fontsize=9)
    ax.set_ylabel("Визиты", labelpad=6, fontsize=9)
    ax.set_zlabel("Сумма, руб.", labelpad=6, fontsize=9)
    ax.set_yticks(np.log10([1, 2, 5, 10, 20]), ["1", "2", "5", "10", "20"])
    ax.set_zticks([3, 4, 5, 6], ["1 тыс", "10 тыс", "100 тыс", "1 млн"])
    ax.tick_params(labelsize=8, colors=MUTED)
    for axis in (ax.xaxis, ax.yaxis, ax.zaxis):
        axis.set_pane_color((0.965, 0.968, 0.985, 1))
        axis._axinfo["grid"]["color"] = GRID
    ax.view_init(elev=20, azim=-58)
    ax.legend(loc="upper left", bbox_to_anchor=(0.0, 0.98), frameon=False, fontsize=9, markerscale=2.2)
    save(fig, "rfm3d")


def segments_bar(segments):
    counts = segments["segment"].value_counts()
    fig, ax = plt.subplots(figsize=(4.4, 1.9))
    keys = [k for k in SEGMENTS if k in counts]
    ax.barh([SEGMENTS[k][0] for k in keys][::-1], [counts[k] for k in keys][::-1],
            color=[SEGMENTS[k][1] for k in keys][::-1], height=0.62)
    for i, k in enumerate(keys[::-1]):
        ax.text(counts[k] + counts.max() * 0.02, i, str(counts[k]), va="center", fontsize=9.5, color=MUTED)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(axis="y", length=0, labelsize=10, colors=INK)
    ax.set_xlim(0, counts.max() * 1.18)
    save(fig, "segments")
    return {SEGMENTS[k][0]: int(counts[k]) for k in keys}


def cohorts(visits):
    first = visits.groupby("patient_id")["visit_date"].min().dt.to_period("M")
    v = visits.assign(cohort=visits["patient_id"].map(first), period=visits["visit_date"].dt.to_period("M"))
    v["age"] = (v["period"] - v["cohort"]).apply(lambda d: d.n)
    table = v.groupby(["cohort", "age"])["patient_id"].nunique().unstack(fill_value=0)
    share = table.div(table[0], axis=0) * 100
    share = share.loc[:, 1:]  # month 0 is always 100 %
    mask = np.array([[c + a + 2 > len(share) for a in range(share.shape[1])] for c in range(len(share))])
    data = np.ma.masked_array(share.values, mask=mask)
    fig, ax = plt.subplots(figsize=(4.6, 3.3))
    cmap = matplotlib.colors.LinearSegmentedColormap.from_list("cob", ["#F3F4FA", COBALT_3, COBALT])
    ax.imshow(data, cmap=cmap, aspect="auto", vmin=0, vmax=max(30, float(np.nanmax(data))))
    for (r, c), val in np.ndenumerate(share.values):
        if not mask[r, c]:
            ax.text(c, r, f"{val:.0f}", ha="center", va="center", fontsize=7, color="white" if val > 18 else MUTED)
    ax.set_xticks(range(share.shape[1]), [str(a) for a in share.columns], fontsize=8)
    ax.set_yticks(range(len(share)), [f"{MONTHS[p.month - 1]} {str(p.year)[2:]}" for p in share.index], fontsize=8)
    ax.set_xlabel("месяцев после первого визита", fontsize=8.5)
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    save(fig, "cohorts")


def calendar(visits):
    days = visits.groupby(visits["visit_date"].dt.normalize()).size()
    idx = pd.date_range(days.index.min(), days.index.max())
    days = days.reindex(idx, fill_value=0)
    start = idx[0] - pd.Timedelta(days=idx[0].weekday())
    weeks = ((idx - start).days // 7).values
    grid = np.full((7, weeks.max() + 1), np.nan)
    grid[idx.day_of_week, weeks] = days.values
    fig, ax = plt.subplots(figsize=(13, 2.2))
    cmap = matplotlib.colors.LinearSegmentedColormap.from_list("cob", ["#EEF0F8", COBALT_3, COBALT])
    ax.imshow(np.ma.masked_invalid(grid), cmap=cmap, aspect="equal", interpolation="none")
    ax.set_xticks([w for w, d in zip(weeks, idx) if d.day <= 7 and d.day_of_week == 0],
                  [MONTHS[d.month - 1] for w, d in zip(weeks, idx) if d.day <= 7 and d.day_of_week == 0], fontsize=13)
    ax.set_yticks([0, 2, 4, 6], ["пн", "ср", "пт", "вс"], fontsize=13)
    ax.tick_params(length=0)
    ax.set_xticks(np.arange(-0.5, grid.shape[1]), minor=True)
    ax.set_yticks(np.arange(-0.5, 7), minor=True)
    ax.grid(which="minor", color="white", linewidth=1.2)
    ax.tick_params(which="minor", length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    save(fig, "calendar")


def bars_3d(history):
    lines = history[history["service"] != ""].copy()
    lines["month"] = pd.to_datetime(lines["visit_date"]).dt.to_period("M")
    top = lines.groupby("category")["amount"].sum().sort_values(ascending=False).index[:6]
    table = lines[lines["category"].isin(top)].groupby(["month", "category"])["amount"].sum().unstack(fill_value=0)
    table = table[top].astype(float) / 1e6
    fig = plt.figure(figsize=(5.0, 4.2))
    ax = fig.add_subplot(projection="3d")
    shades = [COBALT, COBALT_2, SKY, COBALT_3, AMBER, GRAY]
    for j, cat in enumerate(top):
        xs = np.arange(len(table))
        y = len(top) - 1 - j  # the biggest category stands at the back
        ax.bar3d(xs, np.full(len(xs), y), 0, 0.7, 0.6, table[cat].values, color=shades[j], alpha=0.95, shade=True)
    ax.set_xticks(np.arange(0, len(table), 2) + 0.35, [MONTHS[p.month - 1] for p in table.index][::2], fontsize=7)
    ax.set_yticks(np.arange(len(top)) + 0.3, list(top)[::-1], fontsize=7)
    ax.set_zlabel("млн руб.", fontsize=8, labelpad=2)
    ax.tick_params(labelsize=7, colors=MUTED, pad=0)
    for axis in (ax.xaxis, ax.yaxis, ax.zaxis):
        axis.set_pane_color((0.965, 0.968, 0.985, 1))
        axis._axinfo["grid"]["color"] = GRID
    ax.view_init(elev=24, azim=-62)
    save(fig, "bars3d")


def sankey(history):
    """Category of the 1st, 2nd and 3rd visit with services: where patients go next."""
    lines = history[history["service"] != ""]
    main = (lines.groupby(["patient_id", "visit_date", "visit_id", "category"])["amount"].sum().reset_index()
            .sort_values("amount").drop_duplicates(["visit_id"], keep="last").sort_values(["patient_id", "visit_date"]))
    keep = ["Диагностика", "Гигиена", "Терапия", "Ортодонтия", "Хирургия", "Имплантация", "Ортопедия"]
    main["cat"] = main["category"].where(main["category"].isin(keep), "Другое")
    paths = main.groupby("patient_id")["cat"].apply(list)
    stages = [[p[i] if len(p) > i else "Не вернулся" for p in paths] for i in range(3)]
    order = keep + ["Другое", "Не вернулся"]
    colors = dict(zip(order, [COBALT, SKY, COBALT_2, "#5B4FC4", "#8A93B8", AMBER, "#2A3699", GRAY, "#D9DCE7"]))
    fig, ax = plt.subplots(figsize=(5.4, 3.4))
    total = len(paths)
    gap = total * 0.012
    xs = [0, 1, 2]
    pos = []
    for s in range(3):
        counts = Counter(stages[s])
        y = 0
        p = {}
        for cat in order:
            if counts.get(cat):
                p[cat] = [y, y]  # [top for outgoing, top for incoming]
                ax.add_patch(plt.Rectangle((xs[s] - 0.025, y), 0.05, counts[cat], color=colors[cat], lw=0))
                if counts[cat] > total * 0.035:
                    side = -0.04 if s == 0 else 0.04
                    ha = "right" if s == 0 else "left"
                    if s == 1:
                        side, ha = 0.04, "left"
                    ax.text(xs[s] + side, y + counts[cat] / 2, f"{cat} {counts[cat]}", va="center", ha=ha, fontsize=7.5,
                            color=INK)
                y += counts[cat] + gap
        pos.append(p)
    for s in range(2):
        flows = Counter(zip(stages[s], stages[s + 1]))
        for a in order:
            for b in order:
                n = flows.get((a, b))
                if not n or a == "Не вернулся":
                    continue
                y0 = pos[s][a][0]
                y1 = pos[s + 1][b][1]
                pos[s][a][0] += n
                pos[s + 1][b][1] += n
                x0, x1 = xs[s] + 0.025, xs[s + 1] - 0.025
                xm = (x0 + x1) / 2
                verts = [(x0, y0), (xm, y0), (xm, y1), (x1, y1), (x1, y1 + n), (xm, y1 + n), (xm, y0 + n), (x0, y0 + n),
                         (x0, y0)]
                codes = [MPath.MOVETO, MPath.CURVE4, MPath.CURVE4, MPath.CURVE4, MPath.LINETO, MPath.CURVE4,
                         MPath.CURVE4, MPath.CURVE4, MPath.CLOSEPOLY]
                ax.add_patch(PathPatch(MPath(verts, codes), facecolor=colors[a], alpha=0.28, lw=0))
    for s, title in enumerate(["1-й визит", "2-й визит", "3-й визит"]):
        ax.text(xs[s], -total * 0.04, title, ha="center", va="bottom", fontsize=8.5, color=MUTED, fontweight="bold")
    ax.set_xlim(-0.55, 2.6)
    ax.set_ylim(total * 1.12, -total * 0.07)
    ax.axis("off")
    save(fig, "sankey")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with Session(get_engine()) as session:
        visits = visit_frame(session)
        history = load_history(AS_OF, session=session)
        offers = get_offers(AS_OF, session=session)
        segments = get_segments(AS_OF, session=session)
        counts = dict(session.execute(text(
            "select 'patients', count(*) from patients union all select 'doctors', count(*) from doctors "
            "union all select 'services', count(*) from services union all select 'lines', count(*) from visit_services "
            "union all select 'no_lines', count(*) from visits v where not exists "
            "(select 1 from visit_services x where x.visit_id = v.id) "
            "union all select 'comments', count(*) from visits where coalesce(comment, '') <> ''")).all())
    facts = {"visits": len(visits), "revenue": float(visits["amount"].sum()), **{k: int(v) for k, v in counts.items()}}
    by_month = monthly(visits)
    facts["peak_month"] = str(by_month["n"].idxmax())
    by_cat = categories(history)
    facts["top_categories"] = {k: round(v / 1e6, 1) for k, v in by_cat.sort_values(ascending=False).head(4).items()}
    facts["signals"] = signals_chart(offers)
    facts["example"] = patient_example(history, offers)
    rfm_3d(segments)
    facts["segments"] = segments_bar(segments)
    cohorts(visits)
    calendar(visits)
    bars_3d(history)
    sankey(history)
    (OUT.parent.parent / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2, default=str))
    print(json.dumps(facts, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
