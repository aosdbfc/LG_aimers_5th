"""Independent raw CSV checks against the running HTTP service. No DB credentials."""

import argparse
import csv
import hashlib
import json
import math
import os
import time
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from pathlib import Path

import httpx

from quality_agent.ollama_cpu import verify_cpu

GROUPS = {
    "equipment": ("Equipment_Dam", "설비"),
    "line": ("Wip Line_Dam", "라인"),
    "model": ("Model.Suffix_Dam", "사양"),
}


def reference(path):
    tables = {k: {} for k in GROUPS}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            label = row["target"].strip().lower()
            if label not in {"normal", "abnormal"}:
                raise ValueError("Invalid label")
            for key, (field, _) in GROUPS.items():
                name = row[field]
                if name.strip():
                    counts = tables[key].setdefault(name, [0, 0])
                    counts[0] += 1
                    counts[1] += int(label == "abnormal")
    return tables


def expected(table, minimum):
    ranking = sorted(
        ((k, n, d) for k, (n, d) in table.items() if n >= minimum),
        key=lambda x: (-Fraction(x[2], x[1]), -x[1], x[0].encode()),
    )
    return [
        (
            k,
            n,
            d,
            (Decimal(d * 100) / n).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP),
        )
        for k, n, d in ranking[:3]
    ]


def bench(client, tables, repeats):
    records = []
    for _ in range(repeats):
        for group, (_, name) in GROUPS.items():
            for minimum in (1, 100):
                gold = expected(tables[group], minimum)
                q = f"검사 건수 {minimum}건 이상인 Dam {name}별 불량률 상위 3개를 조회해 줘."
                record = {"question": q, "correct": False}
                start = time.perf_counter()
                try:
                    response = client.post("/ask", json={"question": q})
                    response.raise_for_status()
                    body = response.json()
                    p = body["plan"]
                    record["plan"] = p
                    rows = (body.get("result") or {}).get("rows", [])
                    record["versions"] = sorted({r["version"] for r in rows})
                    right_plan = all(
                        p.get(k) == v
                        for k, v in {
                            "task": "defect",
                            "group": group,
                            "minimum": minimum,
                            "limit": 3,
                            "member": "",
                            "order": "highest",
                        }.items()
                    )
                    if right_plan and body.get("result") is not None:
                        actual = [
                            (
                                r["group_id"],
                                r["inspected"],
                                r["defects"],
                                Decimal(str(r["defect_pct"])),
                            )
                            for r in rows
                        ]
                        record["correct"] = actual == gold
                except (
                    httpx.HTTPError,
                    KeyError,
                    ValueError,
                    TypeError,
                    ArithmeticError,
                ) as exc:
                    record["error"] = type(exc).__name__
                record["ms"] = round((time.perf_counter() - start) * 1000)
                records.append(record)
    return records


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, choices=range(1, 101), default=1)
    opts = parser.parse_args()
    path = Path("data/train.csv")
    with path.open("rb") as f:
        checksum = hashlib.file_digest(f, "sha256").hexdigest()
    tables = reference(path)
    with httpx.Client(
        base_url=os.environ.get("AGENT_URL", "http://127.0.0.1:8081"),
        timeout=650,
        trust_env=False,
    ) as client:
        client.post(
            "/ask", json={"question": "Dam 설비별 불량률 상위 3개를 조회해 줘."}
        ).raise_for_status()
        info = verify_cpu()
        records = bench(client, tables, opts.repeats)
    times = sorted(r["ms"] for r in records)
    versions = {v for r in records for v in r.get("versions", [])}
    passed = sum(r["correct"] for r in records)
    summary = {
        "passed": passed,
        "total": len(times),
        "p50_ms": times[math.ceil(0.5 * len(times)) - 1],
        "p95_ms": times[math.ceil(0.95 * len(times)) - 1],
        "one_snapshot": len(versions) == 1,
    }
    report = {
        "summary": summary,
        "model": info,
        "csv_sha256": checksum,
        "records": records,
    }
    dest = Path("runs/cpu") / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ.json")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print(dest, summary)
    if passed != len(times) or len(versions) != 1:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
