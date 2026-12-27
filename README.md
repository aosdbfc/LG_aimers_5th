# LG Aimers 5기 · 자동차 디스플레이 제조 데이터 파이프라인

Dam, Fill1, Fill2, AutoClave의 공정 기록을 제품 행 단위로 연결하고 **검증을 통과한 동일 버전**으로 불량률을 집계하고 CatBoost를 평가합니다. 대회 CSV를 배치로 나누어 처리합니다. 배치 순서는 파일의 행 순서이며 실제 생산 시각과는 구분합니다.

[실행 및 장애 복구](docs/operations.md) · [입력 명세](data/README.md) · [컬럼 사전](docs/column_dictionary.csv) · [공정 해설](docs/domain.md) · [기존 모델링 가이드](docs/modeling.md)

## 데이터 흐름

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

## 빠른 실행

**원본 없이 테스트**하려면 Python 3.11 가상환경에서 아래 명령을 실행합니다. 테스트용 작은 입력은 임시 폴더에만 생성합니다.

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
