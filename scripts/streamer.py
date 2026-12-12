import csv
import json
import os
import signal
from datetime import date, datetime, timedelta

from confluent_kafka import Producer

from app.config import ROOT, load_env
from scripts.generate import END, START, readings_for

stopping = False


def stop(signum, frame):
    global stopping
    stopping = True


def payments_for(invoice):
    ident = int(invoice["realty_id"])
    month = date.fromisoformat(invoice["deadline"]).month
    kind = (ident + month) % 10
    if kind == 0:
        return []
    price = int(invoice["price"])
    amounts = [price] if kind > 2 else [price // 2, price - price // 2]
    paid = datetime.fromisoformat(invoice["deadline"]) - timedelta(days=5)
    return [{
        "realty_id": ident, "user_id": int(invoice["user_id"]), "price": amount,
        "invoice_deadline": invoice["deadline"],
        "created_at": (paid + timedelta(days=index * 8)).strftime("%Y-%m-%d %H:%M:%S"),
    } for index, amount in enumerate(amounts)]


def main():
    load_env()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    state_path = ROOT / "data/streamer-state.json"
    completed = date.fromisoformat(json.loads(state_path.read_text())["date"]) if state_path.exists() else START - timedelta(days=1)
    with (ROOT / "data/dim_realty.csv").open() as source:
        streams = [readings_for(int(row["id"])) for row in csv.DictReader(source)]
    invoices = {}
    with (ROOT / "data/fact_invoice.csv").open() as source:
        for row in csv.DictReader(source):
            invoices.setdefault(row["created_at"][:10], []).append(row)
    producer = Producer({
        "bootstrap.servers": f"{os.environ['KAFKA_HOST']}:{os.environ['KAFKA_PORT']}",
        "linger.ms": 20, "batch.num.messages": 10000,
        "compression.type": "lz4", "enable.idempotence": True,
    })
    errors = []

    def delivered(error, message):
        if error:
            errors.append(str(error))

    def send(stream, row):
        topic = f"{stream}_shard{(row['realty_id'] - 1) % 3 + 1}"
        payload = json.dumps(row, separators=(",", ":")).encode()
        producer.produce(topic, value=payload, on_delivery=delivered)

    day = START
    sent = 0
    while day <= END and not stopping:
        for stream in streams:
            reading = next(stream)
            if day > completed:
                send("gauges", reading)
                sent += 1
        if day > completed:
            for invoice in invoices.get(day.isoformat(), []):
                for payment in payments_for(invoice):
                    send("payments", payment)
                    sent += 1
            if producer.flush(30) or errors:
                raise RuntimeError(f"Не удалось доставить сообщения: {errors[:1]}")
            temporary = state_path.with_suffix(".tmp")
            temporary.write_text(json.dumps({"date": day.isoformat()}))
            temporary.replace(state_path)
            if day.day == 1:
                print(f"{day}: отправлено {sent} сообщений", flush=True)
        day += timedelta(days=1)
    print(f"Отправлено {sent} сообщений", flush=True)


if __name__ == "__main__":
    main()
