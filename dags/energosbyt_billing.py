from contextlib import closing
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import clickhouse_connect
from airflow.exceptions import AirflowException
from airflow.sdk import dag, get_current_context, task
from airflow.sdk.bases.hook import BaseHook


ORPHANS = """
    SELECT p.realty_id, p.user_id, p.price, p.invoice_deadline, p.created_at
    FROM fact_payments_dist AS p
    GLOBAL LEFT ANTI JOIN fact_invoice_dist AS i
        ON i.realty_id = p.realty_id AND i.deadline = p.invoice_deadline
    WHERE toStartOfMonth(subtractMonths(p.invoice_deadline, 1)) = {month:Date}
"""


def clickhouse():
    conn = BaseHook.get_connection("energosbyt_ch")
    return clickhouse_connect.get_client(
        host=conn.host, port=conn.port, username=conn.login,
        password=conn.password or "", database=conn.schema,
    )


@dag(
    dag_id="energosbyt_billing",
    schedule="0 3 11 * *",
    start_date=datetime(2023, 11, 1, tzinfo=ZoneInfo("Europe/Moscow")),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(seconds=15)},
)
def energosbyt_billing():
    @task
    def refresh_billing_month():
        start = get_current_context()["data_interval_start"]
        month = start.date().replace(day=1)
        with closing(clickhouse()) as db:
            db.command(
                "ALTER TABLE mart_billing ON CLUSTER energosbyt "
                f"DROP PARTITION {month:%Y%m} SETTINGS alter_sync = 2"
            )
            db.command("""
                INSERT INTO mart_billing_dist
                SETTINGS insert_distributed_sync = 1, insert_quorum = 2
                SELECT {month:Date}, i.realty_id, r.address,
                       sum(i.price) AS charged, sum(p.amount) AS paid,
                       toInt64(charged) - toInt64(paid)
                FROM fact_invoice_dist AS i
                GLOBAL LEFT JOIN (
                    SELECT realty_id, invoice_deadline, sum(price) AS amount
                    FROM fact_payments_dist
                    WHERE toStartOfMonth(subtractMonths(invoice_deadline, 1)) = {month:Date}
                    GROUP BY realty_id, invoice_deadline
                ) AS p ON i.realty_id = p.realty_id AND i.deadline = p.invoice_deadline
                GLOBAL LEFT JOIN dim_realty_dist AS r ON i.realty_id = r.id
                WHERE toStartOfMonth(subtractMonths(i.deadline, 1)) = {month:Date}
                GROUP BY i.realty_id, r.address
            """, parameters={"month": month})
        return month.isoformat()

    @task
    def validate_billing(month):
        params = {"month": month}
        with closing(clickhouse()) as db:
            rows, charged, paid = db.query("""
                SELECT count(), sum(charged), sum(paid)
                FROM mart_billing_dist WHERE billing_month = {month:Date}
            """, parameters=params).first_row
            invoices, total = db.query("""
                SELECT count(), sum(price) FROM fact_invoice_dist
                WHERE toStartOfMonth(subtractMonths(deadline, 1)) = {month:Date}
            """, parameters=params).first_row
            if rows != invoices or charged != total:
                raise AirflowException(
                    f"{month}: строк {rows}, счетов {invoices}, начислено {charged}, по счетам {total}"
                )
            orphans = db.query(f"SELECT count() FROM ({ORPHANS})", parameters=params).first_row[0]
        return {"month": month, "charged": charged, "paid": paid, "orphans": orphans}

    @task.branch
    def pick_path(report):
        branch = "quarantine" if report["orphans"] else "publish"
        get_current_context()["ti"].xcom_push(key="branch", value=branch)
        return branch

    @task
    def quarantine():
        report = get_current_context()["ti"].xcom_pull(task_ids="validate_billing")
        with closing(clickhouse()) as db:
            db.command(f"""
                INSERT INTO bad_payments_dist
                SETTINGS insert_distributed_sync = 1, insert_quorum = 2
                SELECT *, now() FROM ({ORPHANS})
            """, parameters={"month": report["month"]})
        return report

    @task
    def publish():
        report = get_current_context()["ti"].xcom_pull(task_ids="validate_billing")
        print(f"Витрина за {report['month']} опубликована")
        return report

    @task(trigger_rule="none_failed_min_one_success")
    def summary():
        ti = get_current_context()["ti"]
        branch = ti.xcom_pull(task_ids="pick_path", key="branch")
        report = ti.xcom_pull(task_ids=branch)
        print(f"{report['month']}: начислено {report['charged']}, оплачено {report['paid']}, "
              f"платежей без счёта {report['orphans']}")

    report = validate_billing(refresh_billing_month())
    pick_path(report) >> [publish(), quarantine()] >> summary()


energosbyt_billing()
