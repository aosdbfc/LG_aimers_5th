"""Measure the same work-order aggregation on the same snapshot."""

import argparse
import json
import time
from pathlib import Path

import pandas as pd

from domain import BATCH
from pipeline.prepare import digest, save


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--spark", action="store_true")
    args = parser.parse_args()
    folder = args.folder
    meta = json.loads((folder / "manifest.json").read_text())
    if meta["rejected"]:
        raise ValueError("Benchmark a clean snapshot")
    csv = folder / (meta["split"] + ".csv")
    files = [folder / b["part"] for b in meta["batches"]]
    if any(digest(p) != meta["artifacts"][p.name] for p in [csv, *files]):
        raise ValueError("Snapshot changed")
    metrics = {
        "version": folder.name,
        "csv_bytes": csv.stat().st_size,
        "parquet_bytes": sum(p.stat().st_size for p in files),
    }
    start = time.perf_counter()
    expected = (
        pd.read_csv(csv, usecols=[BATCH], dtype="string", keep_default_na=False)[BATCH]
        .value_counts()
        .to_dict()
    )
    metrics["csv_seconds"] = time.perf_counter() - start
    start = time.perf_counter()
    actual = (
        pd.concat([pd.read_parquet(p, columns=[BATCH]) for p in files])[BATCH]
        .value_counts()
        .to_dict()
    )
    metrics["parquet_seconds"] = time.perf_counter() - start
    if actual != expected:
        raise ValueError("Aggregation mismatch")
    if args.spark:
        from pyspark.sql import SparkSession

        spark = (
            SparkSession.builder.master("local[2]").appName("workorders").getOrCreate()
        )
        try:
            start = time.perf_counter()
            counts = (
                spark.read.parquet(*map(str, files)).groupBy(BATCH).count().collect()
            )
            metrics["spark_seconds"] = time.perf_counter() - start
            if {r[0]: r[1] for r in counts} != expected:
                raise ValueError("Spark aggregation mismatch")
        finally:
            spark.stop()
    save(folder / "benchmark.json", metrics)
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
