"""Build a private offline report from the published PostgreSQL views."""

from datetime import UTC, datetime
from html import escape

import psycopg

from pipeline.prepare import STORE

PANELS = {
    "라인별 품질": 'select line_id, inspected, defects, round(100*defect_rate,2) as "불량률(%)" from analytics.mart_line_quality order by inspected desc limit 20',
    "설비별 품질": 'select equipment_id, inspected, defects, round(100*defect_rate,2) as "불량률(%)" from analytics.mart_equipment_quality order by defects desc limit 20',
    "결측률 변화 상위 20건": """select split, part, field, missing, invalid, zeros, round(missing_rate*100,2) as "결측률(%)",
    round(missing_rate_change*100,2) as "직전 배치 대비(%p)" from analytics.mart_data_quality
    order by abs(missing_rate_change) desc nulls last,missing desc limit 20""",
    "수기 기록 연결": """select split,line_id,manual_status,products,round(100*share,2) as "비율(%)"
        from analytics.mart_manual_coverage order by products desc limit 30""",
    "최근 실행": """select run_id,split, left(version,10) as version,status,started_at,
        round(extract(epoch from finished_at-started_at),2) as seconds,error
        from factory.pipeline_run order by run_id desc limit 20""",
}


def table(cur):
    headers = "".join(f"<th>{escape(f.name)}</th>" for f in cur.description)
    body = []
    for row in cur:
        cells = "".join(
            "<td>" + (escape(str(v)) if v is not None else "—") + "</td>" for v in row
        )
        body.append(f"<tr>{cells}</tr>")
    return (
        f"<table><tr>{headers}</tr>{''.join(body)}</table>"
        if body
        else "<p>표시할 데이터가 없습니다.</p>"
    )


def main():
    page = """<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
    <title>공정 품질 보고서</title><style>
    body{max-width:1140px;margin:3em auto;padding:0 4%;font:15px system-ui;color:#132940;background:#f3f6f8}
    section{background:white;margin:1.6em 0;padding:1.5em;border:1px solid #dae2eb;overflow:auto}
    h2{margin-top:0;font-size:19px;color:#08645e}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
    td,th{text-align:right;padding:10px;border-bottom:1px solid #e4e8ee}td:first-child,th:first-child{text-align:left}
    th{background:#edf5f5}tr:hover{background:#faf4df}</style>
    <h1>디스플레이 공정 품질 보고서</h1>Dam 기준 · 불량률은 라벨이 있는 학습 데이터에서 계산합니다.<p>"""
    page += datetime.now(UTC).isoformat(timespec="seconds") + "</p>"
    with psycopg.connect() as conn:
        conn.execute("set transaction isolation level repeatable read, read only")
        for name, query in PANELS.items():
            page += f"<section><h2>{name}</h2>{table(conn.execute(query))}</section>"
    path = STORE / "dashboard.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page + "</html>", encoding="utf8")
    print(path)


if __name__ == "__main__":
    main()
