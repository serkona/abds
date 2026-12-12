import argparse
import os

from app.config import ROOT
from app.db import ClickHouse
from scripts.kafka import clear, create_topics

TABLES = (
    "dim_realty", "dim_gauges", "dim_tariffs", "dim_users",
    "fact_gauge_bindings", "fact_invoice",
)


def execute_file(db, filename, replacements=None):
    sql = (ROOT / "sql" / filename).read_text()
    for key, value in (replacements or {}).items():
        sql = sql.replace(key, value)
    for statement in sql.split(";"):
        if statement.strip():
            db.execute(statement)


def create_schema(db):
    db.execute(
        "CREATE DATABASE IF NOT EXISTS {name:Identifier} ON CLUSTER energosbyt",
        {"name": db.database}, use_database=False,
    )
    execute_file(db, "schema.sql")
    print("Схема создана на шести узлах")


def kafka_schema():
    create_topics()
    broker = f"{os.environ['KAFKA_INTERNAL_HOST']}:{os.environ['KAFKA_INTERNAL_PORT']}"
    for shard in range(1, 4):
        db = ClickHouse(f"energosbyt_ch{2 * shard - 1}")
        execute_file(db, "kafka.sql", {"$SHARD": str(shard), "$BROKER": broker})
    print("Kafka-таблицы созданы на первых репликах")


def load(db):
    for table in TABLES:
        if not (ROOT / "data" / (table + ".csv")).is_file():
            raise RuntimeError(f"Нет data/{table}.csv; сначала выполните make gen")
        if db.rows(f"SELECT count() AS n FROM {table}_dist")[0]["n"]:
            raise RuntimeError("База не пуста; выполните make teardown и make setup")
    for table in TABLES:
        path = ROOT / "data" / (table + ".csv")
        with path.open("rb") as source:
            db.execute(
                f"INSERT INTO {table}_dist FORMAT CSVWithNames",
                data=source, size=path.stat().st_size,
            )
        print(f"Загружена {table}")
    for node in range(1, 7):
        replica = ClickHouse(f"energosbyt_ch{node}")
        for table in TABLES:
            replica.execute(f"SYSTEM SYNC REPLICA {table}")


def teardown(db):
    db.execute(
        "DROP DATABASE IF EXISTS {name:Identifier} ON CLUSTER energosbyt SYNC",
        {"name": db.database}, use_database=False,
    )
    clear()
    (ROOT / "data/streamer-state.json").unlink(missing_ok=True)
    print("Удалены таблицы, топики и consumer groups")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["schema", "kafka-schema", "load", "teardown"])
    action = parser.parse_args().action
    db = ClickHouse()
    if action == "kafka-schema":
        kafka_schema()
    else:
        {"schema": create_schema, "load": load, "teardown": teardown}[action](db)


if __name__ == "__main__":
    main()
