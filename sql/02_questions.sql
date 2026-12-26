-- =====================================================================
-- 02_questions.sql  —  the 12 business questions + unit economics (M2)
-- Runs after 01_clean.sql. Each block starts with "-- name: <id>" so
-- run_pipeline.py can run them one by one and save each result.
-- Night = 00:00-04:00 IST. Since launch = on/after 2026-09-28 00:00 IST.
-- =====================================================================

-- name: q01_delivered_orders
-- Q1. Delivered orders after cleaning, all 16 weeks.
SELECT count(*) AS delivered_orders
FROM delivered;

-- name: q02_net_gmv_by_city
-- Q2. Net GMV (GMV minus refunds) by city since launch, ranked.
-- Refunds are attributed to the original order's city and date.
SELECT
    city,
    round(sum(gmv), 2)                      AS gmv,
    round(sum(refund_amount), 2)            AS refunds,
    round(sum(gmv) - sum(refund_amount), 2) AS net_gmv,
    rank() OVER (ORDER BY sum(gmv) - sum(refund_amount) DESC) AS rank
FROM delivered
WHERE since_launch
GROUP BY city
ORDER BY rank;

-- name: q03_night_share
-- Q3. Share of delivered orders since launch that are night orders.
SELECT
    count(*)                                         AS orders_since_launch,
    CAST(sum(is_night::INT) AS BIGINT)               AS night_orders,
    round(100.0 * sum(is_night::INT) / count(*), 2)  AS night_share_pct
FROM delivered
WHERE since_launch;

-- name: q04_aov_night_day
-- Q4. Average order value (GMV, before discount) night vs day since launch.
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS slot,
    count(*)            AS orders,
    round(avg(gmv), 2)  AS aov_gmv
FROM delivered
WHERE since_launch
GROUP BY slot
ORDER BY slot DESC;

-- name: q05_on_time_night_day
-- Q5. On-time % = delivered_minutes <= promised_minutes.
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS slot,
    count(*)                                        AS orders,
    round(100.0 * avg(on_time::INT), 2)             AS on_time_pct
FROM delivered
WHERE since_launch
GROUP BY slot
ORDER BY slot DESC;

-- name: q06_cm_per_order_night_day
-- Q6. Contribution margin per order since launch.
--   net revenue      = 22% x (GMV - discount) + delivery fee
--   minus rider cost = by IST hour (58 at 00-04, 42 at 04-06 & 22-24, 34 otherwise)
--   minus packaging  = 7 per order
--   minus store cost = 2,300 per night-enabled store per night, ALL store-nights
--                      since launch (incl. any with zero orders), night orders only
WITH by_slot AS (
    SELECT is_night,
           count(*)               AS orders,
           sum(net_revenue)       AS net_revenue,
           sum(rider_cost)        AS rider_cost,
           sum(packaging_cost)    AS packaging_cost
    FROM delivered
    WHERE since_launch
    GROUP BY is_night
),
store AS (SELECT sum(store_cost) AS night_store_cost FROM store_nights)
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END                     AS slot,
    orders,
    round(net_revenue / orders, 2)                                     AS net_revenue_per_order,
    round(rider_cost / orders, 2)                                      AS rider_per_order,
    round(packaging_cost / orders, 2)                                  AS packaging_per_order,
    round(CASE WHEN is_night THEN night_store_cost ELSE 0 END / orders, 2) AS store_per_order,
    round((net_revenue - rider_cost - packaging_cost
           - CASE WHEN is_night THEN night_store_cost ELSE 0 END) / orders, 2) AS cm_per_order,
    round(net_revenue - rider_cost - packaging_cost
          - CASE WHEN is_night THEN night_store_cost ELSE 0 END, 0)    AS total_cm
FROM by_slot, store
ORDER BY slot DESC;

-- name: q07_city_night_cm
-- Q7. Contribution margin per NIGHT order by city; most negative first.
-- Each city's store cost = its own night-enabled stores x 56 nights x 2,300.
WITH o AS (
    SELECT city,
           count(*)                         AS night_orders,
           sum(cm_before_store)             AS cm_before_store
    FROM delivered
    WHERE since_launch AND is_night
    GROUP BY city
),
s AS (SELECT city, sum(store_cost) AS store_cost FROM store_nights GROUP BY city)
SELECT
    o.city,
    o.night_orders,
    round(o.cm_before_store / o.night_orders, 2)                AS cm_before_store_per_order,
    round(s.store_cost / o.night_orders, 2)                     AS store_cost_per_order,
    round((o.cm_before_store - s.store_cost) / o.night_orders, 2) AS cm_per_night_order
FROM o JOIN s USING (city)
ORDER BY cm_per_night_order ASC;

-- name: q08_night_repeat_rate
-- Q8. Of customers with >= 1 night order since launch, % with >= 2.
WITH per_customer AS (
    SELECT customer_id, count(*) AS night_orders
    FROM delivered
    WHERE since_launch AND is_night
    GROUP BY customer_id
)
SELECT
    count(*)                                              AS night_customers,
    CAST(sum((night_orders >= 2)::INT) AS BIGINT)         AS repeat_customers,
    round(100.0 * sum((night_orders >= 2)::INT) / count(*), 2) AS night_repeat_rate_pct
FROM per_customer;

-- name: q09_refund_rate_night_day
-- Q9. Refunded GMV as % of GMV, by the ORIGINAL order's slot.
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END                AS slot,
    round(sum(gmv), 2)                                            AS gmv,
    round(sum(refund_amount), 2)                                  AS refunded_gmv,
    round(100.0 * sum(refund_amount) / sum(gmv), 2)               AS refund_rate_pct,
    round(100.0 * avg((refund_amount > 0)::INT), 2)               AS pct_orders_refunded
FROM delivered
WHERE since_launch
GROUP BY slot
ORDER BY slot DESC;

-- name: q10_duplicates_removed
-- Q10. Duplicate rows removed (whole raw file, before removing tests).
SELECT
    (SELECT count(*) FROM std_orders) - (SELECT count(*) FROM dedup_orders) AS duplicate_rows_removed,
    (SELECT count(*) FROM (SELECT order_id FROM std_orders WHERE is_test
                           GROUP BY order_id HAVING count(*) > 1))          AS of_which_test_rows,
    (SELECT count(*) FROM (SELECT order_id FROM std_orders WHERE status = 'REFUNDED'
                           GROUP BY order_id HAVING count(*) > 1))          AS of_which_refund_rows;

-- name: q11_utc_rows
-- Q11. Raw rows stamped in UTC (ISO format with trailing Z; all from legacy_pos).
SELECT
    count(*)                                   AS utc_rows,
    count(*) FILTER (WHERE source_system = 'legacy_pos') AS of_which_legacy_pos
FROM raw_orders
WHERE created_at LIKE '%Z';

-- name: q12_experiment_night_orders_per_user
-- Q12. Night orders per ASSIGNED user since launch. Denominator = everyone
-- assigned (incl. users with zero night orders): intention-to-treat.
WITH n AS (
    SELECT experiment_group, count(*) AS night_orders
    FROM delivered
    WHERE since_launch AND is_night
    GROUP BY experiment_group
),
u AS (SELECT experiment_group, count(*) AS assigned_users FROM assignment GROUP BY experiment_group)
SELECT
    u.experiment_group,
    u.assigned_users,
    n.night_orders,
    round(n.night_orders / u.assigned_users, 4) AS night_orders_per_user
FROM u JOIN n USING (experiment_group)
ORDER BY u.experiment_group DESC;

-- name: q12b_lift
SELECT round(100.0 * (t.r / c.r - 1), 2) AS lift_pct
FROM (SELECT count(*) / (SELECT count(*) FROM assignment WHERE experiment_group = 'free_delivery') AS r
      FROM delivered WHERE since_launch AND is_night AND experiment_group = 'free_delivery') t,
     (SELECT count(*) / (SELECT count(*) FROM assignment WHERE experiment_group = 'control') AS r
      FROM delivered WHERE since_launch AND is_night AND experiment_group = 'control') c;

-- =====================================================================
-- M2 unit economics: margin waterfall by hour band and by city
-- =====================================================================

-- name: m2_cm_by_hour_band
-- Store cost only lands in the night band (it is the night stores' cost).
WITH b AS (
    SELECT hour_band,
           count(*) AS orders,
           sum(gmv) AS gmv, sum(discount) AS discount,
           sum(net_revenue) AS net_revenue, sum(rider_cost) AS rider_cost,
           sum(packaging_cost) AS packaging_cost
    FROM delivered WHERE since_launch GROUP BY hour_band
)
SELECT hour_band, orders,
       round(gmv / orders, 2)            AS gmv_per_order,
       round(discount / orders, 2)       AS discount_per_order,
       round(net_revenue / orders, 2)    AS net_revenue_per_order,
       round(rider_cost / orders, 2)     AS rider_per_order,
       round(packaging_cost / orders, 2) AS packaging_per_order,
       round(CASE WHEN hour_band LIKE '1 Night%' THEN (SELECT sum(store_cost) FROM store_nights) ELSE 0 END / orders, 2) AS store_per_order,
       round((net_revenue - rider_cost - packaging_cost
              - CASE WHEN hour_band LIKE '1 Night%' THEN (SELECT sum(store_cost) FROM store_nights) ELSE 0 END) / orders, 2) AS cm_per_order
FROM b ORDER BY hour_band;

-- name: m2_cm_by_city_slot
WITH o AS (
    SELECT city, is_night, count(*) AS orders,
           sum(net_revenue) AS net_revenue, sum(cm_before_store) AS cm_before_store
    FROM delivered WHERE since_launch GROUP BY city, is_night
),
s AS (SELECT city, sum(store_cost) AS store_cost FROM store_nights GROUP BY city)
SELECT o.city,
       CASE WHEN is_night THEN 'night' ELSE 'day' END AS slot,
       orders,
       round(net_revenue / orders, 2) AS net_revenue_per_order,
       round(cm_before_store / orders, 2) AS cm_before_store_per_order,
       round(CASE WHEN is_night THEN s.store_cost ELSE 0 END / orders, 2) AS store_per_order,
       round((cm_before_store - CASE WHEN is_night THEN s.store_cost ELSE 0 END) / orders, 2) AS cm_per_order,
       round(cm_before_store - CASE WHEN is_night THEN s.store_cost ELSE 0 END, 0) AS total_cm
FROM o JOIN s USING (city)
ORDER BY city, slot DESC;

-- name: m2_night_cm_with_refunds
-- Sensitivity: the cost-sheet formula ignores refunds. If the refunded
-- amount is treated as lost cash, how much worse is each slot?
SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS slot,
       round(sum(refund_amount) / count(*), 2) AS refund_per_order
FROM delivered WHERE since_launch GROUP BY slot ORDER BY slot DESC;

-- name: m2_breakeven
-- How many night orders per store-night would cover the store cost?
SELECT
    round(avg(cm_before_store), 2)                                   AS night_cm_before_store_per_order,
    (SELECT avg(night_orders) FROM store_nights)                     AS avg_orders_per_store_night,
    round(2300 / avg(cm_before_store), 1)                            AS breakeven_orders_per_store_night
FROM delivered WHERE since_launch AND is_night;
