import os

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from quality_agent import api
from quality_agent.graph import Explanation, ask, build_graph, completion
from quality_agent.queries import Plan, compile_query, execute
from quality_agent.retrieval import catalog, search


def plan(task, **opts):
    return Plan(
        **(
            {
                "task": task,
                "group": "equipment",
                "stage": "Dam",
                "member": "",
                "minimum": 1,
                "limit": 5,
                "order": "highest",
            }
            | opts
        )
    )


@pytest.mark.parametrize(
    "question,expected",
    [
        ("Dam Stage1 토출량", "Dispense Volume(Stage1) Collect Result_Dam"),
        ("수기 결합 기준", "공통 제품 키"),
        ("AutoClave 압력", "Pressure Collect Result_AutoClave"),
        ("Fill2 경화 종료 X", "CURE END POSITION X Collect Result_Fill2"),
    ],
)
def test_search(question, expected):
    assert len(catalog()) == 465
    assert any(expected in d["text"] for d in search(question))


def test_plan_contract():
    with pytest.raises(ValidationError):
        plan("defect", sql="select 1")
    with pytest.raises(ValidationError):
        plan("compare", limit=21)
    with pytest.raises(ValueError):
        compile_query(plan("defect", stage="Fill1"))
    member = "line 'A'"
    stmt, params = compile_query(plan("defect", member=member))
    assert member not in stmt and params["member"] == member
    _, params = compile_query(plan("compare", stage="all"))
    assert len(params["fields"]) == 132


def test_rag():
    def llm(system, data, schema):
        if schema is Plan:
            return plan("docs")
        assert "압력" in data["documents"][0]["text"]
        return Explanation(answer="압력 기록입니다.", citations=[1])

    out = ask(build_graph(llm, lambda _: pytest.fail()), "AutoClave 압력")
    assert out["citations"] == [1] and out["result"] is None
    bad = build_graph(
        lambda a, b, c: (
            plan("docs") if c is Plan else Explanation(answer="x", citations=[100])
        )
    )
    with pytest.raises(ValueError, match="citation"):
        ask(bad, "AutoClave 압력")


def test_chat_contract(monkeypatch):
    def post(url, json, headers, timeout):
        assert url.endswith("/v1/chat/completions")
        assert (
            json["response_format"]["json_schema"]["schema"]["additionalProperties"]
            is False
        )
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": plan("unsupported").model_dump_json()},
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx, "post", post)
    assert completion("test", {}, Plan).task == "unsupported"


def test_api(monkeypatch):
    result = {
        "rows": [
            {
                "version": "v1",
                "group_id": "D1",
                "inspected": 100,
                "defects": 7,
                "defect_pct": 7,
            }
        ],
        "sql": "select",
        "params": {},
    }
    monkeypatch.setattr(
        api, "graph", build_graph(lambda *_: plan("defect"), lambda p: result)
    )
    client = TestClient(api.app)
    assert client.get("/").status_code == 200
    assert client.post("/ask", json={"question": " "}).status_code == 422
    assert client.post("/search", json={"question": "수기"}).json()
    body = client.post("/ask", json={"question": "Dam 설비별 불량률"}).json()
    assert "7%" in body["answer"] and body["result"]["rows"][0]["version"] == "v1"


def test_mixed_versions():
    g = build_graph(
        lambda *_: plan("defect"),
        lambda p: {"rows": [{"version": "a"}, {"version": "b"}]},
    )
    with pytest.raises(ValueError, match="Unexpected"):
        ask(g, "불량률")


@pytest.mark.skipif(
    os.getenv("AGENT_TEST_DB") != "1", reason="requires warehouse CI fixture"
)
def test_warehouse():
    import psycopg

    with psycopg.connect(
        host=os.environ["AGENT_PGHOST"],
        dbname=os.environ["AGENT_DB"],
        user="quality_reader",
        port=int(os.environ.get("AGENT_PGPORT", "5432")),
        password=os.environ["AGENT_DB_PASSWORD"],
    ) as db:
        assert db.execute("show transaction_read_only").fetchone() == ("on",)
        assert not db.execute(
            "select has_schema_privilege('factory','usage')"
        ).fetchone()[0]
    row = execute(plan("defect"))["rows"][0]
    assert row["inspected"] == 4 and row["defect_pct"] == 50
    assert not execute(plan("defect", minimum=5))["rows"]
    assert execute(plan("missing"))["rows"][0]["missing_pct"] == 0
    assert execute(plan("manual"))["rows"] == []
    assert execute(plan("compare"))["rows"][0]["field"] is None
