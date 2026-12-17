-- Schema for the Real-Time E-Commerce Analytics project.
-- Relationships are represented by user_id/session_id. MergeTree does not
-- enforce foreign keys; referential integrity is guaranteed by the generator.

CREATE DATABASE IF NOT EXISTS ecommerce;

-- Customer dimension. ReplacingMergeTree keeps the latest customer snapshot
-- when a later batch updates the same user_id.
CREATE TABLE IF NOT EXISTS ecommerce.customers
(
    user_id String,
    registered_at DateTime64(3, 'UTC'),
    age UInt8,
    gender LowCardinality(String),
    city_tier LowCardinality(String),
    loyalty_level UInt8,
    tenure_days UInt16,
    is_active UInt8 DEFAULT 1,
    updated_at DateTime64(3, 'UTC') DEFAULT now64(3),
    CONSTRAINT age_range CHECK age BETWEEN 18 AND 75,
    CONSTRAINT gender_values CHECK gender IN ('M', 'F', 'Unknown'),
    CONSTRAINT city_tier_values CHECK city_tier IN ('Tier-1', 'Tier-2', 'Tier-3'),
    CONSTRAINT loyalty_range CHECK loyalty_level BETWEEN 0 AND 3
)
ENGINE = ReplacingMergeTree(updated_at)
ORDER BY user_id;

-- One row per visit/session. Session attributes are dimensions and metrics
-- used to analyse acquisition, engagement and checkout behaviour.
CREATE TABLE IF NOT EXISTS ecommerce.sessions
(
    session_id UUID,
    user_id String,
    session_timestamp DateTime64(3, 'UTC'),
    traffic_source LowCardinality(String),
    device_type LowCardinality(String),
    session_duration_sec Float32,
    pages_viewed UInt8,
    ab_test_group LowCardinality(String),
    promo_used UInt8,
    is_anomaly UInt8 DEFAULT 0,
    session_date Date MATERIALIZED toDate(session_timestamp),
    CONSTRAINT traffic_source_values CHECK traffic_source IN ('Organic', 'Paid_Search', 'Social', 'Direct', 'Email'),
    CONSTRAINT device_values CHECK device_type IN ('Mobile_App', 'Mobile_Web', 'Desktop'),
    CONSTRAINT page_range CHECK pages_viewed BETWEEN 1 AND 50,
    CONSTRAINT promo_flag CHECK promo_used IN (0, 1)
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(session_date)
ORDER BY (session_date, user_id, session_timestamp, session_id);

-- One row per order. session_id links the order to the visit that produced it.
CREATE TABLE IF NOT EXISTS ecommerce.orders
(
    order_id String,
    session_id UUID,
    user_id String,
    order_timestamp DateTime64(3, 'UTC'),
    main_category LowCardinality(String),
    items_count UInt8,
    discount_pct Float32,
    order_amount_rub Decimal(12, 2),
    payment_method LowCardinality(String),
    delivery_type LowCardinality(String),
    delivery_days UInt8,
    csat_score Nullable(UInt8),
    is_returned UInt8,
    churn_90d UInt8,
    is_anomaly UInt8 DEFAULT 0,
    order_date Date MATERIALIZED toDate(order_timestamp),
    CONSTRAINT category_values CHECK main_category IN ('Electronics', 'Apparel', 'Home', 'Beauty', 'FMCG'),
    CONSTRAINT items_range CHECK items_count BETWEEN 1 AND 25,
    CONSTRAINT discount_range CHECK discount_pct BETWEEN 0 AND 50,
    CONSTRAINT amount_range CHECK order_amount_rub BETWEEN 150 AND 150000,
    CONSTRAINT delivery_range CHECK delivery_days BETWEEN 0 AND 21,
    CONSTRAINT csat_range CHECK isNull(csat_score) OR csat_score BETWEEN 1 AND 5,
    CONSTRAINT return_flag CHECK is_returned IN (0, 1),
    CONSTRAINT churn_flag CHECK churn_90d IN (0, 1)
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(order_date)
ORDER BY (order_date, main_category, order_timestamp, order_id);

-- SummingMergeTree combines additive metrics from inserted order blocks.
-- Queries must still SUM and GROUP BY the sorting dimensions because merges
-- happen asynchronously.
CREATE TABLE IF NOT EXISTS ecommerce.order_minute_agg
(
    order_minute DateTime('UTC'),
    main_category LowCardinality(String),
    orders_count UInt64,
    revenue_rub Decimal(18, 2),
    returned_orders UInt64,
    anomaly_orders UInt64
)
ENGINE = SummingMergeTree
PARTITION BY toYYYYMM(order_minute)
ORDER BY (order_minute, main_category);

-- Triggered for each inserted block into orders; feeds the real-time aggregate.
CREATE MATERIALIZED VIEW IF NOT EXISTS ecommerce.orders_to_minute_agg
TO ecommerce.order_minute_agg
AS
SELECT
    toDateTime(toStartOfMinute(order_timestamp), 'UTC') AS order_minute,
    main_category,
    count() AS orders_count,
    sum(order_amount_rub) AS revenue_rub,
    sum(toUInt64(is_returned)) AS returned_orders,
    sum(toUInt64(is_anomaly)) AS anomaly_orders
FROM ecommerce.orders
GROUP BY order_minute, main_category;
