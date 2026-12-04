CREATE TABLE IF NOT EXISTS kafka_gauge_readings_shard$SHARD
(
    realty_id UInt64, user_id UInt64, tariff_id UInt64, gauge_id UInt64,
    reading_date Date, day_kw UInt32, night_kw UInt32, created_at DateTime
)
ENGINE = Kafka
SETTINGS kafka_broker_list = '$BROKER', kafka_topic_list = 'gauges_shard$SHARD',
    kafka_group_name = 'clickhouse_gauges_shard$SHARD',
    kafka_format = 'JSONEachRow', kafka_num_consumers = 1,
    kafka_max_block_size = 10000, kafka_flush_interval_ms = 1000;

CREATE MATERIALIZED VIEW IF NOT EXISTS mv_kafka_to_meter_readings_shard$SHARD
TO fact_meter_readings AS SELECT * FROM kafka_gauge_readings_shard$SHARD;

CREATE TABLE IF NOT EXISTS kafka_payments_shard$SHARD
(
    realty_id UInt64, user_id UInt64, price UInt64,
    invoice_deadline Date, created_at DateTime
)
ENGINE = Kafka
SETTINGS kafka_broker_list = '$BROKER', kafka_topic_list = 'payments_shard$SHARD',
    kafka_group_name = 'clickhouse_payments_shard$SHARD',
    kafka_format = 'JSONEachRow', kafka_num_consumers = 1,
    kafka_max_block_size = 10000, kafka_flush_interval_ms = 1000;

CREATE MATERIALIZED VIEW IF NOT EXISTS mv_kafka_to_payments_shard$SHARD
TO fact_payments AS SELECT * FROM kafka_payments_shard$SHARD;
