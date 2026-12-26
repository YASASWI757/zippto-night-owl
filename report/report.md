---
title: "Zippto Night Owl: do night orders pay?"
subtitle: "Data quality, unit economics, the 12 questions and the free-delivery experiment"
---

## Summary

**Night orders lose money today: −₹21.52 per order since launch**, against +₹97.17 per day order. A night order covers its rider and packaging cost (+₹48.71 each), but the fixed ₹2,300 per store per night adds ₹70.23 per order at today's volume of 32.7 orders per store-night. Covering that fixed cost would take 47 orders per store-night.

**Free night delivery does not fix this.** Night orders per assigned user rose 14.9% (95% CI 9.9% to 19.9%). The lift was a novelty effect: +37% in week 9, fading to 0% by week 16. Each free order also gives up the ₹25 fee. Net of everything, free delivery *lowered* contribution by ₹7.47 per assigned user over 8 weeks (p = 0.02).

**The CFO and Growth are both partly right.** As run, nights burn cash, and the subsidy builds no lasting habit. But night orders add to day orders rather than replacing them, and night customers come back (85.7% order again). Bengaluru and Mumbai run 40 to 45 orders per store-night and break even once the fee is charged.

**Recommendation:** keep nights in **Bengaluru and Mumbai with the ₹25 fee**, **end free delivery**, and **pause nights in Gurugram and Hyderabad**. These run about 23 orders per store-night and lose ₹44 to ₹48 per order even with the fee. On the last 8 weeks' data this moves the night P&L from −₹6.3 lakh to about +₹0.7 lakh per 8 weeks.

Everything below is reproducible with `python run_pipeline.py`. The SQL is in `sql/`, the statistics in `src/`, and the dashboard in `app.py`.

## M1. Data quality

Raw file: **340,249 rows** in `orders.csv`. Each issue was found by profiling every column, then confirmed with a check query in `sql/03_checks.sql`.

| # | Issue | How it was found | Rows affected | Fix | Rows after |
|---|---|---|---|---|---|
| 1 | **City spellings**: 13 spellings of 4 cities (Bombay, mumbai, BLR, Bangalore, "bengaluru " with a trailing space, Gurgaon, gurugram, Hyd, "hyderabad ") | value counts of `city` | 102,359 | trim, lower-case, map to Bengaluru / Mumbai / Gurugram / Hyderabad | 340,249 |
| 2 | **UTC and IST mixed**: `legacy_pos` rows are ISO UTC (`2026-08-24T13:17:47Z`); `app` rows are IST (`2026-11-10 18:02:19`) | timestamp format vs `source_system`: a perfect 1-to-1 match | 102,224 | UTC + 5h30m → IST | 340,249 |
| 3 | **Duplicates**: 3,702 `order_id`s appear exactly twice. Of these, 1,547 pairs are the same order from both systems (UTC vs IST copy), 1,022 differ only in city spelling, and 1,133 are exact copies | `order_id` counts, then a per-column comparison within each pair | 3,702 removed | after fixes 1 and 2, every pair was identical on every column (check C2 = 0), so one copy was kept (the `app` copy where the pair spans both systems) | 336,547 |
| 4 | **Test orders**: `is_test = True`, customer `C_TEST_QA`, `order_id` starting with `T`. All three flags mark the same rows | crosstab of the three flags | 900 removed (917 before dedup; 17 test rows were also duplicates) | dropped | 335,647 |
| 5 | **Refunds as negative rows**: status `REFUNDED`, id = original + `-R`, negative GMV, timestamp about 6h after the order | `status` and `order_id` pattern; every refund links to one delivered order (C5) and none exceeds its order (C6) | 10,005 | moved to a `refunds` table and attributed to the **original order's** time, city and slot, never the refund row's own time | 325,642 |
| 6 | **Cancelled orders** | `status` | 8,661 | excluded from "delivered" | **316,981 delivered** |

**Why the UTC fix matters for a midnight window.** 00:00–04:00 IST is 18:30–22:30 UTC. Without the fix, 8,769 genuine night orders since launch (all from `legacy_pos`) look like evening orders, and 3,302 morning orders look like night orders. Night volume would read 23,876 instead of 29,343 (−19%).

**A trap avoided.** The first profile seemed to show 1,473 night orders before launch, 640 night orders at day-only stores, and 163 orders with discount larger than GMV. All of these were refund rows: their own timestamp is 6 hours after the order, and their GMV is negative. Once refunds were split out and attributed to the original order, the cleaned data has **zero** pre-launch night orders, **zero** night orders at non-night stores and **zero** discounts above GMV (check C7).

**Other checks that passed:** every order's store, rider-cost hour and (non-test) customer joins (C10); the city on the order always matches the store's and the customer's city; there are no orders between 04:00 and 05:59 IST; all 896 store-nights since launch had at least one order (C9).

## M2. Unit economics

Formula from `cost_sheet.json`, per delivered order:

```
net revenue  = 22% × (GMV − discount) + delivery fee
contribution = net revenue − rider cost(IST hour) − ₹7 packaging − night store cost
night store cost = ₹2,300 × 16 night-enabled stores × 56 nights (28 Sep–22 Nov) = ₹20,60,800,
                   charged to night orders only, every store-night counted
```

**Margin per order by hour band, since launch**

| Hour band (IST) | Orders | GMV | Discount | Net revenue | Rider | Packaging | Store | **CM / order** |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Night 00–04 | 29,343 | 475.08 | 10.84 | 113.71 | 58.00 | 7.00 | 70.23 | **−21.52** |
| Morning 04–12 | 30,545 | 573.51 | 11.63 | 138.61 | 34.00 | 7.00 | 0 | **97.61** |
| Afternoon 12–17 | 39,435 | 579.37 | 11.73 | 139.88 | 34.00 | 7.00 | 0 | **98.88** |
| Evening 17–22 | 59,747 | 573.48 | 11.77 | 138.58 | 34.00 | 7.00 | 0 | **97.58** |
| Late 22–24 | 14,656 | 575.48 | 11.74 | 139.02 | 42.00 | 7.00 | 0 | **90.02** |

![](fig1_margin_by_city.png)

**Night margin by city, since launch** (each city has 4 night stores, so ₹5,15,200 of store cost)

| City | Night orders | Orders per store-night | CM before store | Store / order | **CM / night order** | Night CM total |
|---|---:|---:|---:|---:|---:|---:|
| Hyderabad | 5,061 | 22.6 | 49.65 | 101.80 | **−52.14** | −₹2,63,896 |
| Gurugram | 5,239 | 23.4 | 47.68 | 98.34 | **−50.65** | −₹2,65,380 |
| Mumbai | 8,973 | 40.1 | 48.01 | 57.42 | **−9.41** | −₹84,422 |
| Bengaluru | 10,070 | 45.0 | 49.39 | 51.16 | **−1.77** | −₹17,816 |

**Are night orders margin-positive? No.** They are positive before the store cost (+₹48.71) and negative after it (−₹21.52). Three things drive this:

- the rider costs ₹58 against ₹34 by day;
- the basket is ₹100 smaller (₹475 vs ₹575), so the 22% goods margin is smaller;
- a fixed ₹2,300 per store-night is spread over only about 33 orders.

The problem is **volume per store**, not price per order. Break-even is 2,300 ÷ 48.71 = **47 orders per store-night** at today's mixed pricing, or 37 if every night order paid the ₹25 fee. Bengaluru (45) and Mumbai (40) are close to that. Gurugram and Hyderabad (about 23) are far from it. Across all 4 cities, nights lost **₹6,31,513** over 56 nights while days earned ₹1.40 crore.

**Sensitivity.** The cost-sheet formula ignores refunds. Night refunds run ₹12.92 per order, against ₹10.42 by day. Counting refunds as lost cash makes nights about ₹13 per order worse, so the conclusion does not change.

## M3. The 12 questions

Answers on cleaned, delivered orders. The query for each answer is in the appendix and in `sql/02_questions.sql`. Every answer was re-computed with separate pandas code that shares nothing with the SQL, and all 12 matched.

| # | Question | Answer |
|---|---|---|
| 1 | Delivered orders after cleaning (16 weeks) | **316,981** |
| 2 | Net GMV by city since launch, ranked | **1. Bengaluru ₹3,21,23,772 · 2. Mumbai ₹2,91,64,027 · 3. Gurugram ₹1,70,17,373 · 4. Hyderabad ₹1,68,15,853** |
| 3 | Share of orders since launch at night | **16.89%** (29,343 of 173,726) |
| 4 | AOV (GMV) since launch | **Night ₹475.08 · Day ₹575.30** |
| 5 | On-time % since launch | **Night 80.31% · Day 66.58%** (night promises 15 min, day 10 min) |
| 6 | Contribution margin per order since launch | **Night −₹21.52 · Day +₹97.17** |
| 7 | City with the most negative CM per night order | **Hyderabad, −₹52.14** (Gurugram −₹50.65) |
| 8 | Night repeat rate | **85.72%** (7,687 of 8,968 night customers placed 2+) |
| 9 | Refund rate (refunded GMV / GMV) since launch | **Night 2.72% · Day 1.81%** |
| 10 | Duplicate rows removed | **3,702** (17 of them test rows, 123 refund rows) |
| 11 | Raw rows stamped in UTC | **102,224** (all `legacy_pos`) |
| 12 | Night orders per assigned user since launch, and lift | **Free delivery 0.7467 · Control 0.6501 · lift +14.85%** |

## M4. Experiment readout: free night delivery vs control

**Design.** All 42,000 customers were randomised on 28 Sep. The free-delivery group paid ₹0 on night orders and control paid ₹25; day orders cost ₹15 for both. The data confirm the treatment was applied exactly that way: every night order in each group carries the right fee. The analysis unit is the **assigned user** (intention-to-treat): users with no night order count as zero, so the two groups stay comparable.

**Randomisation checks**

| Check | Free vs control | p |
|---|---|---:|
| Sample ratio (50/50 expected) | 21,098 vs 20,902 (50.23%) | 0.34 |
| City mix | within 0.5 pp in every city | 0.49 |
| Pre-launch orders per user (weeks 1–8) | 3.41 vs 3.41 | 0.83 |
| Pre-launch GMV per user (weeks 1–8) | ₹1,962 vs ₹1,973 | 0.53 |
| Tenure at launch | 253.6 vs 256.6 days | 0.009 |

The groups are balanced on everything that predicts ordering. Tenure differs by 3 days on a mean of 255 (about 1%). That is statistically detectable with 42,000 users but too small to matter, since pre-launch ordering is identical.

**Effects since launch (8 weeks), 95% CI**

| Metric | Free | Control | Difference [95% CI] | Lift | p |
|---|---:|---:|---|---:|---:|
| Conversion: % users with a night order | 21.53% | 21.18% | +0.35 pp [−0.43, +1.14] | +1.7% | 0.38 |
| **Night orders per assigned user** | 0.747 | 0.650 | +0.097 [+0.067, +0.126] | **+14.9%** [+9.9%, +19.9%] | <0.001 |
| Night orders per night-active user (descriptive) | 3.47 | 3.07 | +0.40 | +13.0% | <0.001 |
| Night AOV | ₹475.54 | ₹474.54 | +₹0.99 [−4.04, +6.28] | +0.2% | 0.70 |
| Night CM per order, before store cost | ₹37.26 | ₹61.99 | −₹24.73 [−25.92, −23.57] | −39.9% | <0.001 |
| Night CM per assigned user, before store cost | ₹27.82 | ₹40.30 | −₹12.48 [−14.16, −10.80] | −31.0% | <0.001 |
| Day orders per assigned user (spill-over) | 3.454 | 3.421 | +0.033 [−0.026, +0.091] | +1.0% | 0.28 |
| **Total CM per assigned user, before store cost** | ₹364.37 | ₹371.84 | **−₹7.47** [−13.77, −1.16] | −2.0% | 0.02 |

*Methods.* The conversion test is a two-proportion z-test. Per-user metrics use Welch's t-test. Ratio metrics (AOV, CM per order) and the % lift use a bootstrap that resamples users, because one user's orders are correlated (2,000 resamples, fixed seed).

**Reading.** Free delivery does not bring in new night customers: conversion is flat. It makes existing night customers order a little more often, with the same basket size. Each of those orders gives up the ₹25 fee. The extra volume (+0.097 orders × about ₹62) recovers only about ₹6 of the roughly ₹19 per user given up in fees. There is no halo onto day orders.

![](fig2_weekly_lift.png)

**Novelty check.** The lift falls by 4.3 pp per week (p = 0.002): +37% and +27% in the first two weeks, about +10–14% in weeks 11–14, +7% in week 15 (CI includes 0) and 0% in week 16. Control-group night ordering is flat across the 8 weeks (p = 0.23), so the fade is not caused by a change in baseline demand. **The 8-week average of +14.9% overstates the lasting effect, which by the end is close to zero.**

**Could the result be wrong?**

- Interference: both groups share riders and stores, so free-delivery volume could have slowed control deliveries. Night on-time % is the same in both groups (80.3% vs 80.3%) and so are delivery minutes (12.5 vs 12.5). No sign of this.
- The tenure imbalance is tiny, and pre-period behaviour matches.
- Eight weeks is short. A late rebound cannot be ruled out, but week 16 shows no effect.
- The sample is customers who existed at launch, so new customers attracted by free nights are not measured. Conversion among existing users did not move, which makes a big acquisition effect unlikely.
- Results are per assigned user (ITT). The effect on users who actually saw the offer is larger, but the business decision is about offering it to everyone, which is what ITT measures.

## M5. Dashboard

Streamlit app (`app.py`), live at: **<https://zippto-night-owl-9wuttjverzoefpbiuietzf.streamlit.app/>**. Code: <https://github.com/YASASWI757/zippto-night-owl>.

- **Filters:** city, hour band, week range, experiment group, and night/day.
- **Headline numbers:** orders, GMV, AOV, margin per order, repeat rate and on-time %.
- **Drill-down:** city → store → orders by hour.
- **Other tabs:** the margin waterfall and pricing scenarios, the experiment with weekly lift and CIs, the cleaning log, and the 12 answers.
- **Ask the data:** turns a plain-English question into SQL and shows the SQL.

Each night order carries its own share of the store cost (₹2,300 ÷ that store-night's orders), so margin stays correct under any filter.

## M6. CFO memo

See the one-page memo `report/cfo_memo.pdf`.

## M7. AI judgment

**Where AI helped.** I used an AI assistant (Claude) to draft:

- the DuckDB SQL for cleaning and the 12 questions;
- the experiment statistics;
- the Streamlit app and the report.

The decisions are mine and I can defend them: dedup after fixing time and city, attributing refunds to the original order, intention-to-treat, and counting every store-night.

**How I checked it.**

- I recomputed all 12 answers with independent pandas code; every number matched.
- I re-ran the full pipeline from a fresh unzip on my own laptop and compared every result file with the original run (finding 4 below).
- I removed each cleaning step on purpose and watched the answers move: without the UTC fix, night orders since launch fall from 29,343 to 23,876 and night margin looks ₹13 worse.
- Ten check queries (`sql/03_checks.sql`) test each cleaning assumption, for example that the duplicate pairs are identical after the fixes, and that refunds link to delivered orders.
- I reconciled totals: the per-order store-cost shares add up exactly to 16 × 56 × ₹2,300.
- I read every chart.

**Where it was wrong.**

1. *The first data profile misread refund rows as real orders.* It reported 1,473 "night orders before launch", 640 "night orders at day-only stores" and 163 "discounts above GMV". Taken at face value, these would have led to deleting or "fixing" valid rows. They were refund rows with their own later timestamps and negative GMV. The fix was to attribute each refund to its original order.
2. *The first hour-band table had a "04–07" band.* Its rider cost showed ₹34, although the rate card says ₹42 for 04:00–05:59. The data has no orders between 04:00 and 05:59 at all, so the band label was misleading. I relabelled the bands.
3. *The bootstrap CI changed between two runs.* DuckDB returns rows in no fixed order, so the seeded resampling drew different users each time. I added `ORDER BY` so results are reproducible.
4. *The same fix was missing in the bonus code.* When I re-ran the whole pipeline from a fresh unzip on my own laptop and compared all 28 result files with the original run, 27 matched exactly but the bonus B1 confidence interval did not (−0.01421 vs −0.01430). The AI had fixed the row order in `experiment.py` but not in `bonus.py`. After the same `ORDER BY` fix, two runs give identical files. The rounded figure in this report did not change.

## Bonus

**B1. Do night users order more during the day too? No.** Customers who became night users placed 0.432 day orders a week before launch and 0.430 after. Everyone else went from 0.425 to 0.430. The difference-in-differences is −0.007 day orders a week [−0.014, +0.001], about zero. The experiment agrees: free night delivery did not change day orders (+1.0%, p = 0.28). Night orders are **additional** to day orders (day volume held steady after launch), but they do not lift day ordering either.

**B2. Four-week night demand forecast.** The model is Holt-Winters with a damped trend and weekly seasonality. In a back-test on the last 14 nights its error (MAPE) was 3.1%, against 3.9% for a same-weekday-last-week baseline. It forecasts **about 14,160 night orders over the next 28 nights (about 3,540 a week, about 506 a night)**, with an 80% interval of about ±6% per night. That is down from 546 a night on average since launch, because the novelty boost has worn off. This assumes the current 50/50 pricing. With the fee for everyone, expect about 7% fewer (control-group rate).

![](fig3_forecast.png)

**B3. Ask the data.** The dashboard tab turns questions like *"repeat rate night by city"* or *"margin per order day Gurugram week 12"* into SQL over the cleaned table, and shows the SQL so the answer can be checked. It is rule-based rather than an AI model, so it is predictable and free to run.
