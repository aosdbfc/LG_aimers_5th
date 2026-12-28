"""BM25 over local, versioned documentation. Never index data/ or runs/."""

import csv
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = "docs/column_dictionary.csv"


def tokens(text):
    out = []
    for term in re.findall(r"[a-z]+[0-9]*|[가-힣]+|[0-9]+", text.lower()):
        out.append(term)
        if len(term) > 2 and "가" <= term[0] <= "힣":
            out.extend(term[i : i + 2] for i in range(len(term) - 1))
    return Counter(out)


@lru_cache(maxsize=1)
def catalog():
    with (ROOT / CATALOG).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def chunks():
    for name in ("docs/domain.md", "data/README.md", "docs/modeling.md"):
        section = ""
        for n, line in enumerate(
            (ROOT / name).read_text(encoding="utf8").splitlines(), 1
        ):
            if line.startswith("#"):
                section = line.lstrip("# ")
            elif len(line.strip()) >= 12 and not line.startswith("| ---"):
                yield f"{name}#L{n}", f"{section} · {line.strip()}"
    for n, row in enumerate(catalog(), 2):
        yield (
            f"{CATALOG}#L{n}",
            " · ".join(
                row[k]
                for k in ("column", "section", "meaning_ko", "model_use", "audit_ko")
                if row[k]
            ),
        )


@lru_cache(maxsize=1)
def index():
    docs = [(ref, text, tokens(text)) for ref, text in chunks()]
    df = Counter(t for _, _, bag in docs for t in bag)
    idf = {t: math.log(1 + (len(docs) - n + 0.5) / (n + 0.5)) for t, n in df.items()}
    return docs, idf, sum(b.total() for _, _, b in docs) / len(docs)


def search(query, k=5):
    docs, idf, avg = index()
    terms = tokens(query)
    scores = []
    for ref, text, bag in docs:
        norm = 1.5 * (0.25 + 0.75 * bag.total() / avg)
        score = sum(idf[t] * bag[t] * 2.5 / (bag[t] + norm) for t in terms if t in bag)
        if score:
            scores.append((score, ref, text))
    return [{"source": r, "text": t} for _, r, t in sorted(scores, reverse=True)[:k]]
