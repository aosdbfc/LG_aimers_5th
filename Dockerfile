FROM python:3.11-slim AS app
WORKDIR /app
ENV PYTHONUNBUFFERED=1 DBT_SEND_ANONYMOUS_USAGE_STATS=false
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
COPY pipeline/requirements.txt pipeline/
RUN pip install --no-cache-dir -r pipeline/requirements.txt
COPY *.py ./
COPY pipeline pipeline
COPY docs/column_dictionary.csv docs/
COPY warehouse warehouse
CMD ["python", "-m", "pipeline", "run"]

FROM app AS scheduler
RUN python -m venv /opt/airflow-env && /opt/airflow-env/bin/pip install --no-cache-dir "apache-airflow==2.11.0" --constraint https://raw.githubusercontent.com/apache/airflow/constraints-2.11.0/constraints-3.11.txt
ENV AIRFLOW_HOME=/opt/state AIRFLOW__CORE__DAGS_FOLDER=/app/dags AIRFLOW__CORE__LOAD_EXAMPLES=False AIRFLOW__CORE__EXECUTOR=SequentialExecutor
COPY dags dags
CMD ["/opt/airflow-env/bin/airflow","standalone"]
