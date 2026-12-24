.PHONY: run rund services logs stop gen load schema kafka-schema setup teardown streamer-start streamer-stop test airflow-wait demo-orphan demo-fix
.DEFAULT_GOAL = run
export AIRFLOW_UID := $(shell id -u)
COMPOSE = docker compose --env-file .env.local
PYTHON = $(COMPOSE) exec -T app python
CLICKHOUSE = $(COMPOSE) exec -T energosbyt_ch1 clickhouse-client --database energosbyt

run rund: | volume/airflow/logs

volume/airflow/logs:
	mkdir -p $@

run:
	$(COMPOSE) up -d --build --wait --wait-timeout 300

rund:
	$(COMPOSE) up --build

airflow-wait:
	@. ./.env.local && curl -fsS --retry 60 --retry-delay 3 --retry-connrefused \
		"http://localhost:$$AIRFLOW_PORT/healthz" >/dev/null

demo-orphan:
	$(CLICKHOUSE) --query "INSERT INTO fact_payments_dist SETTINGS insert_quorum = 2 \
		VALUES (900004, 900004, 1000, '2023-12-10', '2023-12-05 12:00:00')"

demo-fix:
	$(CLICKHOUSE) --query "ALTER TABLE fact_payments ON CLUSTER energosbyt DELETE \
		WHERE realty_id = 900004 AND invoice_deadline = '2023-12-10' SETTINGS mutations_sync = 2"

services:
	$(COMPOSE) ps

logs:
	$(COMPOSE) logs --tail=100

stop:
	$(COMPOSE) --profile stream down

gen:
	$(PYTHON) -m scripts.generate

load:
	$(PYTHON) -m scripts.database load

schema:
	$(PYTHON) -m scripts.database schema

kafka-schema:
	$(PYTHON) -m scripts.database kafka-schema

setup: schema kafka-schema gen load

teardown:
	$(COMPOSE) stop streamer
	$(PYTHON) -m scripts.database teardown
	./scripts/drop-keeper.sh

streamer-start:
	$(COMPOSE) up -d --build --no-deps streamer

streamer-stop:
	$(COMPOSE) stop streamer
	$(PYTHON) -m scripts.kafka wait

test:
	$(PYTHON) -m unittest discover -s tests -v
