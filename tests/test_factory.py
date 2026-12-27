"""Small contract fixtures only. No competition records are distributed."""

import json
import os

import pandas as pd
import pytest

from domain import BATCH, ID, TARGET
from pipeline.prepare import COLUMNS, FEATURES, GROUPS, prepare


def fixture(path, n=4):
    df = pd.DataFrame("0", index=range(n), columns=COLUMNS)
    df[ID] = [f"00{i}" for i in range(n)]
    df[TARGET] = ["Normal", "AbNormal"] * (n // 2)
    df[BATCH] = [f"W{i // 2}" for i in range(n)]
    df["Wip Line_Dam"] = "A"
    return df


def write(path, df):
    df.to_csv(path / "train.csv", index=False)


def test_contract(tmp_path):
    assert [len(GROUPS[k]) for k in ("Dam", "Fill1", "Fill2", "AutoClave")] == [
        217,
        97,
        127,
        22,
    ]
    assert len(FEATURES) == 154 and not {ID, TARGET, BATCH}.intersection(FEATURES)
    df = fixture(tmp_path).drop(columns=ID)
    write(tmp_path, df)
    out = prepare("train", tmp_path, tmp_path / "runs", 2)
    meta = json.loads((out / "manifest.json").read_text())
    assert meta["total"] == 4 and meta["rejected"] == 0
    assert list(pd.read_parquet(out / "part-000001.parquet").index) == [3, 4]
    assert out == prepare("train", tmp_path, tmp_path / "runs", 2)
    write(tmp_path, df.drop(columns=BATCH))
    with pytest.raises(ValueError, match="Schema"):
        prepare("train", tmp_path, tmp_path / "runs")


def test_cross_part_duplicate_and_label(tmp_path):
    df = fixture(tmp_path)
    df.loc[3, ID] = df.loc[0, ID]
    df.loc[2, TARGET] = "?"
    write(tmp_path, df)
    folder = prepare("train", tmp_path, tmp_path / "runs", 2)
    assert [k for k, _ in json.loads((folder / "quarantine.json").read_text())] == [
        1,
        3,
        4,
    ]
    assert len(pd.read_parquet(folder / "part-000001.parquet")) == 0
    fixture(tmp_path).to_csv(tmp_path / "test.csv", index=False)
    out = prepare("test", tmp_path, tmp_path / "runs")
    frame = pd.read_parquet(out / "part-000000.parquet")
    assert TARGET not in frame and frame.iloc[0][ID] == "000"


def test_alignment(tmp_path, monkeypatch):
    from pipeline.load import manual_lookup

    monkeypatch.setenv("MANUAL_COLUMNS", "pressure")
    df = fixture(tmp_path)
    write(tmp_path, df)
    (tmp_path / "auto_events.csv").write_text(
        "Set ID,product_key,line,decision_at\n000,x,A,2024-01-01T10:00:00Z\n001,x,A,2024-01-01T12:00:00Z\n"
    )
    (tmp_path / "manual_measurements.csv").write_text(
        "product_key,line,observed_at,logged_at,pressure\nx,A,2024-01-01T09:30:00Z,2024-01-01T09:45:00Z,2\nx,A,2024-01-01T09:59:00Z,2024-01-01T10:01:00Z,3\n"
    )
    folder = prepare("train", tmp_path, tmp_path / "runs", manual=True)
    lookup = manual_lookup(folder)
    assert lookup["000"][1].obj["manual_value_pressure"] == "2"
    assert lookup["001"][0] == "stale"
    assert lookup["001"][1].obj["manual_value_pressure"] is None


@pytest.mark.skipif(
    os.getenv("TEST_DB") != "1", reason="requires disposable PostgreSQL"
)
def test_publication(tmp_path, monkeypatch):
    from functools import partial

    import pipeline.load as loader

    monkeypatch.setattr(
        loader, "prepare", partial(prepare, source=tmp_path, store=tmp_path / "runs")
    )
    df = fixture(tmp_path)
    write(tmp_path, df)
    loader.run("train", 2, False)
    loader.run("train", 2, False)
    df.loc[0, TARGET] = "bad"
    write(tmp_path, df)
    with pytest.raises(ValueError, match="Quarantined"):
        loader.run("train", 2, False)
    with loader.session() as conn:
        assert conn.execute(
            "select count(*) from analytics.fact_production"
        ).fetchone() == (4,)
        assert conn.execute(
            "select inspected,defects from analytics.mart_line_quality"
        ).fetchone() == (4, 2)
        assert conn.execute(
            "select count(*) from analytics.mart_ml_features where features ? 'target'"
        ).fetchone() == (0,)


def test_benchmark_and_recovery(tmp_path, monkeypatch):
    from pipeline.bench import main

    df = fixture(tmp_path)
    write(tmp_path, df)
    folder = prepare("train", tmp_path, tmp_path / "runs")
    file = folder / "part-000000.parquet"
    file.write_bytes(b"broken")
    monkeypatch.setattr("sys.argv", ["bench", str(folder)])
    with pytest.raises(ValueError, match="changed"):
        main()
    assert folder == prepare("train", tmp_path, tmp_path / "runs")
    main()
    assert json.loads((folder / "benchmark.json").read_text())["version"] == folder.name


def test_model_bridge(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from unittest.mock import MagicMock

    from pipeline import __main__ as cli

    df = fixture(tmp_path, 40)
    df["Equipment_Dam"] = ["A", "B", "C", "D"] * 10
    write(tmp_path, df)
    folder = prepare("train", tmp_path, tmp_path / "runs")

    @contextmanager
    def published():
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = (folder.name,)
        yield conn

    monkeypatch.setattr(cli, "session", published)
    monkeypatch.setattr(cli, "STORE", tmp_path / "runs")
    cli.evaluate()
    report = json.loads(next(folder.glob("evaluation-*.json")).read_text())
    assert report["protocol"] == "grouped:Workorder_Dam"
    assert report["version"] == folder.name
