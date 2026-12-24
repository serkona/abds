ARG AIRFLOW_IMAGE
FROM ${AIRFLOW_IMAGE}

RUN pip install --no-cache-dir clickhouse-connect==0.8.8
COPY start.sh /opt/airflow/start.sh
CMD ["bash", "/opt/airflow/start.sh"]
