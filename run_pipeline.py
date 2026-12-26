"""
run_pipeline.py — builds everything from the raw files.

    python run_pipeline.py

1. Runs sql/01_clean.sql   -> cleaned tables inside zippto.duckdb
2. Runs sql/03_checks.sql  -> prints each sanity check
3. Runs every "-- name:" block of sql/02_questions.sql and saves each
   result to outputs/<name>.csv
4. Writes outputs/answer_table.md (answer + the exact SQL for each question)
5. Exports the cleaned delivered orders to outputs/delivered_clean.parquet
   (the Streamlit dashboard reads this file)
6. Runs the experiment analysis (src/experiment.py) and the bonus
   (src/bonus.py)
"""
import re
from pathlib import Path

import duckdb

ROOT = Path(__file__).parent
OUT = ROOT / "outputs"
OUT.mkdir(exist_ok=True)


def split_named_blocks(sql_text):
    """Return [(name, sql)] for every block that starts with '-- name: x'."""
    blocks = re.split(r"^-- name: (\S+)\s*$", sql_text, flags=re.M)
    # re.split gives [preamble, name1, body1, name2, body2, ...]
    return [(blocks[i], blocks[i + 1].strip().rstrip(";")) for i in range(1, len(blocks), 2)]


def main():
    con = duckdb.connect(str(ROOT / "zippto.duckdb"))

    # 1. cleaning (one script, many statements)
    con.execute((ROOT / "sql/01_clean.sql").read_text())
    print(con.sql("SELECT * FROM cleaning_log ORDER BY step"))
    con.sql("SELECT * FROM cleaning_log ORDER BY step").df().to_csv(OUT / "cleaning_log.csv", index=False)

    # 2. checks: split on ';' at end of line, run each SELECT
    print("\nSanity checks")
    for stmt in (ROOT / "sql/03_checks.sql").read_text().split(";\n"):
        if "SELECT" in stmt:
            title = next(l for l in stmt.splitlines() if l.startswith("-- C"))
            print(f"{title}\n   {con.sql(stmt).fetchall()}")

    # 3. questions + unit economics
    results = {}
    for name, sql in split_named_blocks((ROOT / "sql/02_questions.sql").read_text()):
        df = con.sql(sql).df()
        df.to_csv(OUT / f"{name}.csv", index=False)
        results[name] = (df, sql)
        print(f"\n== {name}\n{df.to_string(index=False)}")

    # 4. answer table in markdown
    write_answer_table(results)

    # 5. cleaned data for the dashboard
    # Each night order carries its share of the 2,300 store-night cost:
    # 2,300 / (night orders of that store on that night). Summed over orders
    # this equals the total store cost, because no store-night had zero
    # orders (check C9), so margin stays correct under any dashboard filter.
    con.sql("""
        COPY (SELECT d.order_id, d.customer_id, d.store_id, d.city, d.created_ist, d.order_date,
                     d.order_hour, d.is_night, d.since_launch, d.week_no, d.hour_band, d.gmv,
                     d.discount, d.delivery_fee, d.promo_code, d.promised_minutes,
                     d.delivered_minutes, d.on_time, d.refund_amount, d.experiment_group,
                     d.net_revenue, d.rider_cost, d.packaging_cost, d.cm_before_store,
                     coalesce(sn.store_cost / sn.night_orders, 0)        AS store_cost_alloc,
                     d.cm_before_store - coalesce(sn.store_cost / sn.night_orders, 0) AS cm
              FROM delivered d
              LEFT JOIN store_nights sn
                     ON d.is_night AND sn.store_id = d.store_id AND sn.night_date = d.order_date)
        TO 'outputs/delivered_clean.parquet' (FORMAT parquet)
    """)
    con.sql("COPY store_nights TO 'outputs/store_nights.parquet' (FORMAT parquet)")
    con.sql("COPY assignment TO 'outputs/assignment.parquet' (FORMAT parquet)")
    con.close()

    # 6. experiment + bonus (python, reads the duckdb file)
    import src.experiment as experiment
    import src.bonus as bonus
    import src.charts as charts
    experiment.main()
    bonus.main()
    charts.main()   # the report's PNG charts


def write_answer_table(results):
    """One-line answer per question, then the SQL that produced it."""
    r = {k: v[0] for k, v in results.items()}
    q2 = r["q02_net_gmv_by_city"]
    q4 = r["q04_aov_night_day"].set_index("slot")
    q5 = r["q05_on_time_night_day"].set_index("slot")
    q6 = r["q06_cm_per_order_night_day"].set_index("slot")
    q7 = r["q07_city_night_cm"]
    q9 = r["q09_refund_rate_night_day"].set_index("slot")
    q12 = r["q12_experiment_night_orders_per_user"].set_index("experiment_group")
    answers = {
        "q01_delivered_orders": f"{r['q01_delivered_orders'].iloc[0, 0]:,} delivered orders",
        "q02_net_gmv_by_city": "; ".join(
            f"{int(x['rank'])}. {x['city']} ₹{x['net_gmv']:,.0f}" for _, x in q2.iterrows()),
        "q03_night_share": f"{r['q03_night_share'].night_share_pct[0]}% "
                           f"({r['q03_night_share'].night_orders[0]:,} of {r['q03_night_share'].orders_since_launch[0]:,})",
        "q04_aov_night_day": f"Night ₹{q4.loc['night','aov_gmv']:.2f}; Day ₹{q4.loc['day','aov_gmv']:.2f}",
        "q05_on_time_night_day": f"Night {q5.loc['night','on_time_pct']}%; Day {q5.loc['day','on_time_pct']}%",
        "q06_cm_per_order_night_day": f"Night ₹{q6.loc['night','cm_per_order']:.2f}; Day ₹{q6.loc['day','cm_per_order']:.2f}",
        "q07_city_night_cm": f"{q7.city[0]} (₹{q7.cm_per_night_order[0]:.2f} per night order)",
        "q08_night_repeat_rate": f"{r['q08_night_repeat_rate'].night_repeat_rate_pct[0]}% "
                                 f"({r['q08_night_repeat_rate'].repeat_customers[0]:,} of {r['q08_night_repeat_rate'].night_customers[0]:,})",
        "q09_refund_rate_night_day": f"Night {q9.loc['night','refund_rate_pct']}%; Day {q9.loc['day','refund_rate_pct']}%",
        "q10_duplicates_removed": f"{r['q10_duplicates_removed'].iloc[0, 0]:,} rows",
        "q11_utc_rows": f"{r['q11_utc_rows'].iloc[0, 0]:,} rows",
        "q12_experiment_night_orders_per_user":
            f"Free delivery {q12.loc['free_delivery','night_orders_per_user']:.4f}; "
            f"Control {q12.loc['control','night_orders_per_user']:.4f}; "
            f"lift {r['q12b_lift'].lift_pct[0]}%",
    }
    lines = ["# Answer table: the 12 questions\n",
             "| # | Question | Answer |", "|---|---|---|"]
    questions = [l for l in (ROOT / "data/questions.md").read_text().splitlines() if re.match(r"^\d+\. ", l)]
    for i, (key, ans) in enumerate(answers.items()):
        q = re.sub(r"^\d+\. ", "", questions[i]).replace("**", "")
        lines.append(f"| {i+1} | {q} | {ans} |")
    lines.append("\n## Queries\n")
    for i, key in enumerate(answers):
        lines.append(f"### Q{i+1} `{key}`\n\n```sql\n{results[key][1]}\n```\n")
        if key == "q12_experiment_night_orders_per_user":
            lines.append(f"```sql\n{results['q12b_lift'][1]}\n```\n")
    (OUT / "answer_table.md").write_text("\n".join(lines))


if __name__ == "__main__":
    main()
