set -e

python - <<'PY'
import json
import os
from pathlib import Path

Path("passwords.json").write_text(json.dumps({os.environ["AIRFLOW_USER"]: os.environ["AIRFLOW_PASSWORD"]}))
Path("connections.json").write_text(json.dumps({
    "energosbyt_ch": {
        "conn_type": "generic",
        "host": "energosbyt_ch1",
        "port": 8123,
        "login": os.environ["CLICKHOUSE_USER"],
        "password": os.environ["CLICKHOUSE_PASSWORD"],
        "schema": os.environ["CLICKHOUSE_DATABASE"],
    }
}))
PY

airflow db migrate
airflow connections import connections.json --overwrite
airflow dag-processor &
airflow scheduler &
exec airflow api-server --workers 1
