"""
app.py — Zippto Night Owl dashboard (Streamlit).

    streamlit run app.py

Reads the cleaned files written by run_pipeline.py (outputs/*.parquet,
outputs/*.csv), so the numbers match the SQL answers exactly.
Tabs: Overview (KPIs + drill-down) · Unit economics · Experiment ·
Data quality · 12 answers · Ask the data.
"""
import re
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import streamlit as st

OUT = Path(__file__).parent / "outputs"
st.set_page_config(page_title="Zippto Night Owl", layout="wide")

# Fixed colour per entity (never by rank), from a colour-blind-checked palette
NIGHT_DAY = {"Night": "#257de0", "Day": "#f47230"}
GROUPS = {"free_delivery": "#257de0", "control": "#f47230"}
CITIES = {"Bengaluru": "#257de0", "Mumbai": "#f47230", "Gurugram": "#00b894", "Hyderabad": "#f2a600"}


@st.cache_data
def load():
    d = pd.read_parquet(OUT / "delivered_clean.parquet")
    d["slot"] = d.is_night.map({True: "Night", False: "Day"})
    return d


df_all = load()

# ------------------------------------------------------------------ filters
st.title("Zippto Night Owl: are night orders worth it?")
st.caption("Cleaned, delivered orders · 3 Aug – 22 Nov 2026 · times in IST · night = 00:00–04:00 · "
           "launch = 28 Sep (week 9). CM = 22%×(GMV−discount) + delivery fee − rider − packaging − night store cost.")

f1, f2, f3, f4, f5 = st.columns([2, 2, 2, 2, 1.4])
cities = f1.multiselect("City", sorted(df_all.city.unique()), default=sorted(df_all.city.unique()))
bands = f2.multiselect("Hour band", sorted(df_all.hour_band.unique()), default=sorted(df_all.hour_band.unique()))
weeks = f3.slider("Week", 1, 16, (9, 16), help="Week 1 starts Mon 3 Aug; launch is week 9")
groups = f4.multiselect("Experiment group", ["free_delivery", "control"], default=["free_delivery", "control"])
slot = f5.radio("Slot", ["All", "Night", "Day"], horizontal=False)

df = df_all[df_all.city.isin(cities) & df_all.hour_band.isin(bands)
            & df_all.week_no.between(*weeks) & df_all.experiment_group.isin(groups)]
if slot != "All":
    df = df[df.slot == slot]


def kpis(x):
    """The six dashboard metrics for any slice of orders."""
    if len(x) == 0:
        return dict(orders=0, gmv=0, aov=0, cm=0, repeat=0, on_time=0)
    per_cust = x.groupby("customer_id").size()
    return dict(orders=len(x), gmv=x.gmv.sum(), aov=x.gmv.mean(), cm=x.cm.sum() / len(x),
                repeat=100 * (per_cust >= 2).mean(), on_time=100 * x.on_time.mean())


tabs = st.tabs(["Overview", "Unit economics", "Experiment", "Data quality", "12 answers", "Ask the data"])

# ------------------------------------------------------------------ overview
with tabs[0]:
    k = kpis(df)
    c = st.columns(6)
    c[0].metric("Orders", f"{k['orders']:,}")
    c[1].metric("GMV", f"₹{k['gmv']/1e6:,.2f} M")
    c[2].metric("AOV", f"₹{k['aov']:,.0f}")
    c[3].metric("Margin / order", f"₹{k['cm']:,.1f}")
    c[4].metric("Repeat rate", f"{k['repeat']:.1f}%", help="Customers in this slice with 2+ orders / customers with 1+")
    c[5].metric("On-time", f"{k['on_time']:.1f}%")

    left, right = st.columns(2)
    wk = (df.groupby(["week_no", "slot"])
            .agg(orders=("order_id", "size"), cm_per_order=("cm", "mean")).reset_index())
    left.plotly_chart(px.line(wk, x="week_no", y="orders", color="slot", markers=True,
                              color_discrete_map=NIGHT_DAY, title="Orders per week",
                              labels={"week_no": "Week", "orders": "Orders", "slot": ""}),
                      width="stretch")
    right.plotly_chart(px.bar(wk, x="week_no", y="cm_per_order", color="slot", barmode="group",
                              color_discrete_map=NIGHT_DAY, title="Margin per order by week (₹)",
                              labels={"week_no": "Week", "cm_per_order": "₹ per order", "slot": ""}),
                       width="stretch")

    st.subheader("Drill-down: city → store")
    by_city = (df.groupby(["city", "slot"])
                 .apply(lambda x: pd.Series(kpis(x)), include_groups=False).reset_index())
    st.dataframe(by_city.style.format({"orders": "{:,.0f}", "gmv": "₹{:,.0f}", "aov": "₹{:,.0f}",
                                       "cm": "₹{:,.1f}", "repeat": "{:.1f}%", "on_time": "{:.1f}%"}),
                 width="stretch", hide_index=True)
    pick = st.selectbox("Open a city", sorted(df.city.unique()) if len(df) else [])
    if pick:
        s = (df[df.city == pick].groupby(["store_id", "slot"])
               .apply(lambda x: pd.Series(kpis(x)), include_groups=False).reset_index())
        st.dataframe(s.style.format({"orders": "{:,.0f}", "gmv": "₹{:,.0f}", "aov": "₹{:,.0f}",
                                     "cm": "₹{:,.1f}", "repeat": "{:.1f}%", "on_time": "{:.1f}%"}),
                     width="stretch", hide_index=True)
        hr = df[df.city == pick].groupby("order_hour").agg(orders=("order_id", "size"), cm=("cm", "mean")).reset_index()
        st.plotly_chart(px.bar(hr, x="order_hour", y="orders", hover_data={"cm": ":.1f"},
                               title=f"{pick}: orders by hour (hover for margin per order)",
                               color_discrete_sequence=["#257de0"],
                               labels={"order_hour": "Hour (IST)", "orders": "Orders", "cm": "₹ margin/order"}),
                        width="stretch")

# ------------------------------------------------------------------ unit economics
with tabs[1]:
    st.markdown("**Margin waterfall per order (since-launch orders inside the filters above)**")
    ue = df[df.since_launch]
    if len(ue):
        wf = ue.groupby("hour_band").agg(
            orders=("order_id", "size"), GMV=("gmv", "mean"), discount=("discount", "mean"),
            fee=("delivery_fee", "mean"), net_revenue=("net_revenue", "mean"),
            rider=("rider_cost", "mean"), packaging=("packaging_cost", "mean"),
            store=("store_cost_alloc", "mean"), CM=("cm", "mean")).reset_index()
        st.dataframe(wf.style.format({c: "₹{:,.2f}" for c in wf.columns if c not in ("hour_band", "orders")}
                                     | {"orders": "{:,.0f}"}), width="stretch", hide_index=True)
        cc = ue.groupby(["city", "slot"]).cm.mean().reset_index()
        fig = px.bar(cc, x="city", y="cm", color="slot", barmode="group", color_discrete_map=NIGHT_DAY,
                     title="Margin per order by city (₹) — night is below zero everywhere",
                     labels={"cm": "₹ per order", "city": "", "slot": ""})
        fig.add_hline(y=0, line_color="#666666")
        st.plotly_chart(fig, width="stretch")
    sc = pd.read_csv(OUT / "scenario_night_pnl.csv")
    st.markdown("**Night P&L over the 56 nights since launch, by pricing scenario** "
                "(scenarios scale each experiment group's per-user rates to all users)")
    st.dataframe(sc.style.format({"night_orders": "{:,.0f}", "cm_before_store": "₹{:,.0f}", "store_cost": "₹{:,.0f}",
                                  "night_cm_total": "₹{:,.0f}", "night_cm_per_order": "₹{:,.1f}"}),
                 width="stretch", hide_index=True)

# ------------------------------------------------------------------ experiment
with tabs[2]:
    eff = pd.read_csv(OUT / "exp_effects.csv")
    chk = pd.read_csv(OUT / "exp_randomisation_checks.csv")
    nov = pd.read_csv(OUT / "exp_weekly_novelty.csv")
    st.markdown("**Randomisation checks**")
    st.dataframe(chk, width="stretch", hide_index=True)
    st.markdown("**Effect of free night delivery (per assigned user, weeks 9–16, 95% CI)**")
    st.dataframe(eff.style.format({"free_delivery": "{:,.3f}", "control": "{:,.3f}", "diff": "{:+,.3f}",
                                   "ci_low": "{:+,.3f}", "ci_high": "{:+,.3f}", "lift_pct": "{:+.1f}%",
                                   "p_value": "{:.4f}"}), width="stretch", hide_index=True)
    a, b = st.columns(2)
    long = nov.melt(id_vars="week_no", value_vars=["free_delivery", "control"], var_name="group", value_name="per_user")
    a.plotly_chart(px.line(long, x="week_no", y="per_user", color="group", markers=True,
                           color_discrete_map=GROUPS, title="Night orders per assigned user, by week",
                           labels={"week_no": "Week", "per_user": "Night orders / user", "group": ""}),
                   width="stretch")
    fig = px.scatter(nov, x="week_no", y="lift_pct", error_y=nov.lift_ci_high - nov.lift_pct,
                     error_y_minus=nov.lift_pct - nov.lift_ci_low, color_discrete_sequence=["#257de0"],
                     title="Lift by week with 95% CI — the effect fades to zero",
                     labels={"week_no": "Week", "lift_pct": "Lift (%)"})
    fig.add_hline(y=0, line_color="#666666")
    b.plotly_chart(fig, width="stretch")

# ------------------------------------------------------------------ data quality
with tabs[3]:
    st.dataframe(pd.read_csv(OUT / "cleaning_log.csv"), width="stretch", hide_index=True)
    st.caption("Duplicates: 3,702 order_ids appeared twice — 1,547 were the same order in both systems "
               "(UTC vs IST), 1,022 differed only in city spelling, 1,133 were exact copies. After the fixes "
               "every pair was identical, so one copy was kept.")

# ------------------------------------------------------------------ answers
with tabs[4]:
    st.markdown((OUT / "answer_table.md").read_text())

# ------------------------------------------------------------------ ask the data
with tabs[5]:
    st.markdown("Type a question such as *night AOV in Mumbai*, *margin per order day Gurugram week 12*, "
                "*on-time night free_delivery*, *refund rate night*, *repeat rate night Bengaluru*. "
                "It is rule-based (no AI model): it reads the metric, slot, city, week and group from "
                "your words, builds SQL, and shows the SQL so you can check it.")
    q = st.text_input("Question", "margin per order night by city")

    METRICS = {  # keyword -> SQL expression
        "aov": "round(avg(gmv), 2)", "average order": "round(avg(gmv), 2)",
        "margin": "round(avg(cm), 2)", "cm": "round(avg(cm), 2)",
        "on-time": "round(100 * avg(on_time::INT), 2)", "on time": "round(100 * avg(on_time::INT), 2)",
        "refund": "round(100 * sum(refund_amount) / sum(gmv), 2)",
        "net gmv": "round(sum(gmv) - sum(refund_amount), 0)", "gmv": "round(sum(gmv), 0)",
        "repeat": "round(100 * avg((n >= 2)::INT), 2)", "orders": "count(*)",
    }

    def build_sql(text):
        t = text.lower()
        metric_key = next((k for k in METRICS if re.search(rf"\b{re.escape(k)}\b", t)), "orders")
        where = ["since_launch"] if "all weeks" not in t and not re.search(r"week \d+", t) else []
        if "night" in t: where.append("is_night")
        if re.search(r"\bday\b", t): where.append("NOT is_night")
        cs = [c for c in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"] if c.lower() in t]
        if cs: where.append("city IN (" + ", ".join(f"'{c}'" for c in cs) + ")")
        wkm = re.findall(r"week (\d+)", t)
        if wkm: where.append(f"week_no IN ({', '.join(wkm)})")
        if "free" in t: where.append("experiment_group = 'free_delivery'")
        if "control" in t: where.append("experiment_group = 'control'")
        by = []
        for word, col in [("by city", "city"), ("by week", "week_no"), ("by group", "experiment_group"),
                          ("by hour", "order_hour"), ("by band", "hour_band")]:
            if word in t: by.append(col)
        w = " AND ".join(where) or "TRUE"
        if metric_key == "repeat":  # repeat rate needs a per-customer step first
            sel = ", ".join(by + ["customer_id"])
            return (f"SELECT {', '.join(by + [METRICS[metric_key] + ' AS value'])} FROM ("
                    f"SELECT {sel}, count(*) AS n FROM orders WHERE {w} GROUP BY {sel})"
                    + (f" GROUP BY {', '.join(by)} ORDER BY {', '.join(by)}" if by else ""))
        return (f"SELECT {', '.join(by + [METRICS[metric_key] + ' AS value'])} FROM orders WHERE {w}"
                + (f" GROUP BY {', '.join(by)} ORDER BY {', '.join(by)}" if by else ""))

    sql = build_sql(q)
    st.code(sql, language="sql")
    orders = df_all  # the whole cleaned table, ignoring the filters above
    st.dataframe(duckdb.sql(sql).df(), width="stretch", hide_index=True)
