"""
src/bonus.py — bonus analyses + the scenario table used in the CFO memo.

B1. Do night users order more during the day too? (difference-in-differences)
B2. 4-week night demand forecast (Holt-Winters with weekly seasonality,
    back-tested against a seasonal-naive baseline)
S1. Scenario: night P&L per city if the fee is kept (no free delivery)
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from statsmodels.tsa.holtwinters import ExponentialSmoothing

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"


def day_spillover(con):
    """Day orders per user per week, before (wk 1-8) and after (wk 9-16)
    launch, for customers who became night users vs everyone else.
    DiD = (night users' change) - (others' change)."""
    df = con.sql("""
        WITH night_users AS (
            SELECT DISTINCT customer_id FROM delivered WHERE since_launch AND is_night
        ),
        per_user AS (
            SELECT c.customer_id,
                   c.customer_id IN (SELECT customer_id FROM night_users) AS night_user,
                   count(d.order_id) FILTER (WHERE NOT d.is_night AND NOT d.since_launch) / 8.0 AS day_per_week_pre,
                   count(d.order_id) FILTER (WHERE NOT d.is_night AND d.since_launch) / 8.0     AS day_per_week_post
            FROM customers c LEFT JOIN delivered d USING (customer_id)
            GROUP BY ALL
        )
        SELECT * FROM per_user
        ORDER BY customer_id          -- fixed row order -> reproducible bootstrap
    """).df()
    g = df.groupby("night_user")[["day_per_week_pre", "day_per_week_post"]].mean()
    g["change"] = g.day_per_week_post - g.day_per_week_pre
    g["change_pct"] = 100 * g.change / g.day_per_week_pre
    # DiD with a bootstrap CI (resample users within each group)
    rng = np.random.default_rng(7)
    a = (df[df.night_user].day_per_week_post - df[df.night_user].day_per_week_pre).values
    b = (df[~df.night_user].day_per_week_post - df[~df.night_user].day_per_week_pre).values
    did = a.mean() - b.mean()
    boots = [rng.choice(a, len(a)).mean() - rng.choice(b, len(b)).mean() for _ in range(2000)]
    lo, hi = np.percentile(boots, [2.5, 97.5])
    g = g.reset_index()
    g["users"] = df.groupby("night_user").size().values
    g.to_csv(OUT / "bonus_day_spillover.csv", index=False)
    pd.DataFrame([["did_day_orders_per_week", did, lo, hi]],
                 columns=["item", "value", "ci_low", "ci_high"]).to_csv(OUT / "bonus_day_spillover_did.csv", index=False)
    print("\n== B1 Day orders per user per week, pre vs post launch\n", g.round(3).to_string(index=False))
    print(f"DiD (night users vs others): {did:+.3f} day orders/week [{lo:+.3f}, {hi:+.3f}]")


def forecast(con):
    """Daily night orders (56 nights since launch) -> next 28 nights."""
    s = con.sql("""
        SELECT order_date, count(*) AS night_orders
        FROM delivered WHERE is_night AND since_launch
        GROUP BY order_date ORDER BY order_date
    """).df().set_index("order_date")["night_orders"].astype(float)
    s.index = pd.DatetimeIndex(s.index, freq="D")

    def fit(y):
        return ExponentialSmoothing(y, trend="add", damped_trend=True,
                                    seasonal="add", seasonal_periods=7).fit(optimized=True)

    # Back-test: train on the first 42 nights, predict the last 14
    train, test = s.iloc[:42], s.iloc[42:]
    hw = fit(train).forecast(14)
    naive = pd.Series(np.tile(train.iloc[-7:].values, 2), index=test.index)  # same weekday last week
    mape = lambda f: 100 * np.mean(np.abs(f.values - test.values) / test.values)
    print(f"\n== B2 Back-test MAPE on last 14 nights: Holt-Winters {mape(hw):.1f}%, seasonal-naive {mape(naive):.1f}%")

    # Final model on all 56 nights; 80% interval from in-sample residuals
    model = fit(s)
    fc = model.forecast(28)
    resid_sd = np.std(s - model.fittedvalues, ddof=1)
    out = pd.DataFrame({"date": fc.index.date, "forecast": fc.round(0).values,
                        "low_80": (fc - 1.28 * resid_sd).round(0).values,
                        "high_80": (fc + 1.28 * resid_sd).round(0).values})
    hist = pd.DataFrame({"date": s.index.date, "actual": s.values})
    out.to_csv(OUT / "bonus_forecast.csv", index=False)
    hist.to_csv(OUT / "bonus_forecast_history.csv", index=False)
    pd.DataFrame([["mape_holt_winters", mape(hw)], ["mape_seasonal_naive", mape(naive)],
                  ["forecast_total_28_nights", fc.sum()], ["last_28_nights_actual", s.iloc[-28:].sum()]],
                 columns=["item", "value"]).to_csv(OUT / "bonus_forecast_summary.csv", index=False)
    print(f"Next 28 nights: {fc.sum():,.0f} orders (last 28 actual {s.iloc[-28:].sum():,.0f}); "
          f"weekly: {[round(fc.iloc[i:i+7].sum()) for i in range(0, 28, 7)]}")


def scenarios(con):
    """Night P&L over the 56 nights per city, three ways:
       actual (half the users free), everyone pays the fee, everyone free.
       'Everyone pays' uses the control group's rates; 'everyone free' uses
       the treatment group's rates (both scaled to all assigned users)."""
    df = con.sql("""
        WITH users AS (
            SELECT c.city, a.experiment_group, count(*) AS users
            FROM assignment a JOIN customers c USING (customer_id) GROUP BY ALL
        ),
        nights AS (
            -- city of the CUSTOMER, so orders and users line up
            SELECT c.city, d.experiment_group, count(*) AS orders, sum(d.cm_before_store) AS cm
            FROM delivered d JOIN customers c USING (customer_id)
            WHERE d.is_night AND d.since_launch GROUP BY ALL
        ),
        store AS (SELECT city, sum(store_cost) AS store_cost FROM store_nights GROUP BY city)
        SELECT u.city, u.experiment_group, u.users, n.orders, n.cm, s.store_cost
        FROM users u JOIN nights n USING (city, experiment_group) JOIN store s USING (city)
    """).df()
    rows = []
    for city, g in df.groupby("city"):
        g = g.set_index("experiment_group")
        all_users = g.users.sum()
        store = g.store_cost.iloc[0]
        actual_orders, actual_cm = g.orders.sum(), g.cm.sum()
        for name, grp in [("actual (50/50)", None), ("everyone pays fee", "control"), ("everyone free", "free_delivery")]:
            if grp is None:
                orders, cm = actual_orders, actual_cm
            else:
                orders = g.loc[grp, "orders"] / g.loc[grp, "users"] * all_users
                cm = g.loc[grp, "cm"] / g.loc[grp, "users"] * all_users
            rows.append([city, name, orders, cm, store, cm - store, (cm - store) / orders])
    sc = pd.DataFrame(rows, columns=["city", "scenario", "night_orders", "cm_before_store", "store_cost",
                                     "night_cm_total", "night_cm_per_order"])
    tot = sc.groupby("scenario", as_index=False)[["night_orders", "cm_before_store", "store_cost", "night_cm_total"]].sum()
    tot["night_cm_per_order"] = tot.night_cm_total / tot.night_orders
    tot.insert(0, "city", "All")
    sc = pd.concat([sc, tot], ignore_index=True)
    sc.to_csv(OUT / "scenario_night_pnl.csv", index=False)
    print("\n== S1 Night P&L over 56 nights by scenario\n", sc.round(1).to_string(index=False))


def main():
    con = duckdb.connect(str(ROOT / "zippto.duckdb"), read_only=True)
    day_spillover(con)
    forecast(con)
    scenarios(con)
    con.close()


if __name__ == "__main__":
    main()
