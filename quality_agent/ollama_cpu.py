"""Local Ollama chat API. Keep model traffic off environment HTTP proxies."""

import json
import os

import httpx

DEFAULT_MODEL = "qwen3:1.7b"


def url():
    return os.getenv("QWEN_BASE_URL", "http://127.0.0.1:11434").rstrip("/")


def model():
    return os.getenv("QWEN_MODEL", DEFAULT_MODEL)


def generate(system, data, schema):
    contract = schema.model_json_schema()
    if schema.__name__ == "Plan":
        system += """
예시: 검사 건수 50건 이상인 Dam 사양별 불량률 상위 2개 → {"task":"defect","group":"model","stage":"Dam","minimum":50,"limit":2,"member":"","order":"highest"}
검사 건수 조건은 minimum, 순위 개수는 limit이다. 라인별은 line, 사양별은 model, 설비별은 equipment다. 질문의 명시적 ID가 없으면 member는 반드시 빈 문자열이다.
수기 시각의 의미, 결합 규칙 등 문서 설명은 docs다. 실제 수기 결합률 집계만 manual이다."""
    payload = {
        "model": model(),
        "stream": False,
        "think": False,
        "format": contract,
        "keep_alive": "15m",
        "options": {
            "temperature": 0,
            "seed": 110,
            "num_ctx": 8192,
            "num_predict": 768,
            "num_gpu": 0,
        },
        "messages": [
            {
                "role": "system",
                "content": system
                + "\nJSON Schema: "
                + json.dumps(contract, ensure_ascii=False),
            },
            {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
        ],
    }
    response = httpx.post(
        url() + "/api/chat", json=payload, timeout=300, trust_env=False
    )
    response.raise_for_status()
    body = response.json()
    if not body.get("done") or body.get("done_reason") != "stop":
        raise ValueError("Incomplete Ollama response")
    return schema.model_validate_json(body["message"]["content"])


def verify_cpu():
    response = httpx.get(url() + "/api/ps", timeout=15, trust_env=False)
    response.raise_for_status()
    info = next((m for m in response.json()["models"] if m["name"] == model()), None)
    if not info or info.get("size_vram") != 0:
        raise RuntimeError("Expected a loaded CPU-only model. Check ollama ps.")
    return {
        key: info.get(key) for key in ("name", "digest", "size", "size_vram", "details")
    }
