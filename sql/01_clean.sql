-- =====================================================================
-- 01_clean.sql  —  Zippto Night Owl: load raw files and clean orders
-- Engine: DuckDB. Run from the repo root (paths are relative).
-- Every step keeps a row count so the report can show before/after.
-- =====================================================================

-- ---------- 1. Load raw files exactly as they are ----------------------
-- all_varchar = read every column as text, so nothing is silently
-- converted before we have looked at it (e.g. the two timestamp formats).
CREATE OR REPLACE TABLE raw_orders AS
SELECT * FROM read_csv('data/orders.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE stores AS
SELECT store_id, city, CAST(night_enabled AS BOOLEAN) AS night_enabled
FROM read_csv('data/stores.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE customers AS
SELECT customer_id, city, CAST(signup_date AS DATE) AS signup_date
FROM read_csv('data/customers.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE assignment AS
SELECT customer_id, experiment_group, CAST(assigned_at AS DATE) AS assigned_at
FROM read_csv('data/experiment_assignment.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE rider_cost AS
SELECT CAST(hour AS INTEGER) AS hour, CAST(rider_cost_per_order AS DOUBLE) AS rider_cost
FROM read_csv('data/cost_rider_by_hour.csv', header = true, all_varchar = true);

-- cost_sheet.json has one object; read it as a one-row table.
CREATE OR REPLACE TABLE cost_sheet AS
SELECT * FROM read_json_auto('data/cost_sheet.json');

-- ---------- 2. Standardise every raw row (no rows removed yet) --------
-- a) city: trim spaces, lower-case, then map the 13 spellings to 4 cities.
-- b) timestamp: legacy_pos rows look like 2026-08-24T13:17:47Z (UTC);
--    app rows look like 2026-11-10 18:02:19 (already IST).
--    UTC + 5h30m = IST. This matters because 00:00-04:00 IST is
--    18:30-22:30 UTC: without the shift a night order looks like a day order.
CREATE OR REPLACE TABLE std_orders AS
SELECT
    order_id,
    customer_id,
    store_id,
    rider_id,
    city AS city_raw,
    CASE lower(trim(city))
        WHEN 'bengaluru' THEN 'Bengaluru'
        WHEN 'bangalore' THEN 'Bengaluru'
        WHEN 'blr'       THEN 'Bengaluru'
        WHEN 'mumbai'    THEN 'Mumbai'
        WHEN 'bombay'    THEN 'Mumbai'
        WHEN 'gurugram'  THEN 'Gurugram'
        WHEN 'gurgaon'   THEN 'Gurugram'
        WHEN 'hyderabad' THEN 'Hyderabad'
        WHEN 'hyd'       THEN 'Hyderabad'
    END AS city,
    created_at AS created_at_raw,
    source_system,
    created_at LIKE '%Z' AS ts_was_utc,
    CASE
        WHEN created_at LIKE '%Z'
            THEN strptime(created_at, '%Y-%m-%dT%H:%M:%SZ') + INTERVAL 330 MINUTE
        ELSE strptime(created_at, '%Y-%m-%d %H:%M:%S')
    END AS created_ist,
    status,
    CAST(gmv AS DOUBLE)                    AS gmv,
    CAST(discount AS DOUBLE)               AS discount,
    CAST(delivery_fee AS DOUBLE)           AS delivery_fee,
    NULLIF(promo_code, '')                 AS promo_code,
    CAST(promised_minutes AS INTEGER)      AS promised_minutes,
    TRY_CAST(delivered_minutes AS DOUBLE)  AS delivered_minutes,   -- empty for cancelled/refund rows
    is_test = 'True'                       AS is_test
FROM raw_orders;

-- ---------- 3. Remove duplicates --------------------------------------
-- order_id is the order's key. 3,702 order_ids appear exactly twice.
-- Once city and time are standardised, the two copies are identical
-- (checked in 03_checks.sql): they are the same order sent by both
-- systems, or the same row loaded twice. We keep one copy, preferring
-- the 'app' copy (native IST) when the pair spans both systems.
CREATE OR REPLACE TABLE dedup_orders AS
SELECT * EXCLUDE (rn)
FROM (
    SELECT *,
           ROW_NUMBER() OVER (
               PARTITION BY order_id
               ORDER BY CASE WHEN source_system = 'app' THEN 0 ELSE 1 END
           ) AS rn
    FROM std_orders
)
WHERE rn = 1;

-- ---------- 4. Remove test orders -------------------------------------
-- is_test = True, customer C_TEST_QA, order ids starting with 'T' — all
-- three flags mark the same 900 rows after dedup.
CREATE OR REPLACE TABLE clean_all AS
SELECT * FROM dedup_orders
WHERE NOT is_test;

-- ---------- 5. Split refunds from orders ------------------------------
-- A refund is its own row: status REFUNDED, order_id = original id + '-R',
-- negative gmv, and a timestamp about 6 hours after the order.
-- We do NOT use the refund row's own time or city: a refund is attributed
-- to the original order (its day/night, week and city).
CREATE OR REPLACE TABLE refunds AS
SELECT
    regexp_replace(order_id, '-R$', '') AS order_id,      -- link back to the order
    -gmv                                AS refund_amount, -- stored as a positive number
    created_ist                         AS refunded_at_ist
FROM clean_all
WHERE status = 'REFUNDED';

-- ---------- 6. Delivered orders with every derived field --------------
CREATE OR REPLACE TABLE delivered AS
SELECT
    o.order_id, o.customer_id, o.store_id, o.rider_id, o.city,
    o.created_ist,
    CAST(o.created_ist AS DATE)                          AS order_date,
    hour(o.created_ist)                                  AS order_hour,
    hour(o.created_ist) < 4                              AS is_night,     -- 00:00-03:59:59 IST
    o.created_ist >= TIMESTAMP '2026-09-28 00:00:00'     AS since_launch,
    -- week 1 starts Monday 3 Aug 2026; launch week (28 Sep) is week 9
    CAST(floor(date_diff('day', DATE '2026-08-03', CAST(o.created_ist AS DATE)) / 7) AS INTEGER) + 1 AS week_no,
    CASE
        WHEN hour(o.created_ist) <  4 THEN '1 Night 00-04'
        -- (there are no orders between 04:00 and 05:59 IST in the data)
        WHEN hour(o.created_ist) < 12 THEN '2 Morning 04-12'
        WHEN hour(o.created_ist) < 17 THEN '3 Afternoon 12-17'
        WHEN hour(o.created_ist) < 22 THEN '4 Evening 17-22'
        ELSE                               '5 Late 22-24'
    END                                                  AS hour_band,
    o.gmv, o.discount, o.delivery_fee, o.promo_code,
    o.promised_minutes, o.delivered_minutes,
    o.delivered_minutes <= o.promised_minutes            AS on_time,
    coalesce(r.refund_amount, 0)                         AS refund_amount,
    s.night_enabled                                      AS store_night_enabled,
    a.experiment_group,
    -- unit economics per order (store cost is added in 02_metrics.sql,
    -- because it is a fixed cost per store-night, not per order)
    cs.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee  AS net_revenue,
    rc.rider_cost,
    cs.packaging_cost_per_order                                       AS packaging_cost,
    cs.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee
        - rc.rider_cost - cs.packaging_cost_per_order                 AS cm_before_store
FROM clean_all o
LEFT JOIN refunds    r  ON r.order_id = o.order_id
LEFT JOIN stores     s  ON s.store_id = o.store_id
LEFT JOIN assignment a  ON a.customer_id = o.customer_id
LEFT JOIN rider_cost rc ON rc.hour = hour(o.created_ist)
CROSS JOIN cost_sheet cs
WHERE o.status = 'DELIVERED';

-- ---------- 7. Store-nights: the fixed night cost ----------------------
-- Every night-enabled store pays 2,300 INR for every night since launch,
-- whether or not it got an order. 16 stores x 56 nights (28 Sep - 22 Nov).
CREATE OR REPLACE TABLE store_nights AS
WITH nights AS (
    SELECT CAST(d AS DATE) AS night_date
    FROM range(DATE '2026-09-28', DATE '2026-11-23', INTERVAL 1 DAY) t(d)
)
SELECT
    s.store_id, s.city, n.night_date,
    cs.night_store_cost_per_store_per_night_inr AS store_cost,
    count(d.order_id)                           AS night_orders
FROM stores s
CROSS JOIN nights n
CROSS JOIN cost_sheet cs
LEFT JOIN delivered d
       ON d.store_id = s.store_id
      AND d.order_date = n.night_date
      AND d.is_night
WHERE s.night_enabled
GROUP BY ALL;

-- ---------- 8. Cleaning log: rows affected by each step ---------------
CREATE OR REPLACE TABLE cleaning_log AS
SELECT 1 AS step, 'Raw rows in orders.csv' AS what,
       (SELECT count(*) FROM raw_orders) AS rows_affected,
       (SELECT count(*) FROM raw_orders) AS rows_after
UNION ALL SELECT 2, 'Rows with a non-standard city spelling (fixed, not removed)',
       (SELECT count(*) FROM std_orders WHERE city_raw <> city),
       (SELECT count(*) FROM std_orders)
UNION ALL SELECT 3, 'Rows stamped in UTC (legacy_pos, converted +5:30 to IST)',
       (SELECT count(*) FROM std_orders WHERE ts_was_utc),
       (SELECT count(*) FROM std_orders)
UNION ALL SELECT 4, 'Duplicate rows removed (same order_id twice)',
       (SELECT count(*) FROM std_orders) - (SELECT count(*) FROM dedup_orders),
       (SELECT count(*) FROM dedup_orders)
UNION ALL SELECT 5, 'Test orders removed (is_test / C_TEST_QA)',
       (SELECT count(*) FROM dedup_orders) - (SELECT count(*) FROM clean_all),
       (SELECT count(*) FROM clean_all)
UNION ALL SELECT 6, 'Refund rows moved to refunds table (linked by order_id)',
       (SELECT count(*) FROM refunds),
       (SELECT count(*) FROM clean_all) - (SELECT count(*) FROM refunds)
UNION ALL SELECT 7, 'Cancelled orders excluded',
       (SELECT count(*) FROM clean_all WHERE status = 'CANCELLED'),
       (SELECT count(*) FROM delivered);
