"""Schedule immutable snapshots. Loading, validation and publication share one DB lock."""

from datetime import UTC, datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator

for name, schedule, command in [
    ("factory_train", "@daily", "run ${TRAIN_FLAGS:-}"),
    ("factory_test", None, "run --split test"),
    ("factory_manual", None, "run --manual"),
    ("factory_evaluation", None, "evaluate"),
]:
    with DAG(
        name,
        schedule=schedule,
        start_date=datetime(2024, 1, 1, tzinfo=UTC),
        catchup=False,
        max_active_runs=1,
        default_args={"retries": 2, "retry_delay": timedelta(minutes=2)},
    ) as dag:
        BashOperator(
            task_id="execute_snapshot",
            cwd="/app",
            bash_command=f"/usr/local/bin/python -m pipeline {command}",
        )
    globals()[name] = dag
