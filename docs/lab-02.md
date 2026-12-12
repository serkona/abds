# Лабораторная 2: проверка сценариев

SQL выполнялся через `docker compose exec -T energosbyt_ch1 clickhouse-client --database energosbyt --query '...'`.

## Маршрутизация и корректировка

```sh
docker compose exec -T energosbyt_kafka kafka-console-producer --bootstrap-server localhost:9092 --topic gauges_shard1 <<'EOF'
{"realty_id":1,"user_id":1,"tariff_id":1,"gauge_id":1,"reading_date":"2026-11-01","day_kw":1250,"night_kw":300,"created_at":"2026-11-01 20:00:00"}
EOF
```

```sql
SELECT hostName(), count(), max(day_kw)
FROM clusterAllReplicas('energosbyt', energosbyt.fact_meter_readings) FINAL
WHERE realty_id = 1 AND reading_date = '2026-11-01'
GROUP BY hostName();
```

Получено по одной строке на `ch1` и `ch2`, на остальных узлах строк нет.
Тем же способом отправлено исправление: `day_kw = 1255`, `created_at = '2026-11-01 21:00:00'`.
С `FINAL` на каждой реплике осталась одна строка со значением 1255.

```sh
curl 'http://localhost:8081/realty/1/readings?date_from=2026-11-01&date_to=2026-11-01'
```

Ответ API: `count = 1`, `day_kw = 1255`.

## Отказ реплики

Во время `make streamer-start` выполнено `docker compose stop energosbyt_ch2`.
На первой реплике число показаний выросло с 78804 до 181918, платежи продолжали поступать.

```sh
docker compose start energosbyt_ch2
docker compose up -d --no-deps --wait energosbyt_ch2
docker compose exec -T energosbyt_ch2 clickhouse-client --query 'SYSTEM SYNC REPLICA energosbyt.fact_meter_readings'
docker compose exec -T energosbyt_ch2 clickhouse-client --query 'SYSTEM SYNC REPLICA energosbyt.fact_payments'
```

```sql
SELECT hostName(), count()
FROM clusterAllReplicas('energosbyt', energosbyt.fact_meter_readings) FINAL
WHERE realty_id <= 1000 GROUP BY hostName() ORDER BY hostName();
```

После полного потока: `ch1/ch2` — по 366064 показания, `ch3/ch4` и `ch5/ch6` — по 364968.
Восстановленная реплика догнала первую.

## Платежи и потребление

```sql
SELECT
    (SELECT sum(price) FROM fact_invoice_dist) AS billed,
    (SELECT sum(price) FROM fact_payments_dist) AS paid,
    round(100 * paid / billed, 2) AS collected_percent;

SELECT count(), uniqExact(toStartOfMonth(reading_date))
FROM fact_meter_readings_dist FINAL;
```

Полный поток содержит 1096000 показаний за 36 месяцев и 39600 платежей.
Есть оплата частями и неоплаченные счета; общая собираемость — 90,01%.
На дашборде платёж привязан к месяцу счёта через `(realty_id, invoice_deadline)`.
Потребление считается по разнице накопительных показаний с отдельным отсчётом для каждого счётчика.
SQL панелей находится в [дашборде](../configs/grafana/dashboards/energosbyt.json).

## Повторный запуск

`make streamer-stop` дождался нулевого lag всех шести групп.
После `make teardown` удалены таблицы, их пути в Keeper, топики и consumer groups.
Повторный `make setup` создаёт схему и загружает справочники и счета; поток запускается отдельно.
Остановка на 114000 показаний и повторный `make streamer-start` дали полный период
без повторных платежей: итоговые количества остались 1096000 и 39600.

`make test` проверяет API, пагинацию платежей и корректировки из Kafka на трёх шардах.
