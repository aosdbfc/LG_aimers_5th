"""Live model and PostgreSQL smoke checks. Never substitute a mock."""

import os

from quality_agent.graph import ask, build_graph


def main():
    graph = build_graph()
    for question, task in [
        ("수기 측정 시각과 입력 시각의 차이를 공정 문서로 설명해 줘.", "docs"),
        ("Dam 설비별 불량률 상위 3개를 조회해 줘.", "defect"),
    ]:
        response = ask(graph, question)
        if response["plan"]["task"] != task:
            raise RuntimeError(f"Wrong route for {question}")
        if task == "docs" and not response["citations"]:
            raise RuntimeError("No cited evidence")
        if task == "defect" and (
            response["plan"]["group"] != "equipment" or not response["result"]["rows"]
        ):
            raise RuntimeError("No equipment data")
        print(task, response["elapsed_ms"], "ms", response["answer"])

    if os.getenv("QWEN_BACKEND") == "ollama":
        from quality_agent.ollama_cpu import verify_cpu

        print("CPU:", verify_cpu())


if __name__ == "__main__":
    main()
