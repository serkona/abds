# ЭнергоСбыт

Запуск: `make run && make setup`. Поток данных: `make streamer-start`.
Остановка потока: `make streamer-stop`, всех сервисов: `make stop`.
Проверки API и Kafka: `make test`.

- [Swagger UI](http://localhost:8081/docs), [OpenAPI](http://localhost:8081/openapi.json) — спецификация формируется FastAPI.
- [Grafana](http://localhost:3000/d/energosbyt) — `admin` / `admin`.
- [Kafka UI](http://localhost:8080), [Prometheus](http://localhost:9090).

Настройки — в `.env.local`. Данные кластера — в `volume/lab2/`.
`make load` требует пустые таблицы. Для повторной загрузки: `make teardown && make setup`.
`teardown` дожидается удаления таблиц и очищает их пути в Keeper. Проверено три цикла подряд.
Продюсер проходит период 01.11.2023–31.10.2026 и завершается. После штатной остановки
продолжает с сохранённой даты. `make teardown` сбрасывает и эту позицию.

## Ключи и партиции

Все факты распределены по `(realty_id - 1) % 3`, справочники — по `(id - 1) % 3`.
Версии одной записи остаются на одном шарде; справочники читаются через `_dist`.

- `dim_realty`, `dim_gauges`, `dim_users`: `ORDER BY id` для поиска по идентификатору.
- `dim_tariffs`: `(id, valid_from)` сохраняет интервалы тарифа.
- `fact_gauge_bindings`: `(realty_id, gauge_id)` объединяет установку и аннулирование счётчика.
- `fact_meter_readings`: `(realty_id, reading_date)` объединяет корректировки за день.
- `fact_invoice`: `(realty_id, created_at)` для счетов объекта по времени.
- `fact_payments`: `(realty_id, created_at, invoice_deadline)` для платежей объекта по времени.

Показания, счета и платежи разбиты по месяцам. Справочники и привязки — без партиционирования.
На каждом шарде две реплики; Kafka читает только первая. API читает через `_dist`,
для показаний использует `FINAL`.

[Сценарии лабораторной 2](docs/lab-02.md).
[Сценарии лабораторной 1 до перехода на кластер](docs/lab-01.md).
