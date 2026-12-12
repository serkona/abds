import argparse
import os
import time

from confluent_kafka import Consumer, KafkaError, KafkaException, TopicPartition
from confluent_kafka.admin import AdminClient, NewTopic

from app.config import load_env

TOPICS = [f"{stream}_shard{shard}" for stream in ("gauges", "payments") for shard in range(1, 4)]


def client():
    load_env()
    return AdminClient({"bootstrap.servers": f"{os.environ['KAFKA_HOST']}:{os.environ['KAFKA_PORT']}"})


def create_topics():
    admin = client()
    futures = admin.create_topics([NewTopic(name, 1, 1) for name in TOPICS])
    for future in futures.values():
        try:
            future.result()
        except KafkaException as exc:
            if exc.args[0].code() != KafkaError.TOPIC_ALREADY_EXISTS:
                raise


def clear():
    admin = client()
    groups = ["clickhouse_" + topic for topic in TOPICS]
    deadline = time.monotonic() + 90
    while groups:
        pending = []
        for group, future in admin.delete_consumer_groups(groups).items():
            try:
                future.result()
            except KafkaException as exc:
                code = exc.args[0].code()
                if code == KafkaError.NON_EMPTY_GROUP and time.monotonic() < deadline:
                    pending.append(group)
                elif code != KafkaError.GROUP_ID_NOT_FOUND:
                    raise
        groups = pending
        if groups:
            time.sleep(1)
    present = set(admin.list_topics(timeout=10).topics)
    topics = [topic for topic in TOPICS if topic in present]
    if topics:
        for future in admin.delete_topics(topics).values():
            future.result()
    deadline = time.monotonic() + 60
    while set(TOPICS) & set(admin.list_topics(timeout=10).topics):
        if time.monotonic() > deadline:
            raise TimeoutError("Топики не удалены")
        time.sleep(1)


def wait_for_consumers():
    load_env()
    consumers = []
    try:
        for topic in TOPICS:
            consumer = Consumer({
                "bootstrap.servers": f"{os.environ['KAFKA_HOST']}:{os.environ['KAFKA_PORT']}",
                "group.id": "clickhouse_" + topic,
                "enable.auto.commit": False,
            })
            consumers.append((consumer, TopicPartition(topic, 0)))
        deadline = time.monotonic() + 120
        while True:
            lag = 0
            for consumer, partition in consumers:
                _, end = consumer.get_watermark_offsets(partition, timeout=10, cached=False)
                committed = consumer.committed([partition], timeout=10)[0].offset
                lag += end - max(committed, 0)
            if lag == 0:
                print("Consumer lag: 0")
                return
            if time.monotonic() > deadline:
                raise TimeoutError(f"Consumer lag: {lag}")
            time.sleep(1)
    finally:
        for consumer, _ in consumers:
            consumer.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["create", "clear", "wait"])
    {"create": create_topics, "clear": clear, "wait": wait_for_consumers}[parser.parse_args().action]()
