from datetime import date

from app.db import ClickHouse


class NotFound(Exception):
    pass


class Repository:
    def __init__(self):
        self.db = ClickHouse()

    def entity(self, table, ident):
        final = " FINAL" if table in ("dim_users", "dim_tariffs") else ""
        rows = self.db.rows(
            f"SELECT * FROM {table}_dist{final} WHERE id = {{id:UInt64}} LIMIT 1", {"id": ident}
        )
        if not rows:
            raise NotFound
        return rows[0]

    def readings(self, realty, date_from, date_to):
        self.entity("dim_realty", realty)
        date_from, date_to = max(date_from, date(1970, 1, 1)), min(date_to, date(2149, 6, 6))
        if date_from > date_to:
            return []
        return self.db.rows(
            "SELECT reading_date, user_id, tariff_id, gauge_id, day_kw, night_kw "
            "FROM fact_meter_readings_dist FINAL WHERE realty_id = {id:UInt64} "
            "AND reading_date BETWEEN {start:Date} AND {end:Date} ORDER BY reading_date",
            {"id": realty, "start": date_from, "end": date_to},
        )

    def invoices(self, realty, limit, offset):
        self.entity("dim_realty", realty)
        params = {"id": realty, "limit": limit, "offset": offset}
        rows = self.db.rows(
            "SELECT tariff_id, gauge_id, day_kw, night_kw, price, deadline, created_at "
            "FROM fact_invoice_dist WHERE realty_id = {id:UInt64} "
            "ORDER BY created_at DESC LIMIT {limit:UInt64} OFFSET {offset:UInt64}", params,
        )
        count = self.db.rows(
            "SELECT count() AS count FROM fact_invoice_dist WHERE realty_id = {id:UInt64}", params
        )[0]["count"]
        return {"invoices": rows, "count": count}

    def tariff(self, day):
        rows = self.db.rows(
            "SELECT id, name, price_day_kwph, price_night_kwph, valid_from, valid_to "
            "FROM dim_tariffs_dist FINAL WHERE toString(valid_from) <= {day:String} "
            "AND {day:String} < toString(valid_to) ORDER BY id LIMIT 1", {"day": day + " 00:00:00"},
        )
        if not rows:
            raise NotFound
        return rows[0]

    def payments(self, realty, limit, offset):
        self.entity("dim_realty", realty)
        params = {"id": realty, "limit": limit, "offset": offset}
        rows = self.db.rows(
            "SELECT price, invoice_deadline, created_at FROM fact_payments_dist "
            "WHERE realty_id = {id:UInt64} "
            "ORDER BY created_at DESC, invoice_deadline DESC, price DESC "
            "LIMIT {limit:UInt64} OFFSET {offset:UInt64}", params,
        )
        count = self.db.rows(
            "SELECT count() AS count FROM fact_payments_dist WHERE realty_id = {id:UInt64}",
            params,
        )[0]["count"]
        return {"payments": rows, "count": count}
