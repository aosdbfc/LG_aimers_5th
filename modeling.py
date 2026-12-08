"""Fold-local process preprocessing and comparable imbalance strategies."""

import numpy as np
import pandas as pd
from catboost import CatBoostClassifier

from domain import domain_for


STRATEGIES = ("baseline", "class_weight", "random_over", "random_under")


def _schema(train):
    numeric, categorical = [], []
    for column in train:
        info = domain_for(column)
        series = train[column]
        distinct = series.nunique(dropna=True)
        if info["model_use"] != "candidate" or distinct == 0 or (distinct == 1 and not series.hasnans):
            continue
        if info["record_type"] == "category":
            categorical.append(column)
            continue
        present = series.notna().sum()
        parsed = pd.to_numeric(series, errors="coerce").replace([np.inf, -np.inf], np.nan)
        if present and parsed.notna().sum() / present >= 0.98:
            numeric.append(column)
        elif info["record_type"] == "manual_signal" and column.startswith("manual_value_"):
            categorical.append(column)
    if not numeric and not categorical:
        raise ValueError("No usable process features in this training fold.")
    return numeric, categorical


def _transform(frame, numeric, categorical):
    measures = frame[numeric].apply(pd.to_numeric, errors="coerce").astype("float32")
    measures = measures.replace([np.inf, -np.inf], np.nan)
    categories = frame[categorical].astype("string").fillna("__MISSING__").astype(str)
    return pd.concat([measures, categories], axis=1)


def training_rows(target, strategy, *, ratio=1 / 3, seed=110):
    """Return fit positions and weights. A ratio is AbNormal divided by Normal."""
    if strategy not in STRATEGIES or not 0 < ratio <= 1:
        raise ValueError("Use a known strategy and a sampling ratio in (0, 1].")
    y = np.asarray(target)
    if not np.isin(y, [0, 1]).all() or len(np.unique(y)) != 2:
        raise ValueError("Training fold must contain both Normal and AbNormal.")
    normal, abnormal = np.flatnonzero(y == 0), np.flatnonzero(y == 1)
    indices = np.arange(len(y))
    weights = None
    rng = np.random.default_rng(seed)

    if strategy == "class_weight":
        weights = np.where(y == 1, len(normal) / len(abnormal), 1.0)
    elif strategy == "random_over":
        extra = max(0, int(np.ceil(len(normal) * ratio)) - len(abnormal))
        indices = rng.permutation(np.r_[indices, rng.choice(abnormal, size=extra, replace=True)])
    elif strategy == "random_under":
        keep = min(len(normal), int(np.floor(len(abnormal) / ratio)))
        indices = rng.permutation(np.r_[abnormal, rng.choice(normal, size=keep, replace=False)])
    return indices, weights


def predict_catboost(train, target, inference, *, strategy="baseline", ratio=1 / 3, iterations=160, seed=110):
    numeric, categorical = _schema(train)
    rows, weights = training_rows(target, strategy, ratio=ratio, seed=seed)
    train_frame = _transform(train.iloc[rows], numeric, categorical)
    inference_frame = _transform(inference, numeric, categorical)
    model = CatBoostClassifier(
        iterations=iterations, depth=5, learning_rate=0.06, loss_function="Logloss",
        cat_features=categorical, random_seed=seed, thread_count=4, verbose=False,
        allow_writing_files=False,
    )
    model.fit(train_frame, np.asarray(target)[rows], sample_weight=weights)
    return model.predict_proba(inference_frame, thread_count=4)[:, 1]
