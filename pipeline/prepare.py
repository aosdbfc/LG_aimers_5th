"""Immutable local snapshots. All row numbers are one-based CSV data records."""

import csv
import hashlib
import json
import os
import shutil
from pathlib import Path

import pandas as pd

from alignment import align_manual
from domain import ID, STAGES, TARGET

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "docs/column_dictionary.csv"
SOURCE = Path(os.getenv("INPUT_DIR", "data"))
STORE = Path(os.getenv("OUTPUT_DIR", "runs/warehouse"))
SPEC = pd.read_csv(CATALOG).set_index("column")
COLUMNS = SPEC.index.drop([ID, TARGET]).tolist()
GROUPS = {s: SPEC.index[SPEC.process.eq(s)].tolist() for s in STAGES}
FEATURES = SPEC.index[SPEC.model_use.eq("candidate")].tolist()


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def save(path, obj):
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf8"
    )
    temp.replace(path)


def validate(path, split):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, strict=True)
        names = next(reader, [])
        required = set(COLUMNS + [TARGET if split == "train" else ID])
        missing = required - set(names)
        extra = set(names) - set(SPEC.index)
        if missing or extra or len(names) != len(set(names)):
            raise ValueError(
                f"Schema mismatch: missing={sorted(missing)}, unknown={sorted(extra)}, duplicate={len(names) != len(set(names))}"
            )
        for row in reader:
            if len(row) != len(names) or any("\x00" in cell for cell in row):
                raise ValueError(f"Malformed record near line {reader.line_num}")


def profile(df):
    result = {}
    for name in COLUMNS:
        s = df[name].str.strip().replace("", pd.NA)
        item = {"missing": int(s.isna().sum())}
        if SPEC.at[name, "record_type"] == "collected":
            n = pd.to_numeric(s, errors="coerce").replace(
                [float("inf"), float("-inf")], pd.NA
            )
            item.update(
                invalid=int((n.isna() & s.notna()).sum()), zeros=int(n.eq(0).sum())
            )
        result[name] = item
    return result


def align(folder, ids, values):
    if ids is None:
        raise ValueError("Manual alignment requires mapped Set ID in the input")
    auto, manual = [
        pd.read_csv(folder / f"{x}.csv", dtype="string", keep_default_na=False)
        for x in ("auto_events", "manual_measurements")
    ]
    auto[ID] = auto[ID].str.strip()
    if not set(ids).intersection(auto[ID]):
        raise ValueError("No matching Set ID in auto_events")
    summary = {}
    for minutes in (15, 30, 60, 120):
        features, audit, report = align_manual(
            auto,
            manual,
            keys=("product_key", "line"),
            values=values,
            max_age=f"{minutes}min",
        )
        summary[minutes] = report
        if minutes == 60:
            features.to_parquet(folder / "manual.parquet", index=False)
            audit.to_parquet(folder / "audit.parquet", index=False)
    save(folder / "windows.json", summary)


def prepare(split, source=SOURCE, store=STORE, size=2000, manual=False):
    if split not in ("train", "test") or size < 1:
        raise ValueError("Invalid split or batch size")
    files = [f"{split}.csv"] + (
        ["auto_events.csv", "manual_measurements.csv"] if manual else []
    )
    values = (
        [x.strip() for x in os.getenv("MANUAL_COLUMNS", "").split(",") if x.strip()]
        if manual
        else []
    )
    inputs = {name: digest(source / name) for name in files}
    config = {
        "split": split,
        "inputs": inputs,
        "size": size,
        "values": values,
        "catalog": digest(CATALOG),
        "code": {
            p.name: digest(p)
            for p in [
                Path(__file__),
                ROOT / "alignment.py",
                ROOT / "domain.py",
                ROOT / "pipeline/load.py",
            ]
        },
    }
    version = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    folder = store / split / version
    folder.mkdir(parents=True, exist_ok=True)
    manifest = folder / "manifest.json"
    if manifest.exists():
        meta = json.loads(manifest.read_text(encoding="utf8"))
        if all(
            (folder / k).exists() and digest(folder / k) == v
            for k, v in meta["artifacts"].items()
        ):
            return folder
    for name in files:
        shutil.copyfile(source / name, folder / name)
        if digest(folder / name) != inputs[name]:
            raise ValueError("Source changed during ingestion")
    path = folder / files[0]
    try:
        validate(path, split)
    except ValueError as exc:
        save(folder / "schema_error.json", {"error": str(exc)})
        raise
    batches = []
    offset = 0
    all_ids = []
    for i, df in enumerate(
        pd.read_csv(path, chunksize=size, dtype="string", keep_default_na=False)
    ):
        df.index = pd.RangeIndex(offset + 1, offset + 1 + len(df), name="row_no")
        offset += len(df)
        if ID in df:
            df[ID] = df[ID].str.strip()
            all_ids.extend(df[ID])
        if split == "train":
            df[TARGET] = (
                df[TARGET]
                .str.strip()
                .str.lower()
                .map({"normal": "Normal", "abnormal": "AbNormal"})
                .astype("string")
            )
        else:
            df = df.drop(columns=[TARGET], errors="ignore")
        name = f"part-{i:06}.parquet"
        df.to_parquet(folder / name, index=True, compression="zstd")
        batches.append({"part": name, "rows": len(df)})
    if not offset:
        raise ValueError("Empty snapshot")
    ids = (
        pd.Series(all_ids, dtype="string", index=range(1, offset + 1))
        if all_ids
        else None
    )
    bad_ids = (
        set(ids.index[ids.duplicated(False) | ids.eq("")]) if ids is not None else set()
    )
    if manual:
        align(folder, ids, values)
    rejected = []
    for batch in batches:
        file = folder / batch["part"]
        df = pd.read_parquet(file)
        reason = pd.Series("", index=df.index)
        if split == "train":
            reason[df[TARGET].isna()] = "invalid_target"
        reason[df.index.isin(bad_ids)] = "invalid_or_duplicate_id"
        rejected.extend((int(k), v) for k, v in reason[reason.ne("")].items())
        valid = df.loc[reason.eq("")]
        batch["accepted"] = len(valid)
        batch["profile"] = profile(valid)
        valid.to_parquet(file, index=True, compression="zstd")
    save(folder / "quarantine.json", rejected)
    artifacts = {
        p.name: digest(p)
        for p in folder.iterdir()
        if p.suffix in (".csv", ".parquet")
        or p.name in ("windows.json", "quarantine.json")
    }
    save(
        manifest,
        dict(
            config,
            version=version,
            total=offset,
            rejected=len(rejected),
            batches=batches,
            artifacts=artifacts,
        ),
    )
    return folder
