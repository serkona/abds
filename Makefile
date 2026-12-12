.PHONY: run rund services logs stop gen load schema kafka-schema setup teardown streamer-start streamer-stop test
.DEFAULT_GOAL = run
COMPOSE = docker compose --env-file .env.local
PYTHON = $(COMPOSE) exec -T app python

run:
	$(COMPOSE) up -d --build --wait --wait-timeout 300

rund:
	$(COMPOSE) up --build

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
