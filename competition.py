"""Load local competition tables and preserve submission IDs."""

from pathlib import Path

import numpy as np
import pandas as pd

from domain import BATCH, ID, TARGET


LABELS = {0: "Normal", 1: "AbNormal"}


def read_csv(path):
    return pd.read_csv(
        path, encoding="utf-8-sig", low_memory=False,
        dtype={ID: "string", BATCH: "string", "product_key": "string", "line": "string"},
    )


def train_table(data_dir, manual_path=None):
    frame = read_csv(Path(data_dir) / "train.csv")
    if TARGET not in frame:
        raise ValueError("train.csv must contain target.")
    target = frame.pop(TARGET).astype("string").str.strip().str.casefold().map(
        {"normal": 0, "abnormal": 1}
    )
    if target.isna().any() or target.nunique() != 2:
        raise ValueError("train.csv must contain both Normal and AbNormal labels.")
    if ID in frame:
        check_ids(frame)
    return add_manual(frame, manual_path), target.astype("int8")


def test_table(data_dir, manual_path=None):
    frame = read_csv(Path(data_dir) / "test.csv").drop(columns=TARGET, errors="ignore")
    check_ids(frame)
    return add_manual(frame, manual_path)


def check_ids(frame):
    if ID not in frame:
        raise ValueError(f"Expected a {ID} column.")
    if frame[ID].isna().any() or frame[ID].str.strip().eq("").any() or frame[ID].duplicated().any():
        raise ValueError(f"{ID} must identify exactly one row.")


def add_manual(frame, manual_path):
    if manual_path is None:
        return frame
    check_ids(frame)
    manual = read_csv(manual_path)
    check_ids(manual)
    keep = [c for c in manual if c in {ID, "manual_matched", "manual_age_minutes", "manual_status"}
            or c.startswith("manual_value_")]
    if not {"manual_matched", "manual_status"}.issubset(keep):
        raise ValueError("Create the sidecar with 00_manual_alignment.ipynb.")
    overlap = (set(keep) & set(frame)) - {ID}
    if overlap:
        raise ValueError(f"Manual columns already present in process table: {sorted(overlap)}")
    annotated = frame.merge(manual[keep], on=ID, how="left", validate="one_to_one", indicator=True)
    annotated["manual_status"] = annotated["manual_status"].where(
        annotated["_merge"].eq("both"), "missing_auto_record"
    )
    return annotated.drop(columns="_merge")


def write_submission(test, probability, threshold, output, data_dir):
    check_ids(test)
    probability = np.asarray(probability, dtype=float)
    if probability.shape != (len(test),) or not np.isfinite(probability).all():
        raise ValueError("Expected one finite probability per test row.")
    if not (0 <= probability).all() or not (probability <= 1).all() or not 0 <= threshold <= 1:
        raise ValueError("Probabilities and threshold must be in [0, 1].")
    predictions = pd.Series(np.where(probability >= threshold, LABELS[1], LABELS[0]), index=test[ID])
    directory = Path(data_dir)
    template = next((directory / name for name in ("sample_submission.csv", "submission.csv")
                     if (directory / name).is_file()), None)
    result = read_csv(template) if template else test[[ID]].copy()
    check_ids(result)
    if set(result[ID]) != set(test[ID]):
        raise ValueError("Submission template and test contain different IDs.")
    result[TARGET] = result[ID].map(predictions)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    result[[ID, TARGET]].to_csv(output, index=False, encoding="utf-8")
