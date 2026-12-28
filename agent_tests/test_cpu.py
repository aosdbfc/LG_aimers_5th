import json

import httpx
import pytest

from quality_agent import ollama_cpu
from quality_agent.cpu_check import bench, expected, reference
from quality_agent.graph import completion
from quality_agent.queries import Plan


def test_native(monkeypatch):
    monkeypatch.setenv("QWEN_BACKEND", "ollama")
    monkeypatch.setenv("QWEN_MODEL", "qwen3:1.7b")

    def post(url, json, **kwargs):
        assert url.endswith("/api/chat")
        assert json["format"] == Plan.model_json_schema()
        assert json["options"]["num_gpu"] == 0 and not json["think"]
        assert kwargs["trust_env"] is False
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "done": True,
                "done_reason": "stop",
                "message": {
                    "content": Plan(
                        task="docs",
                        group="line",
                        stage="all",
                        member="",
                        order="highest",
                        limit=3,
                        minimum=1,
                    ).model_dump_json()
                },
            },
        )

    monkeypatch.setattr(httpx, "post", post)
    assert completion("test", {}, Plan).task == "docs"


@pytest.mark.parametrize("vram", [0, 16, None])
def test_cpu_guard(monkeypatch, vram):
    monkeypatch.setattr(
        httpx,
        "get",
        lambda url, **kw: httpx.Response(
            200,
            request=httpx.Request("GET", url),
            json={"models": [{"name": ollama_cpu.model(), "size_vram": vram}]},
        ),
    )
    if vram == 0:
        assert ollama_cpu.verify_cpu()["size_vram"] == 0
    else:
        with pytest.raises(RuntimeError):
            ollama_cpu.verify_cpu()


def test_reference(tmp_path):
    f = tmp_path / "train.csv"
    f.write_text(
        "Equipment_Dam,Wip Line_Dam,Model.Suffix_Dam,target\nA,L,X,Normal\nA,L,X,AbNormal\nB,L,Y,AbNormal\n"
    )
    tables = reference(f)
    assert expected(tables["equipment"], 1) == [("B", 1, 1, 100), ("A", 2, 1, 50)]

    def reply(request):
        q = json.loads(request.content)["question"]
        minimum = 100 if "100건" in q else 1
        group = "equipment" if "설비" in q else "model" if "사양" in q else "line"
        plan = {
            "task": "defect",
            "minimum": minimum,
            "limit": 3,
            "order": "highest",
            "group": group,
            "member": "",
        }
        rows = [
            {
                "group_id": k,
                "inspected": n,
                "defects": d,
                "defect_pct": str(p),
                "version": "v",
            }
            for k, n, d, p in expected(tables[group], minimum)
        ]
        if group == "line" and rows:
            rows[0]["defects"] = 42
        return httpx.Response(200, json={"plan": plan, "result": {"rows": rows}})

    with httpx.Client(
        transport=httpx.MockTransport(reply), base_url="http://agent"
    ) as client:
        results = bench(client, tables, 1)
    assert len(results) == 6 and sum(r["correct"] for r in results) == 5
