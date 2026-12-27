"""Commit one batch at a time, then atomically switch the published snapshot."""

import json
import os
import subprocess
from contextlib import contextmanager

import pandas as pd
import psycopg
from psycopg.types.json import Jsonb

from domain import BATCH, ID, TARGET
from pipeline.prepare import FEATURES, GROUPS, ROOT, prepare


def archive(folder):
    if not os.getenv("MINIO_ENDPOINT"):
        return
    from minio import Minio

    client = Minio(
        os.environ["MINIO_ENDPOINT"],
        access_key=os.environ["MINIO_ROOT_USER"],
        secret_key=os.environ["MINIO_ROOT_PASSWORD"],
        secure=False,
    )
    bucket = "manufacturing"
    if not client.bucket_exists(bucket):
        client.make_bucket(bucket)
    meta = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    for name in [*meta["artifacts"], "manifest.json"]:
        path = folder / name
        layer = "bronze" if path.suffix == ".csv" else "silver"
        if path.name == "quarantine.json":
            layer = "quarantine"
        key = f"{layer}/{folder.parent.name}/{folder.name}/{path.name}"
        from minio.error import S3Error

        from pipeline.prepare import digest

        checksum = meta["artifacts"].get(name) or digest(path)
        try:
            found = client.stat_object(bucket, key)
            if found.metadata.get("x-amz-meta-sha256") == checksum:
                continue
        except S3Error as exc:
            if exc.code not in ("NoSuchKey", "NoSuchObject", "NotFound"):
                raise
        client.fput_object(bucket, key, str(path), metadata={"sha256": checksum})


def copy(cur, table, rows):
    # Table names are fixed internally. Values always use COPY's row adapter.
    with cur.copy(f"COPY factory.{table} FROM STDIN") as writer:
        for row in rows:
            writer.write_row(row)


def manual_lookup(folder):
    if not (folder / "manual.parquet").exists():
        return {}
    frame = pd.read_parquet(folder / "manual.parquet")
    audit = pd.read_parquet(folder / "audit.parquet")
    merged = frame.merge(
        audit[[ID, "decision_at", "observed_at", "logged_at"]],
        on=ID,
        validate="one_to_one",
    )
    return {
        r[ID]: (
            r["manual_status"],
            Jsonb(
                {
                    k: v
                    for k, v in r.items()
                    if k.startswith("manual_") and k != "manual_status"
                }
            ),
            r["decision_at"],
            r["observed_at"],
            r["logged_at"],
        )
        for r in json.loads(
            merged.to_json(orient="records", date_format="iso", date_unit="ns")
        )
    }


def insert_part(cur, folder, batch, lookup):
    v = folder.name
    part = batch["part"]
    cur.execute(
        "insert into ingest_batch values(%s,%s,%s,%s) on conflict do nothing returning part",
        (v, part, batch["accepted"], batch["rows"]),
    )
    if not cur.fetchone():
        return
    rows = pd.read_parquet(folder / part).to_dict("index")
    if len(rows) != batch["accepted"]:
        raise ValueError("Parquet count mismatch")
    copy(
        cur, "product", ((v, i, part, r.get(ID), r.get(BATCH)) for i, r in rows.items())
    )
    for stage, columns in GROUPS.items():
        copy(
            cur,
            "process_" + stage.lower(),
            (
                (
                    v,
                    i,
                    r["Wip Line_" + stage],
                    r["Equipment_" + stage],
                    r["Model.Suffix_" + stage],
                    Jsonb({k: r[k] for k in columns}),
                )
                for i, r in rows.items()
            ),
        )
    copy(
        cur,
        "quality_result",
        ((v, i, r[TARGET]) for i, r in rows.items() if TARGET in r),
    )
    copy(
        cur,
        "manual_alignment",
        ((v, i, *lookup[r[ID]]) for i, r in rows.items() if r.get(ID) in lookup),
    )
    copy(
        cur,
        "data_quality_log",
        (
            (v, part, k, t["missing"], t.get("invalid"), t.get("zeros"))
            for k, t in batch["profile"].items()
        ),
    )


def load(conn, folder):
    meta = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    v = folder.name
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "insert into snapshot(version,split,total,rejected,manifest) values(%s,%s,%s,%s,%s) on conflict do nothing returning version",
            (
                v,
                meta["split"],
                meta["total"],
                meta["rejected"],
                Jsonb({k: x for k, x in meta.items() if k != "batches"}),
            ),
        )
        if cur.fetchone():
            copy(
                cur,
                "quarantine",
                (
                    (v, i, r)
                    for i, r in json.loads((folder / "quarantine.json").read_text())
                ),
            )
    lookup = manual_lookup(folder)
    for batch in meta["batches"]:
        with conn.transaction(), conn.cursor() as cur:
            insert_part(cur, folder, batch, lookup)
    if meta["rejected"]:
        raise ValueError(
            "Quarantined records block publication. Correct the source and rerun."
        )
    for table in [
        "product",
        *["process_" + s.lower() for s in GROUPS],
        "quality_result",
    ]:
        expected = (
            0
            if table == "quality_result" and meta["split"] == "test"
            else meta["total"]
        )
        if (
            conn.execute(
                f"select count(*) from {table} where version=%s", (v,)
            ).fetchone()[0]
            != expected
        ):
            raise ValueError(f"Count mismatch in {table}")


@contextmanager
def session():
    with psycopg.connect(autocommit=True) as conn:
        conn.execute("select pg_advisory_lock(527005)")
        conn.execute((ROOT / "pipeline/schema.sql").read_text())
        yield conn


def run(split, size, manual):
    with session() as conn:
        rid = conn.execute(
            "insert into pipeline_run(split,status) values(%s,'running') returning run_id",
            (split,),
        ).fetchone()[0]
        try:
            folder = prepare(split, size=size, manual=manual)
            v = folder.name
            conn.execute("update pipeline_run set version=%s where run_id=%s", (v, rid))
            archive(folder)
            load(conn, folder)
            subprocess.run(
                [
                    "dbt",
                    "build",
                    "--profiles-dir",
                    ".",
                    "--vars",
                    json.dumps({"candidate": v, "features": FEATURES}),
                ],
                cwd=ROOT / "warehouse",
                check=True,
            )
            with conn.transaction():
                conn.execute(
                    """insert into published(split,version) values(%s,%s)
                  on conflict(split) do update set version=excluded.version,published_at=now()
                  where published.version<>excluded.version""",
                    (split, v),
                )
                # The current transaction sees the new pointer. Readers still see the old one.
                valid = conn.execute(
                    """
                    select count(*) = (select total from snapshot where version=%s)
                      and bool_and(features is not null
                          and not (features ?| array['target','Set ID','Workorder_Dam']))
                    from analytics.mart_ml_features where version=%s
                """,
                    (v, v),
                ).fetchone()[0]
                if not valid:
                    raise ValueError("Candidate feature view validation failed")
                conn.execute(
                    "update pipeline_run set status='success',finished_at=now() where run_id=%s",
                    (rid,),
                )
            print("Published", split, v)
        except Exception as exc:
            conn.execute(
                "update pipeline_run set status='failed',finished_at=now(),error=%s where run_id=%s",
                (type(exc).__name__, rid),
            )
            raise
