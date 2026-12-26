-- =====================================================================
-- 03_checks.sql  —  sanity checks behind each cleaning decision.
-- Every query should return the value written in its comment.
-- =====================================================================

-- C1. Every duplicated order_id appears exactly twice.          -> 3702 groups, all size 2
SELECT count(*) AS dup_groups, min(n) AS min_size, max(n) AS max_size
FROM (SELECT order_id, count(*) AS n FROM raw_orders GROUP BY order_id HAVING count(*) > 1);

-- C2. After fixing city + time, the two copies are identical      -> 0 groups that still differ
SELECT count(*) AS groups_still_different
FROM (
    SELECT order_id
    FROM std_orders
    GROUP BY order_id
    HAVING count(*) > 1
       AND (count(DISTINCT city) > 1 OR count(DISTINCT created_ist) > 1
            OR count(DISTINCT gmv) > 1 OR count(DISTINCT status) > 1
            OR count(DISTINCT customer_id) > 1 OR count(DISTINCT delivered_minutes) > 1)
);

-- C3. How the raw pairs differ before fixing                        -> what kind of duplicate
SELECT
    sum(CASE WHEN n_sys = 2 THEN 1 ELSE 0 END)                       AS same_order_both_systems_utc_vs_ist,
    sum(CASE WHEN n_sys = 1 AND n_city = 2 THEN 1 ELSE 0 END)        AS same_system_city_spelling_differs,
    sum(CASE WHEN n_sys = 1 AND n_city = 1 THEN 1 ELSE 0 END)        AS exact_copies
FROM (
    SELECT order_id,
           count(DISTINCT source_system) AS n_sys,
           count(DISTINCT city_raw)      AS n_city
    FROM std_orders GROUP BY order_id HAVING count(*) > 1
);

-- C4. Test flags agree                                              -> all three counts equal
SELECT sum(is_test::INT) AS is_test_rows,
       sum((customer_id = 'C_TEST_QA')::INT) AS test_customer_rows,
       sum((order_id LIKE 'T%')::INT) AS t_prefix_rows
FROM std_orders;

-- C5. Every refund links to exactly one delivered order            -> unlinked = 0
SELECT count(*) AS refunds, sum((d.order_id IS NULL)::INT) AS unlinked
FROM refunds r LEFT JOIN delivered d USING (order_id);

-- C6. No refund is larger than its order                           -> 0
SELECT count(*) FROM delivered WHERE refund_amount > gmv;

-- C7. Night orders only at night-enabled stores, only after launch -> 0 and 0
SELECT sum((is_night AND NOT store_night_enabled)::INT) AS night_at_day_store,
       sum((is_night AND NOT since_launch)::INT)        AS night_before_launch
FROM delivered;

-- C8. Why the time fix matters: night orders if you forget the UTC shift
SELECT
    sum((hour(created_ist) < 4)::INT)                                        AS night_correct,
    sum((hour(strptime(replace(replace(created_at_raw,'T',' '),'Z',''),
                       '%Y-%m-%d %H:%M:%S')) < 4)::INT)                       AS night_if_utc_not_fixed
FROM std_orders
WHERE NOT is_test AND status = 'DELIVERED';

-- C9. Store-nights with zero orders (their cost still counts)
SELECT count(*) AS store_nights, sum((night_orders = 0)::INT) AS zero_order_store_nights
FROM store_nights;

-- C10. Every order joins to a store, a rider cost and (non-test) an experiment group -> 0 0 0
SELECT sum((store_night_enabled IS NULL)::INT), sum((rider_cost IS NULL)::INT), sum((experiment_group IS NULL)::INT)
FROM delivered;
