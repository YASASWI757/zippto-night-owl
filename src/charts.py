"""
src/charts.py — the three static charts used in the report (PNG).
Reads outputs/*.csv written by run_pipeline.py.  Run: python -m src.charts
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT, FIG = ROOT / "outputs", ROOT / "report"
BLUE, ORANGE, GREY, INK = "#257de0", "#f47230", "#666666", "#191919"
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": GREY, "axes.labelcolor": INK, "xtick.color": GREY, "ytick.color": GREY})


def margin_by_city():
    d = pd.read_csv(OUT / "m2_cm_by_city_slot.csv")
    cities = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
    fig, ax = plt.subplots(figsize=(7, 3.2))
    for i, (slot, col) in enumerate([("day", ORANGE), ("night", BLUE)]):
        v = d[d.slot == slot].set_index("city").loc[cities, "cm_per_order"]
        x = [j + (i - 0.5) * 0.36 for j in range(4)]
        ax.bar(x, v, width=0.34, color=col, label=slot.capitalize())
        for xi, vi in zip(x, v):
            ax.text(xi, vi + (3 if vi >= 0 else -3), f"₹{vi:.0f}", ha="center",
                    va="bottom" if vi >= 0 else "top", fontsize=9, color=INK)
    ax.axhline(0, color=GREY, lw=1)
    ax.set_xticks(range(4), cities)
    ax.set_ylabel("₹ contribution per order")
    ax.set_ylim(-75, 125)
    ax.legend(frameon=False, loc="lower left", ncol=2)
    ax.set_title("Contribution margin per order since launch: night is negative in every city",
                 loc="left", fontsize=10.5, color=INK)
    fig.tight_layout(); fig.savefig(FIG / "fig1_margin_by_city.png", dpi=180); plt.close(fig)


def weekly_lift():
    d = pd.read_csv(OUT / "exp_weekly_novelty.csv")
    fig, ax = plt.subplots(figsize=(7, 3.0))
    ax.errorbar(d.week_no, d.lift_pct, yerr=[d.lift_pct - d.lift_ci_low, d.lift_ci_high - d.lift_pct],
                fmt="o", color=BLUE, ecolor=BLUE, elinewidth=1.5, capsize=3, ms=6)
    for w, v in zip(d.week_no, d.lift_pct):
        ax.text(w + 0.15, v, f"{round(v):+d}%", va="center", fontsize=9, color=INK)
    ax.axhline(0, color=GREY, lw=1)
    ax.set_xlabel("Week (9 = launch week)"); ax.set_ylabel("Lift in night orders / user (%)")
    ax.set_title("Free delivery lift by week, with 95% CI: +37% in week 9, gone by week 16",
                 loc="left", fontsize=10.5, color=INK)
    fig.tight_layout(); fig.savefig(FIG / "fig2_weekly_lift.png", dpi=180); plt.close(fig)


def forecast():
    h = pd.read_csv(OUT / "bonus_forecast_history.csv", parse_dates=["date"])
    f = pd.read_csv(OUT / "bonus_forecast.csv", parse_dates=["date"])
    fig, ax = plt.subplots(figsize=(7, 2.8))
    ax.plot(h.date, h.actual, color=BLUE, lw=2, label="Actual")
    ax.fill_between(f.date, f.low_80, f.high_80, color=ORANGE, alpha=0.18, lw=0, label="80% interval")
    ax.plot(f.date, f.forecast, color=ORANGE, lw=2, ls="--", label="Forecast")
    ax.set_ylabel("Night orders per night"); ax.set_ylim(0, 720)
    ax.legend(frameon=False, ncol=3, loc="lower left")
    ax.set_title("Night orders per night: 56 nights actual, 28-night forecast",
                 loc="left", fontsize=10.5, color=INK)
    fig.autofmt_xdate(); fig.tight_layout(); fig.savefig(FIG / "fig3_forecast.png", dpi=180); plt.close(fig)


def main():
    margin_by_city(); weekly_lift(); forecast()


if __name__ == "__main__":
    main()
