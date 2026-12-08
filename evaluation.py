"""Compare imbalance strategies with fold-tuned thresholds and a fixed holdout."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.metrics import (
    average_precision_score, confusion_matrix, f1_score, precision_recall_curve,
    precision_score, recall_score,
)
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold

from domain import BATCH


@dataclass(frozen=True)
class SplitPlan:
    development: np.ndarray
    holdout: np.ndarray
    folds: list
    protocol: str


def _folds(target, groups, n_splits, seed):
    rows = np.zeros(len(target))
    if groups is None:
        splitter = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed)
        parts = list(splitter.split(rows, target))
    else:
        if groups.nunique() < n_splits:
            raise ValueError("Not enough distinct batches for the chosen group folds.")
        splitter = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
        parts = list(splitter.split(rows, target, groups))
    if any(target.iloc[train].nunique() != 2 or target.iloc[valid].nunique() != 2 for train, valid in parts):
        raise ValueError("A fold has one label. Reduce fold counts or check how defects are grouped.")
    return parts


def make_plan(frame, target, *, group_column=BATCH, outer_folds=5, inner_folds=3, seed=110):
    groups = None
    if group_column in frame:
        batch = frame[group_column].astype("string").str.strip().replace("", pd.NA)
        if batch.notna().any():
            groups = batch.fillna("__MISSING_BATCH__")
    development, holdout = _folds(target, groups, outer_folds, seed)[0]
    development_groups = groups.iloc[development] if groups is not None else None
    inner = _folds(target.iloc[development], development_groups, inner_folds, seed)
    folds = [(development[train], development[valid]) for train, valid in inner]
    protocol = f"grouped:{group_column}" if groups is not None else "row_stratified"
    return SplitPlan(development, holdout, folds, protocol)


def choose_threshold(actual, probability):
    precision, recall, thresholds = precision_recall_curve(actual, probability)
    total = precision[:-1] + recall[:-1]
    f1 = np.divide(2 * precision[:-1] * recall[:-1], total, out=np.zeros_like(total), where=total > 0)
    # Prefer fewer alerts if more than one threshold has the same F1.
    best = np.flatnonzero(np.isclose(f1, f1.max(), rtol=0, atol=1e-12))[-1]
    return float(thresholds[best])


def scores(actual, probability, threshold):
    predicted = np.asarray(probability) >= threshold
    tn, fp, fn, tp = confusion_matrix(actual, predicted, labels=[0, 1]).ravel()
    return {
        "rows": len(actual), "abnormal": int(np.sum(actual)),
        "abnormal_f1": float(f1_score(actual, predicted, zero_division=0)),
        "precision": float(precision_score(actual, predicted, zero_division=0)),
        "recall": float(recall_score(actual, predicted, zero_division=0)),
        "average_precision": (
            float(average_precision_score(actual, probability)) if 0 < np.sum(actual) < len(actual) else None
        ),
        "alert_rate": float(predicted.mean()),
        "tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp),
    }


def compare(frame, target, plan, predictors):
    reports, holdout_probability = {}, {}
    for name, predict in predictors.items():
        oof = np.full(len(target), np.nan)
        for train, valid in plan.folds:
            oof[valid] = predict(frame.iloc[train], target.iloc[train], frame.iloc[valid])

        y_dev, oof_dev = target.iloc[plan.development], oof[plan.development]
        threshold = choose_threshold(y_dev, oof_dev)
        probability = predict(
            frame.iloc[plan.development], y_dev, frame.iloc[plan.holdout],
        )
        y_holdout = target.iloc[plan.holdout]
        reports[name] = {
            "threshold": threshold,
            "development_oof_f1": scores(y_dev, oof_dev, threshold)["abnormal_f1"],
            "holdout_at_0_5": scores(y_holdout, probability, 0.5),
            "holdout_tuned": scores(y_holdout, probability, threshold),
        }
        holdout_probability[name] = probability
    return reports, holdout_probability


def comparison_table(reports):
    return pd.DataFrame(
        {
            "strategy": name, "threshold": r["threshold"],
            "development_oof_f1": r["development_oof_f1"],
            "holdout_f1_at_0_5": r["holdout_at_0_5"]["abnormal_f1"],
            **r["holdout_tuned"],
        }
        for name, r in reports.items()
    )


def score_by_group(frame, actual, probability, threshold, columns):
    rows = []
    for column in columns:
        if column not in frame:
            continue
        groups = frame[column].astype("string").fillna("__MISSING__")
        for value in groups.unique():
            positions = groups.eq(value).to_numpy(dtype=bool)
            rows.append({
                "column": column, "group": value,
                **scores(actual.iloc[positions], probability[positions], threshold),
            })
    return pd.DataFrame(rows)
