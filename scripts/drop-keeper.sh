#!/bin/sh
set -eu

compose() {
    docker compose --env-file .env.local "$@"
}

query() {
    compose exec -T energosbyt_ch1 clickhouse-client --query "$1"
}

keeper_timeout=${1:-30}
elapsed=0

while :; do
    tables=$(query "SELECT sum(numChildren) FROM system.zookeeper WHERE path = '/clickhouse/tables'")
    if [ "$tables" -eq 0 ]; then
        break
    fi
    if [ "$elapsed" -ge "$keeper_timeout" ]; then
        echo "Не удалось дождаться удаления таблиц в Keeper" >&2
        exit 1
    fi
    sleep 2
    elapsed=$((elapsed + 2))
done

path_query="SELECT count() FROM system.zookeeper WHERE path = '/clickhouse' AND name = 'tables'"
tables_path=$(query "$path_query")
if [ "$tables_path" -ne 0 ]; then
    printf 'rmr /clickhouse/tables 100000\ny\n' \
        | compose exec -T energosbyt_keeper1 clickhouse-keeper-client --host localhost --port 9181
fi

tables_path=$(query "$path_query")
if [ "$tables_path" -ne 0 ]; then
    echo "Не удалось очистить /clickhouse/tables" >&2
    exit 1
fi

echo "Keeper очищен"
