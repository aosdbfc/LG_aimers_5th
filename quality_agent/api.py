from pathlib import Path

import httpx
import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from quality_agent.graph import ask, build_graph
from quality_agent.retrieval import search

app = FastAPI(title="LG Aimers · 공정 품질 분석")
graph = build_graph()


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=500)


@app.get("/")
def home():
    return FileResponse(Path(__file__).with_name("index.html"))


@app.post("/search")
def lookup(req: Question):
    return search(req.question)


@app.post("/ask")
def analyze(req: Question):
    try:
        return ask(graph, req.question)
    except httpx.HTTPError:
        raise HTTPException(503, "Qwen 서버의 상태와 모델 이름을 확인하세요.") from None
    except (psycopg.Error, KeyError):
        raise HTTPException(
            503, "분석 DB, 조회 계정과 공개 버전 또는 모델 응답을 확인하세요."
        ) from None
    except (ValueError, TypeError, IndexError):
        raise HTTPException(
            422,
            "분석 조건이나 인용 근거를 검증하지 못했습니다. 공정과 집계 기준을 구체적으로 지정하세요.",
        ) from None
