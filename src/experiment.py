"""
src/experiment.py — M4 experiment readout: free night delivery vs control.

Design (from the data): every one of the 42,000 customers was randomised
on 28 Sep 2026. Free-delivery users pay 0 delivery fee on night orders,
control users pay 25. Day orders cost 15 for both.

Analysis unit = the assigned user (intention-to-treat): users who never
order at night still count, with zero, so the groups stay comparable.

Outputs: outputs/exp_*.csv and printed summary.
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
RNG = np.random.default_rng(42)   # fixed seed -> the same bootstrap CIs every run
N_BOOT = 2000


def load_user_table(con):
    """One row per assigned user, with pre-launch and post-launch behaviour."""
    return con.sql("""
        SELECT
            a.customer_id,
            a.experiment_group,
            c.city,
            date_diff('day', c.signup_date, DATE '2026-09-28')                    AS tenure_days,
            -- pre-launch (weeks 1-8): used only to check the randomisation
            count(d.order_id) FILTER (WHERE NOT d.since_launch)                   AS pre_orders,
            coalesce(sum(d.gmv) FILTER (WHERE NOT d.since_launch), 0)             AS pre_gmv,
            -- post-launch outcomes
            count(d.order_id) FILTER (WHERE d.since_launch AND d.is_night)        AS night_orders,
            coalesce(sum(d.gmv) FILTER (WHERE d.since_launch AND d.is_night), 0)  AS night_gmv,
            coalesce(sum(d.cm_before_store) FILTER (WHERE d.since_launch AND d.is_night), 0) AS night_cm,
            count(d.order_id) FILTER (WHERE d.since_launch AND NOT d.is_night)    AS day_orders,
            coalesce(sum(d.cm_before_store) FILTER (WHERE d.since_launch AND NOT d.is_night), 0) AS day_cm
        FROM assignment a
        JOIN customers c USING (customer_id)
        LEFT JOIN delivered d USING (customer_id)
        GROUP BY ALL
        ORDER BY a.customer_id          -- fixed row order -> reproducible bootstrap
    """).df()


# ---------------------------------------------------------------- helpers
def welch(t, c):
    """Difference in means (t - c), its 95% CI and Welch t-test p-value."""
    diff = t.mean() - c.mean()
    se = np.sqrt(t.var(ddof=1) / len(t) + c.var(ddof=1) / len(c))
    p = stats.ttest_ind(t, c, equal_var=False).pvalue
    return diff, diff - 1.96 * se, diff + 1.96 * se, p


def boot_ratio_lift(t_num, t_den, c_num, c_den):
    """95% CI for the % lift of a ratio metric (sum num / sum den) by
    resampling USERS, not orders (orders from one user are correlated)."""
    nt, nc = len(t_num), len(c_num)
    lifts = np.empty(N_BOOT)
    for b in range(N_BOOT):
        it = RNG.integers(0, nt, nt)
        ic = RNG.integers(0, nc, nc)
        rt = t_num[it].sum() / t_den[it].sum()
        rc = c_num[ic].sum() / c_den[ic].sum()
        lifts[b] = 100 * (rt / rc - 1)
    return np.percentile(lifts, [2.5, 97.5])


def boot_ratio_diff(t_num, t_den, c_num, c_den):
    """95% CI and two-sided p for the difference of ratio metrics (t - c)."""
    nt, nc = len(t_num), len(c_num)
    diffs = np.empty(N_BOOT)
    for b in range(N_BOOT):
        it = RNG.integers(0, nt, nt)
        ic = RNG.integers(0, nc, nc)
        diffs[b] = t_num[it].sum() / t_den[it].sum() - c_num[ic].sum() / c_den[ic].sum()
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    p = 2 * min((diffs <= 0).mean(), (diffs >= 0).mean())
    return lo, hi, max(p, 1 / N_BOOT)


# ---------------------------------------------------------------- checks
def randomisation_checks(u):
    rows = []
    n_t = (u.experiment_group == "free_delivery").sum()
    n_c = (u.experiment_group == "control").sum()
    # 1. Sample ratio mismatch: is a 21,098 / 20,902 split plausible for 50/50?
    p_srm = stats.chisquare([n_t, n_c]).pvalue
    rows.append(["Sample ratio (50/50 expected)", f"{n_t:,} vs {n_c:,}", f"{100*n_t/(n_t+n_c):.2f}% free", p_srm])
    # 2. City mix
    ct = pd.crosstab(u.city, u.experiment_group)
    p_city = stats.chi2_contingency(ct).pvalue
    mix = ", ".join(f"{c}: {100*ct.loc[c,'free_delivery']/ct.free_delivery.sum():.1f}/{100*ct.loc[c,'control']/ct.control.sum():.1f}%"
                    for c in ct.index)
    rows.append(["City mix (free/control)", mix, "", p_city])
    # 3. Pre-launch behaviour and tenure: should not differ
    t, c = u[u.experiment_group == "free_delivery"], u[u.experiment_group == "control"]
    for col, label in [("tenure_days", "Tenure at launch (days)"),
                       ("pre_orders", "Pre-launch orders per user (wk 1-8)"),
                       ("pre_gmv", "Pre-launch GMV per user (wk 1-8)")]:
        d, lo, hi, p = welch(t[col], c[col])
        rows.append([label, f"{t[col].mean():.2f} vs {c[col].mean():.2f}", f"diff {d:+.2f} [{lo:+.2f}, {hi:+.2f}]", p])
    return pd.DataFrame(rows, columns=["check", "free_vs_control", "detail", "p_value"])


# ---------------------------------------------------------------- effects
def effects(u, con):
    t = u[u.experiment_group == "free_delivery"]
    c = u[u.experiment_group == "control"]
    rows = []

    # Conversion: % of assigned users with >= 1 night order (two-proportion z-test)
    pt, pc = (t.night_orders > 0).mean(), (c.night_orders > 0).mean()
    se = np.sqrt(pt * (1 - pt) / len(t) + pc * (1 - pc) / len(c))
    se0 = np.sqrt(((t.night_orders > 0).sum() + (c.night_orders > 0).sum()) / (len(t) + len(c))
                  * (1 - ((t.night_orders > 0).sum() + (c.night_orders > 0).sum()) / (len(t) + len(c)))
                  * (1 / len(t) + 1 / len(c)))
    p = 2 * stats.norm.sf(abs(pt - pc) / se0)
    rows.append(["Conversion: % users with a night order", 100 * pt, 100 * pc,
                 100 * (pt - pc), 100 * (pt - pc - 1.96 * se), 100 * (pt - pc + 1.96 * se),
                 100 * (pt / pc - 1), p])

    # Frequency per assigned user (Q12) — Welch on per-user counts; lift CI by bootstrap
    d, lo, hi, p = welch(t.night_orders, c.night_orders)
    rows.append(["Night orders per assigned user", t.night_orders.mean(), c.night_orders.mean(),
                 d, lo, hi, 100 * (t.night_orders.mean() / c.night_orders.mean() - 1), p])

    # Frequency among users who ordered at night (not randomised: descriptive)
    ta, ca = t[t.night_orders > 0], c[c.night_orders > 0]
    d, lo, hi, p = welch(ta.night_orders, ca.night_orders)
    rows.append(["Night orders per night-active user (descriptive)", ta.night_orders.mean(), ca.night_orders.mean(),
                 d, lo, hi, 100 * (ta.night_orders.mean() / ca.night_orders.mean() - 1), p])

    # AOV of night orders: ratio sum(gmv)/sum(orders), CI by resampling users
    aov_t = t.night_gmv.sum() / t.night_orders.sum()
    aov_c = c.night_gmv.sum() / c.night_orders.sum()
    lo, hi, p = boot_ratio_diff(t.night_gmv.values, t.night_orders.values, c.night_gmv.values, c.night_orders.values)
    rows.append(["Night AOV (GMV per order)", aov_t, aov_c, aov_t - aov_c, lo, hi, 100 * (aov_t / aov_c - 1), p])

    # Margin per night order before the fixed store cost
    m_t = t.night_cm.sum() / t.night_orders.sum()
    m_c = c.night_cm.sum() / c.night_orders.sum()
    lo, hi, p = boot_ratio_diff(t.night_cm.values, t.night_orders.values, c.night_cm.values, c.night_orders.values)
    rows.append(["Night CM per order, before store cost", m_t, m_c, m_t - m_c, lo, hi, 100 * (m_t / m_c - 1), p])

    # Margin per assigned user: night, day, and total (before store cost)
    for col, label in [("night_cm", "Night CM per assigned user (before store cost)"),
                       ("day_orders", "Day orders per assigned user (spill-over)"),
                       ("day_cm", "Day CM per assigned user")]:
        d, lo, hi, p = welch(t[col], c[col])
        rows.append([label, t[col].mean(), c[col].mean(), d, lo, hi, 100 * (t[col].mean() / c[col].mean() - 1), p])
    tot_t, tot_c = t.night_cm + t.day_cm, c.night_cm + c.day_cm
    d, lo, hi, p = welch(tot_t, tot_c)
    rows.append(["Total CM per assigned user (before store cost)", tot_t.mean(), tot_c.mean(), d, lo, hi,
                 100 * (tot_t.mean() / tot_c.mean() - 1), p])

    res = pd.DataFrame(rows, columns=["metric", "free_delivery", "control", "diff", "ci_low", "ci_high", "lift_pct", "p_value"])

    # Bootstrap CI for the headline lift in night orders per user
    ones_t, ones_c = np.ones(len(t)), np.ones(len(c))
    lift_ci = boot_ratio_lift(t.night_orders.values.astype(float), ones_t, c.night_orders.values.astype(float), ones_c)
    return res, lift_ci


def novelty(con):
    """Weekly night orders per assigned user by group, weeks 9-16."""
    wk = con.sql("""
        WITH w AS (
            SELECT week_no, experiment_group, count(*) AS night_orders
            FROM delivered WHERE since_launch AND is_night GROUP BY ALL
        ),
        u AS (SELECT experiment_group, count(*) AS users FROM assignment GROUP BY ALL)
        SELECT week_no, experiment_group, night_orders, users, night_orders / users AS per_user
        FROM w JOIN u USING (experiment_group) ORDER BY week_no, experiment_group
    """).df()
    piv = wk.pivot(index="week_no", columns="experiment_group", values="per_user")
    piv["lift_pct"] = 100 * (piv.free_delivery / piv.control - 1)
    # per-user weekly counts -> CI per week (Welch)
    per_user = con.sql("""
        SELECT a.customer_id, a.experiment_group, w.week_no,
               count(d.order_id) AS n
        FROM assignment a
        CROSS JOIN (SELECT DISTINCT week_no FROM delivered WHERE since_launch) w
        LEFT JOIN delivered d ON d.customer_id = a.customer_id AND d.week_no = w.week_no
                              AND d.is_night AND d.since_launch
        GROUP BY ALL
        ORDER BY a.customer_id, w.week_no
    """).df()
    lo, hi, pv = [], [], []
    for wk_no in piv.index:
        x = per_user[per_user.week_no == wk_no]
        tt = x[x.experiment_group == "free_delivery"].n
        cc = x[x.experiment_group == "control"].n
        d, l, h, p = welch(tt, cc)
        lo.append(100 * l / cc.mean()); hi.append(100 * h / cc.mean()); pv.append(p)
    piv["lift_ci_low"], piv["lift_ci_high"], piv["p_value"] = lo, hi, pv
    # Trend in the lift: slope of weekly lift vs week (negative = fading novelty)
    slope = stats.linregress(piv.index, piv.lift_pct)
    # Trend in the control group itself (is night demand growing for everyone?)
    ctrl_slope = stats.linregress(piv.index, piv.control)
    return piv.reset_index(), slope, ctrl_slope


def main():
    con = duckdb.connect(str(ROOT / "zippto.duckdb"), read_only=True)
    u = load_user_table(con)
    checks = randomisation_checks(u)
    res, lift_ci = effects(u, con)
    wk, slope, ctrl_slope = novelty(con)
    con.close()

    checks.to_csv(OUT / "exp_randomisation_checks.csv", index=False)
    res.to_csv(OUT / "exp_effects.csv", index=False)
    wk.to_csv(OUT / "exp_weekly_novelty.csv", index=False)
    summary = pd.DataFrame([
        ["night_orders_per_user_lift_pct_ci_low", lift_ci[0]],
        ["night_orders_per_user_lift_pct_ci_high", lift_ci[1]],
        ["weekly_lift_slope_pp_per_week", slope.slope],
        ["weekly_lift_slope_p", slope.pvalue],
        ["control_weekly_night_orders_slope", ctrl_slope.slope],
        ["control_weekly_slope_p", ctrl_slope.pvalue],
    ], columns=["item", "value"])
    summary.to_csv(OUT / "exp_summary.csv", index=False)

    pd.set_option("display.width", 220)
    print("\n== Randomisation checks\n", checks.to_string(index=False))
    print("\n== Effects (free_delivery vs control, since launch)\n", res.round(4).to_string(index=False))
    print(f"\nLift in night orders per user, 95% bootstrap CI: [{lift_ci[0]:.2f}%, {lift_ci[1]:.2f}%]")
    print("\n== Weekly novelty check\n", wk.round(4).to_string(index=False))
    print(f"Lift slope: {slope.slope:+.2f} pp/week (p={slope.pvalue:.3f}); "
          f"control trend: {ctrl_slope.slope:+.4f} orders/user/week (p={ctrl_slope.pvalue:.3f})")


if __name__ == "__main__":
    main()
