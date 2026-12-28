# LG Aimers 5기 · Qwen 제조 공정 품질 분석

> 검사 100건 이상인 Dam 설비 중 불량률이 가장 높은 설비는 어디인가요? 그 설비에서 정상과 불량의 측정값은 얼마나 다른가요?

자동차 디스플레이 공정 기록을 검증해 PostgreSQL에 적재하고, 같은 데이터 버전으로 품질을 분석하고 CatBoost를 평가합니다. **Qwen은 질문을 해석하고, PostgreSQL은 수치를 계산합니다.** 화면에서 분석 조건, 표본 수, 실행 SQL과 문서 출처를 함께 확인할 수 있습니다.

[에이전트 실행](docs/agent.md) · [데이터 적재와 복구](docs/operations.md) · [컬럼 사전](docs/column_dictionary.csv) · [모델링](docs/modeling.md) · [통합 테스트](https://github.com/aosdbfc/LG_aimers_5th/actions/workflows/quality-agent.yml)

## 개인 PC에서 시작하기 · CPU + Ollama

Windows에서 Docker Desktop을 실행하고 원본 `train.csv`를 `data/`에 넣은 뒤 저장소 루트의 PowerShell에서 실행합니다. Ollama와 Qwen3 1.7B는 컨테이너에 설치됩니다. NVIDIA GPU는 필요하지 않습니다.

```powershell
.\Start-CPU.ps1
.\Start-CPU.ps1 -Action Check
```

[분석 화면](http://127.0.0.1:8081) · [Windows 실행과 합격 기준](docs/cpu.md) · [테스트 기록](https://github.com/aosdbfc/LG_aimers_5th/actions/workflows/cpu-smoke.yml)

## 질문별 분석 방식

| 질문 예시 | 결과 |
| --- | --- |
| Dam Stage1 토출량은 어떤 값인가요? | 문서 검색과 인용 위치 |
| 검사 100건 이상인 Dam 설비의 불량률 상위 5개는? | 설비별 검사 건수, 불량 건수, 불량률 |
| 불량률이 가장 높은 Dam 설비에서 정상과 불량의 측정값 차이는? | 측정 항목별 유효 표본 수, 두 평균과 표준화한 차이 |
| Fill1에서 결측률이 높은 열은? | 누락 건수와 전체 행 수를 합산한 결측률 |
| 수기 데이터는 라인별로 몇 퍼센트 연결됐나요? | 결합 건수와 비율. 수기 결합을 실행한 경우에만 제공 |

설비·라인·사양은 **Dam 기준**입니다. 네 공정의 측정값은 비교할 수 있지만 집단 간 차이만으로 불량의 원인을 확정하지 않습니다.

```mermaid
flowchart TD
    A[FastAPI · 한국어 질문] --> B[BM25 · 문서와 컬럼 검색]
    B --> C[Qwen · vLLM 분석 계획]
    C --> D[문서 설명과 인용 검증]
    C --> E[허용된 조건을 SQL로 변환]
    C --> F[지원 범위 안내]
    E --> G[PostgreSQL · 공개 학습 버전]
    G --> H[결과 검증과 집계표]
```

[LangGraph 실행 흐름](quality_agent/graph.py) · [Text-to-SQL](quality_agent/queries.py) · [RAG 검색](quality_agent/retrieval.py) · [GPU 구성](compose.agent.yaml)

## 시작하기

1. **문서 검색**은 원본 데이터와 GPU 없이 실행됩니다. Python 3.11 별도 가상환경에서 아래 명령을 실행하고 [로컬 화면](http://localhost:8081)의 **문서 검색만**을 누릅니다.
2. **품질 분석**은 위 CPU 실행 방법을 따르거나 아래 배치 적재를 마친 뒤 [Qwen 실행 가이드](docs/agent.md)에 따라 전용 조회 계정과 GPU 서버를 연결합니다.
3. **모델 재평가**는 기존 노트북이나 아래 평가 명령을 사용합니다. 에이전트가 없어도 실행할 수 있습니다.

```bash
python -m pip install -r quality_agent/requirements.txt
python -m uvicorn quality_agent.api:app --host 127.0.0.1 --port 8081
```

## 데이터 파이프라인

대회 CSV를 원본 행 순서로 나눈 배치입니다. 이 순서를 실제 생산 시각으로 해석하지 않습니다. [원본 입력 명세](data/README.md)와 [공정 해설](docs/domain.md)을 참고하세요.

```mermaid
flowchart TD
    A[원본 CSV] --> B[파일 해시와 스키마 검사]
    B --> C[공정 데이터 Parquet]
    B --> D[오류 행 번호와 사유]
    C --> E[PostgreSQL 공정별 적재]
    F[선택 입력 · 수기 측정] --> G[판단 시점 기준 결합]
    G --> E
    E --> H[dbt 검증과 버전 전환]
    H --> I[품질 마트와 HTML 보고서]
    H --> J[승인된 학습 스냅샷]
    J --> K[CatBoost 평가]
```

| 공정 | 입력 변수 | 확인하는 항목 |
| --- | ---: | --- |
| Dam | 217 | 토출량, 라인, 설비, 작업지시 |
| Fill1 | 97 | 구간별 수지 토출 시간 |
| Fill2 | 127 | 경화 공정의 이동 좌표 |
| AutoClave | 22 | 단계별 압력, 온도 |
| **합계** | **463** | ID와 정답 제외 |

[컬럼 사전](docs/column_dictionary.csv)의 측정값 132개와 범주형 22개를 모델 입력 후보로 둡니다. 판정값과 추적용 키는 분리하고, 실제 변수 선택과 수치 변환은 기존 모델이 각 학습 fold에서 수행합니다.

### 배치 적재와 테스트

**원본 없이 테스트**하려면 에이전트와 분리한 Python 3.11 가상환경에서 아래 명령을 실행합니다. 테스트용 작은 입력은 임시 폴더에만 생성합니다.

```bash
python -m pip install -r pipeline/requirements.txt pytest
python -m pytest -q tests
```

**대회 데이터가 있다면** `data/train.csv`를 준비합니다. PostgreSQL 없이도 로컬에서 스키마, 중복, 결측, 레이블과 Parquet 변환 결과를 확인할 수 있습니다.

```bash
python -m pipeline prepare --size 2000
```

**전체 파이프라인**은 Docker Compose로 실행합니다. `.env.example`을 `.env`로 복사하고 두 비밀번호를 변경한 뒤 실행하세요. 원본과 실행 결과는 Git에서 제외됩니다.

```bash
docker compose up -d postgres minio
docker compose build pipeline
docker compose run --rm pipeline python -m pipeline run
docker compose run --rm pipeline python -m pipeline.dashboard
```

생성된 **`runs/warehouse/dashboard.html`** 을 열면 라인·설비별 불량률, 컬럼별 결측률 변화, 수기 연결 상태 및 최근 실행 내역을 볼 수 있습니다. 수기 결합, 테스트 세트 적재, Airflow, Metabase, PySpark는 [운영 가이드](docs/operations.md)에서 선택해 실행합니다.

## 어떤 데이터를 공개할 것인가

| 상황 | 처리 |
| --- | --- |
| 같은 파일을 다시 실행 | 파일 내용과 설정으로 버전을 식별하고 완료된 DB 배치를 건너뜁니다. |
| 서로 다른 배치에 같은 ID가 등장 | 해당 ID를 가진 행을 모두 격리하고 새 버전 공개를 차단합니다. |
| 학습 파일에 제품 ID가 없음 | 버전과 원본 행 번호로 추적합니다. 수기 결합에는 별도 제품 매핑이 필요합니다. |
| 측정값이 0이거나 수치 변환에 실패 | 원문을 보존하고 결측, 0, 변환 실패를 구분해 집계합니다. |
| 수기 측정이 판단 뒤에 입력됨 | 해당 기록을 제외하고 당시 사용 가능했던 관측만 연결합니다. |
| 적재 도중 실패 | 완료된 배치는 유지합니다. 최종 검증이 끝날 때까지 기존 공개 버전을 유지합니다. |

## 분석과 모델링

[공정별 적재](pipeline/load.py) · [테이블 정의](pipeline/schema.sql) · [dbt 모델](warehouse/models) · [Airflow DAG](dags/manufacturing.py) · [회귀 테스트](tests/test_factory.py)

| 노트북 | 용도 |
| --- | --- |
| [00 · 수기 시점 정합](notebooks/00_manual_alignment.ipynb) | 15·30·60·120분 조건별 결합률과 미결합 사유 |
| [01 · 공정 EDA](notebooks/01_eda.ipynb) | 작업군별 불량률과 동일 사양 내 계측값 차이 |
| [02 · CatBoost 기준선](notebooks/02_baseline.ipynb) | 작업지시 분할과 개발 구간 OOF 임계값 선택 |
| [03 · 불균형 실험](notebooks/03_imbalance.ipynb) | 클래스 가중치와 과표집·부표집 비교 |

공개된 학습 버전으로 기준선을 다시 평가하려면 `docker compose run --rm pipeline python -m pipeline evaluate`를 실행합니다. 평가 지표는 AbNormal을 양성으로 둔 F1, 정밀도, 재현율, AP, 미탐과 오탐입니다. 원본을 사용한 성능과 처리 시간은 실행 결과에서 확인합니다.
