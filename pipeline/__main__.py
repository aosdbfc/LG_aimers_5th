import argparse
import json
import os
import time

from pipeline.load import run, session
from pipeline.prepare import ROOT, SOURCE, STORE, digest, prepare, save


def evaluate():
    from functools import partial

    import pandas as pd

    from competition import train_table
    from evaluation import compare, make_plan
    from modeling import predict_catboost

    with session() as conn:
        row = conn.execute(
            "select version from published where split='train'"
        ).fetchone()
        if not row:
            raise ValueError("Publish train first")
        folder = STORE / "train" / row[0]
        meta = json.loads((folder / "manifest.json").read_text())
        if any(digest(folder / k) != v for k, v in meta["artifacts"].items()):
            raise ValueError("Snapshot changed")
        side = None
        if (folder / "manual.parquet").exists():
            side = folder / "features.csv"
            pd.read_parquet(folder / "manual.parquet").to_csv(side, index=False)
        frame, target = train_table(folder, side)
    plan = make_plan(frame, target)
    result, _ = compare(
        frame,
        target,
        plan,
        {"baseline": partial(predict_catboost, strategy="baseline")},
    )
    save(
        folder / f"evaluation-{time.time_ns()}.json",
        {
            "version": row[0],
            "protocol": plan.protocol,
            "results": result,
            "git": os.getenv("GIT_SHA", "unknown"),
            "code": {
                k: digest(ROOT / k)
                for k in ("modeling.py", "evaluation.py", "competition.py")
            },
        },
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["prepare", "run", "evaluate"])
    ap.add_argument("--split", choices=["train", "test"], default="train")
    ap.add_argument("--size", type=int, default=2000)
    ap.add_argument("--manual", action="store_true")
    args = ap.parse_args()
    if args.action == "evaluate":
        evaluate()
    elif args.action == "prepare":
        print(prepare(args.split, SOURCE, STORE, args.size, args.manual))
    else:
        run(args.split, args.size, args.manual)


if __name__ == "__main__":
    main()
