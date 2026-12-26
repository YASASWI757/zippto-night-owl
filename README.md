# Zippto Night Owl: do night orders pay?

India AI Open, Round 2, Data Analyst (Build). Midnight-to-4 AM delivery launched in 4 cities on 28 Sep 2026, and the delivery fee was waived for a random half of users. This repo cleans 16 weeks of orders, builds night unit economics, answers the 12 questions, reads out the experiment, and recommends what to do.

**Deliverables**

| What | Where |
|---|---|
| Report (M1–M7 + bonus, 12 answers with queries) | [`report/report.pdf`](report/report.pdf) |
| One-page CFO memo (M6) | [`report/cfo_memo.pdf`](report/cfo_memo.pdf) |
| Answer table with the exact SQL | [`outputs/answer_table.md`](outputs/answer_table.md) |
| Live dashboard (Streamlit) | <https://zippto-night-owl-9wuttjverzoefpbiuietzf.streamlit.app/> |
| SQL | [`sql/`](sql/) |

**Headline.** Night orders lose ₹21.52 each after the fixed night store cost; day orders make ₹97.17. Free night delivery raised night orders per user by 14.9%, but the lift faded from +37% to 0% over 8 weeks and cut contribution by ₹7.47 per user. Recommendation: keep nights in Bengaluru and Mumbai with the ₹25 fee, end free delivery, and pause Gurugram and Hyderabad.

## Repo layout

```
data/                  raw files exactly as provided (orders.csv, costs, dimensions, questions.md)
sql/01_clean.sql       load + clean: city spellings, UTC→IST, dedup, test orders, refunds, store-nights
sql/02_questions.sql   the 12 questions and the unit-economics tables, one "-- name:" block each
sql/03_checks.sql      10 sanity checks behind the cleaning decisions
src/experiment.py      experiment readout: randomisation checks, effects with CIs, novelty by week
src/bonus.py           day spill-over (DiD), 4-week forecast, pricing scenarios per city
src/charts.py          the PNG charts used in the report
run_pipeline.py        runs everything above and writes outputs/
app.py                 Streamlit dashboard (reads outputs/)
outputs/               every result as CSV, cleaned orders as parquet, answer_table.md
report/                report + memo (markdown source, PDFs, charts, build script)
```

## Reproduce

```bash
pip install -r requirements.txt
python run_pipeline.py          # builds zippto.duckdb and everything in outputs/ (about 1 minute)
streamlit run app.py            # dashboard on http://localhost:8501
bash report/build_pdfs.sh       # optional: rebuild the PDFs (needs pandoc + Chrome)
```

## Definitions used

- **Night** = order placed 00:00–03:59:59 IST; everything else is day.
- **Since launch** = on or after 28 Sep 2026 00:00 IST (week 9; week 1 starts Mon 3 Aug).
- **Cleaned** = duplicates removed, test orders removed, cities standardised, timestamps in IST, delivered orders only. Refunds are attributed to the original order.
- **Contribution margin** = 22% × (GMV − discount) + delivery fee − rider cost (by IST hour) − ₹7 packaging − night store cost (₹2,300 per night-enabled store per night, every store-night since launch, charged to night orders).
