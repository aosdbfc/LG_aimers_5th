"""Align manual records that were observable at the product decision time."""

import pandas as pd

from competition import check_ids
from domain import ID


def _utc(column):
    text = column.astype("string").str.strip()
    with_offset = text.str.contains(r"(?:Z|[+-]\d{2}:?\d{2})$", case=False, na=False)
    return pd.to_datetime(text.where(with_offset), format="mixed", utc=True, errors="coerce")


def _keys(frame, keys):
    for key in keys:
        frame[key] = frame[key].astype("string").str.strip().replace("", pd.NA).astype(object)


def align_manual(auto, manual, *, keys, values, max_age):
    keys, values = list(keys), list(values)
    age_limit = pd.Timedelta(max_age)
    if (
        not keys or len(keys) != len(set(keys))
        or set(keys) & {"decision_at", "observed_at", "logged_at", "target"}
        or pd.isna(age_limit) or age_limit <= pd.Timedelta(0)
    ):
        raise ValueError("Provide unique product keys and a positive matching window.")
    reserved = {ID, "target", "decision_at", "observed_at", "logged_at", *keys}
    if len(values) != len(set(values)) or reserved.intersection(values):
        raise ValueError("Manual values must be explicit measurement columns, excluding keys and labels.")
    check_ids(auto)
    left = auto[list(dict.fromkeys([ID, *keys, "decision_at"]))].copy()
    right = manual[[*keys, "observed_at", "logged_at", *values]].copy()
    _keys(left, keys)
    _keys(right, keys)
    for column in ("observed_at", "logged_at"):
        right[column] = _utc(right[column])
    left["decision_at"] = _utc(left["decision_at"])

    auto_valid = left[[*keys, "decision_at"]].notna().all(axis=1)
    manual_valid = (
        right[[*keys, "observed_at", "logged_at"]].notna().all(axis=1)
        & right["observed_at"].le(right["logged_at"])
    )
    unique = right.loc[manual_valid].drop_duplicates()
    conflict = unique.duplicated([*keys, "observed_at", "logged_at"], keep=False)
    ordered = unique.loc[~conflict].sort_values(["logged_at", "observed_at"], kind="stable")
    latest_measurement = ordered.groupby(keys, sort=False)["observed_at"].cummax()
    candidates = ordered.loc[ordered["observed_at"].eq(latest_measurement)]

    renamed = {column: f"manual_value_{column}" for column in values}
    if not auto_valid.any() or candidates.empty:
        selected = left.loc[auto_valid].assign(
            observed_at=pd.Series(pd.NaT, dtype="datetime64[ns, UTC]"),
            logged_at=pd.Series(pd.NaT, dtype="datetime64[ns, UTC]"),
            **{name: float("nan") for name in renamed.values()},
        )
    else:
        selected = pd.merge_asof(
            left.loc[auto_valid].sort_values("decision_at", kind="stable"),
            candidates.rename(columns=renamed), by=keys,
            left_on="decision_at", right_on="logged_at", direction="backward",
        )

    aligned = left.merge(
        selected[[ID, "observed_at", "logged_at", *renamed.values()]],
        on=ID, how="left", validate="one_to_one",
    )
    elapsed = aligned["decision_at"] - aligned["observed_at"]
    matched = elapsed.notna() & elapsed.le(age_limit)
    aligned["manual_status"] = "no_available_record"
    aligned.loc[elapsed.notna(), "manual_status"] = "stale"
    aligned.loc[matched, "manual_status"] = "matched"
    aligned.loc[~auto_valid.to_numpy(), "manual_status"] = "invalid_auto_key_or_time"
    aligned["candidate_age_minutes"] = elapsed.dt.total_seconds().div(60)

    features = aligned[[ID, "manual_status"]].copy()
    features["manual_matched"] = matched.astype("int8")
    features["manual_age_minutes"] = aligned["candidate_age_minutes"].where(matched)
    for column in renamed.values():
        features[column] = aligned[column].where(matched)

    audit = aligned.drop(columns=list(renamed.values()))
    report = {
        "auto_rows": len(auto),
        "manual_rows": len(manual),
        "invalid_auto_rows": int((~auto_valid).sum()),
        "invalid_manual_rows": int((~manual_valid).sum()),
        "duplicate_manual_rows": int(manual_valid.sum() - len(unique)),
        "conflicting_manual_rows": int(conflict.sum()),
        "raw_manual_share": len(manual) / max(len(manual) + len(auto), 1),
        "matched_coverage": float(matched.mean()) if len(matched) else None,
        "status_counts": features["manual_status"].value_counts().to_dict(),
        "max_age_minutes": age_limit.total_seconds() / 60,
    }
    return features, audit, report
