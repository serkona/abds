import json
import os
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from confluent_kafka import Producer

from app.config import load_env
from app.db import ClickHouse


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load_env()
        cls.db = ClickHouse()
        cls.base = f"http://localhost:{os.environ['APP_PORT']}"
        cls.ids = (900001, 900002, 900003)
        cls.cleanup()
        cls.db.insert("dim_realty_dist", [{
            "id": ident, "address": "Тест", "square": 40, "type": "flat", "number": "1",
            "rooms": 1, "floor": 1, "porch": 1, "created_at": "2023-11-01 00:00:00",
        } for ident in cls.ids])
        producer = Producer({"bootstrap.servers": f"{os.environ['KAFKA_HOST']}:{os.environ['KAFKA_PORT']}"})
        for ident in cls.ids:
            shard = (ident - 1) % 3 + 1
            for version in (1, 2):
                row = {
                    "realty_id": ident, "user_id": ident, "tariff_id": 1, "gauge_id": ident,
                    "reading_date": "2026-10-01", "day_kw": 100 * version, "night_kw": 50,
                    "created_at": f"2026-10-01 20:00:0{version}",
                }
                producer.produce(f"gauges_shard{shard}", json.dumps(row).encode())
            for index in range(3):
                row = {
                    "realty_id": ident, "user_id": ident, "price": 1000 + index,
                    "invoice_deadline": "2026-11-10", "created_at": f"2026-11-0{index + 1} 12:00:00",
                }
                producer.produce(f"payments_shard{shard}", json.dumps(row).encode())
        if producer.flush(30):
            raise RuntimeError("Сообщения теста не доставлены")
        for _ in range(60):
            readings = cls.db.rows(
                "SELECT count() AS n FROM clusterAllReplicas('energosbyt', energosbyt.fact_meter_readings) FINAL "
                "WHERE realty_id BETWEEN 900001 AND 900003 AND day_kw = 200"
            )[0]["n"]
            payments = cls.db.rows(
                "SELECT count() AS n FROM clusterAllReplicas('energosbyt', energosbyt.fact_payments) "
                "WHERE realty_id BETWEEN 900001 AND 900003"
            )[0]["n"]
            if readings == 6 and payments == 18:
                break
            time.sleep(1)
        else:
            raise RuntimeError("Поток или репликация не доставили тестовые данные")

    @classmethod
    def cleanup(cls):
        for node in (1, 3, 5):
            db = ClickHouse(f"energosbyt_ch{node}")
            for table, field in (("dim_realty", "id"), ("fact_meter_readings", "realty_id"), ("fact_payments", "realty_id")):
                db.execute(
                    f"ALTER TABLE {table} DELETE WHERE {field} BETWEEN 900001 AND 900003 "
                    "SETTINGS mutations_sync = 2"
                )

    @classmethod
    def tearDownClass(cls):
        cls.cleanup()

    def request(self, path, method="GET"):
        try:
            response = urlopen(Request(self.base + path, method=method), timeout=30)
        except HTTPError as exc:
            response = exc
        with response:
            body = response.read()
            return response.status, json.loads(body) if body else None

    def test_ping(self):
        self.assertEqual(self.request("/ping"), (200, None))

    def test_readings_on_all_shards(self):
        for ident in self.ids:
            with self.subTest(id=ident):
                status, body = self.request(f"/realty/{ident}/readings?date_from=2026-10-01&date_to=2026-10-01")
                self.assertEqual(status, 200)
                self.assertEqual(body["count"], 1)
                self.assertEqual(body["readings"][0]["day_kw"], 200)
                status, body = self.request(f"/realty/{ident}/readings?date_from=2026-10-02&date_to=2026-10-03")
                self.assertEqual((status, body), (200, {"readings": [], "count": 0}))

    def test_readings_bad_period(self):
        for query in ("", "date_from=bad&date_to=2026-10-01", "date_from=2026-10-02&date_to=2026-10-01"):
            self.assertEqual(self.request("/realty/900001/readings?" + query)[0], 400)

    def test_payments_pagination(self):
        for ident in self.ids:
            status, body = self.request(f"/realty/{ident}/payments?limit=1&offset=1")
            self.assertEqual((status, body["count"]), (200, 3))
            self.assertEqual([row["price"] for row in body["payments"]], [1001])
            status, body = self.request(f"/realty/{ident}/payments?limit=0")
            self.assertEqual((status, body), (200, {"payments": [], "count": 3}))

    def test_payments_bad_parameters(self):
        for query in ("limit=-1", "offset=-1", "limit=abc", "offset=1.5"):
            self.assertEqual(self.request("/realty/900001/payments?" + query)[0], 400)

    def test_not_found(self):
        for suffix in ("payments", "readings?date_from=2026-10-01&date_to=2026-10-31"):
            status, body = self.request("/realty/999999999/" + suffix)
            self.assertEqual(status, 404)
            self.assertIn("message", body)

    def test_no_http_writes(self):
        for suffix in ("readings", "payments", "gauges"):
            self.assertIn(self.request("/realty/900001/" + suffix, "POST")[0], (404, 405))


if __name__ == "__main__":
    unittest.main()
