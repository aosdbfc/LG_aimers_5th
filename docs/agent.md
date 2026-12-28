# 공정 품질 분석 에이전트 실행

[홈](../README.md) · [분석 그래프](../quality_agent/graph.py) · [조회 조건과 SQL](../quality_agent/queries.py) · [테스트](../agent_tests/test_agent.py)

## 1. 실행 환경 선택

| 환경 | 필요한 것 | 가능한 작업 |
| --- | --- | --- |
| 문서 검색 | 에이전트 Python 패키지 | Qwen 없이 검색 결과와 출처 확인 |
| 로컬 GPU | Docker Compose 2.30 이상, NVIDIA 드라이버와 Container Toolkit | vLLM에서 Qwen 실행, 문서 질의와 DB 분석 |
| 기존 GPU 서버 | 컨테이너에서 연결 가능한 OpenAI 호환 vLLM 주소 | GPU 서버를 직접 띄우지 않고 같은 API 사용 |

분석용 DB는 [기존 파이프라인](operations.md)이 만든 공개 학습 버전을 사용합니다. 에이전트 이미지는 공정 문서, 컬럼 사전과 코드만 복사합니다. 대회 원본과 실행 폴더는 마운트하지 않습니다.

### 문서 검색만 실행

[홈](../README.md)의 Uvicorn 명령을 실행한 뒤 [화면](http://localhost:8081)에서 **문서 검색만**을 누릅니다. 검색은 로컬에서 수행합니다. 아래 Compose 방식으로 전환하려면 먼저 Uvicorn을 종료해 8081 포트를 비웁니다.

### 전체 실행 준비

1. 저장소 루트에서 기존 `.env`를 유지합니다. 처음 실행하는 경우에만 `.env.example`을 복사하고 기본 암호를 바꿉니다. [배치 적재](../README.md)로 `train` 버전을 먼저 공개합니다.
2. `.env`에 `AGENT_DB_PASSWORD`를 별도의 긴 임의 값으로 추가합니다. `.env`는 커밋하지 않습니다. 서버용 키가 필요한 경우 프로세스 환경 변수로 주입합니다.
3. 아래 명령으로 조회 전용 계정을 생성하고 API 이미지를 빌드합니다. 계정 초기화 명령을 다시 실행하면 해당 전용 계정의 암호를 갱신합니다.

```bash
docker compose -f compose.yaml -f compose.agent.yaml run --rm reader-init
docker compose -f compose.yaml -f compose.agent.yaml build agent
```

### A. 이 컴퓨터의 GPU에서 Qwen 실행

```bash
docker compose -f compose.yaml -f compose.agent.yaml --profile gpu up -d qwen agent
docker compose -f compose.yaml -f compose.agent.yaml logs -f qwen
```

첫 실행은 [Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) 가중치를 다운로드합니다. 모델 캐시는 별도 볼륨에 남습니다. 서버가 준비되면 Ctrl+C로 로그 확인을 끝냅니다. vLLM의 8000 포트는 Compose 내부에서만 접근합니다. [GPU 설정](../compose.agent.yaml)에서 최대 컨텍스트 8192와 GPU 메모리 사용 비율 0.85를 조정할 수 있습니다. 메모리가 부족하면 컨텍스트를 줄이거나 지원되는 더 작은 모델로 교체합니다.

### B. 기존 vLLM 서버 사용

`.env`에 `QWEN_BASE_URL`을 실제 서버의 `/v1` 주소로, `QWEN_MODEL`을 서버에 등록된 정확한 모델명으로 설정합니다. 인증이 필요하면 `QWEN_API_KEY`를 설정합니다. 컨테이너 안에서 localhost는 컨테이너 자체입니다. 신뢰하는 서버에만 연결하세요. 서버로 질문과 검색 문서가 전송됩니다. DB 조회 결과는 로컬에서 처리합니다.

```bash
docker compose -f compose.yaml -f compose.agent.yaml up -d agent
```

### 실제 연결 확인

```bash
docker compose -f compose.yaml -f compose.agent.yaml exec agent python -m quality_agent.smoke
```

이 명령은 실제 모델을 호출해 문서 인용과 설비별 불량률 조회를 확인하고 각각의 전체 응답 시간을 출력합니다. 두 요청이 성공하면 [분석 화면](http://localhost:8081)과 [API 명세](http://localhost:8081/docs)를 엽니다. 별도 로그인 기능이 없는 로컬 시연용 서비스입니다.

```bash
curl -X POST http://localhost:8081/ask -H "Content-Type: application/json" \
  -d '{"question":"검사 100건 이상인 Dam 설비의 불량률 상위 5개를 보여줘."}'
```

응답에는 `plan`의 분석 조건, `result.sql`과 바인딩 값, `result.rows`의 집계 결과와 버전, `sources`의 문서 경로 및 줄 번호가 담깁니다. `POST /search`는 같은 입력으로 검색만 수행합니다.

## 2. 답변 검증 기준

- **RAG**는 465개 사전 항목과 공정·입력·모델링 문서의 행을 색인합니다. 한글 2글자 조각과 영문 토큰에 BM25를 적용합니다. Qwen은 상위 5개 검색 결과로 답하며 인용 번호가 범위를 벗어나면 답변을 반환하지 않습니다. 이 검사는 인용 문장과 답변의 의미가 일치한다는 보장은 하지 않습니다.
- **Text-to-SQL**은 Qwen의 구조화된 계획을 검증한 후 SQL을 조립합니다. 집계 기준과 정렬은 열거형, 필터는 바인딩 값입니다. 사용자나 모델이 작성한 SQL 문자열을 직접 실행하지 않습니다. [조회 계정](../quality_agent/reader.sql)은 분석 스키마를 읽으며 읽기 전용 트랜잭션, 30초 제한과 최대 20개 결과를 적용합니다.
- **측정값 비교**는 검사 건수 조건을 충족하는 그룹 하나를 불량률 순으로 정한 뒤, 선택한 공정의 계측 열을 비교합니다. 각 집단에 유효한 수치가 2건 이상이고 전체 표본 표준편차가 양수인 열만 사용합니다. 점수는 (불량 평균 − 정상 평균) / 전체 표본 표준편차입니다. 절댓값이 큰 순으로 표시합니다. 제품 사양·레시피를 통제하지 않은 탐색 통계입니다.
- **해석 범위**는 공개 학습 데이터입니다. 날짜별 추세, 임의 SQL, 원본 제품 조회, 설비 제어는 지원하지 않습니다. 수기 결합이 꺼진 버전의 결합률은 0%로 표시하지 않습니다. 적은 표본에서 우연히 높은 불량률이 나올 수 있으므로 최소 검사 건수를 질문에 명시하세요.

## 3. 테스트와 문제 해결

```bash
python -m pip install -r quality_agent/requirements.txt pytest
python -m pytest -q agent_tests
```

[GitHub Actions](../.github/workflows/quality-agent.yml)는 기존 파이프라인의 임시 데이터로 PostgreSQL 16에서 조회 권한과 집계 결과를 검사하고 CPU용 API 이미지를 빌드합니다. 일반 테스트의 Qwen 응답은 모의 입력입니다. 실제 추론은 위 smoke 명령으로 따로 검증합니다.

| 증상 | 확인할 항목 |
| --- | --- |
| 문서 검색만 되고 분석 요청은 503 | GPU 서버 준비 상태, 모델명, 인증과 주소, DB 연결 및 공개 버전 |
| 422 또는 다른 분석 조건이 선택됨 | 질문에 공정과 집계 단위를 명시하고 서버의 JSON Schema 응답 지원 여부 확인 |
| SQL 시간 초과 | 조회할 설비 및 공정 범위를 좁히고 실행계획 확인 |
| 수기 결합률 결과가 없음 | 수기 파일, 제품 매핑 및 `--manual` 공개 여부 확인 |

[vLLM Docker 실행](https://docs.vllm.ai/en/stable/deployment/docker/) · [구조화 출력](https://docs.vllm.ai/en/stable/features/structured_outputs/)
