# 실행과 복구

[프로젝트 홈](../README.md) · [입력 파일](../data/README.md) · [테이블 정의](../pipeline/schema.sql)

## 1. 입력과 버전

저장소 루트에서 실행합니다. 학습에는 공정 463열과 `target`이 필요합니다. 추론에는 공정 463열과 `Set ID`가 필요하며 정답 열이 있더라도 제외합니다. CSV는 UTF-8 또는 UTF-8 BOM을 사용합니다. 미등록 열이나 누락된 공정 열이 있으면 [사전](column_dictionary.csv)과 실제 헤더부터 대조합니다.

각 입력은 전체 스냅샷입니다. 새 파일로 바꾸면 새 버전 전체를 적재합니다. 동일 버전에서 이미 커밋된 배치만 건너뛰며 변경 행 단위 CDC는 지원하지 않습니다. 실행 중인 파일을 덮어쓰지 말고 완성된 파일을 한 번에 교체하세요.

- SHA-256 입력 해시, 공정 사전, 관련 코드, 배치 크기, 수기 항목으로 버전을 생성합니다.
- `runs/warehouse/<train 또는 test>/<버전>/`에 원본, Parquet, 검증 통계가 담긴 `manifest.json`, 격리 목록 `quarantine.json`을 둡니다.
- Compose 실행 시 MinIO의 `manufacturing` 버킷에 원본 **bronze**, 변환 결과 **silver**, 오류 목록 **quarantine**을 보관합니다. 콘솔은 [localhost:9001](http://localhost:9001)입니다.
- `factory.product`의 기본키는 버전과 1부터 시작하는 데이터 행 번호입니다. 공정별 테이블은 동일 키에 라인, 설비, 모델과 원래 컬럼명을 보존한 JSONB를 저장합니다. `Workorder_Dam`은 분할과 조회에 사용합니다.

## 2. 실행 명령

[빠른 실행](../README.md)에서 이미지를 만든 뒤 필요한 작업을 선택합니다. 코드를 변경한 경우 이미지를 다시 빌드합니다.

```bash
docker compose run --rm pipeline python -m pipeline run --split test
docker compose run --rm pipeline python -m pipeline run --manual
docker compose run --rm pipeline python -m pipeline evaluate
docker compose run --rm pipeline python -m pipeline.dashboard
```

수기 결합은 `auto_events.csv`와 `manual_measurements.csv`가 모두 있고 실제 제품 ID가 연결될 때만 사용합니다. `.env`의 `MANUAL_COLUMNS`에는 판단 전에 관측 가능한 측정값 이름을 쉼표로 구분해 지정합니다. 비우면 결합 상태와 경과 시간만 사용합니다. 같은 제품·라인에서 측정 ≤ 입력 ≤ 판단이고 측정 후 60분 이내인 기록을 선택합니다. `windows.json`은 자동 이벤트 전체를, 품질 마트는 현재 제품 행만 집계합니다. 늦게 들어온 수기 파일은 전체 버전을 다시 계산합니다.

`evaluate`는 공개된 학습 버전의 로컬 파일 무결성을 확인하고 기존 `train_table`, `make_plan`, `compare`, `predict_catboost`를 호출합니다. 데이터 버전, 코드 해시, 분할 방식과 평가 결과는 `evaluation-*.json`에 남습니다. `GIT_SHA`는 빌드한 커밋으로 설정할 수 있습니다. 각 fold에서 두 클래스가 확보되지 않으면 평가를 중단합니다.

## 3. 자동화와 조회

```bash
docker compose --profile schedule up -d --build airflow
docker compose --profile bi up -d metabase
docker compose exec postgres psql -U postgres -d manufacturing
```

[Airflow](http://localhost:8080)는 로컬 standalone 구성이며 최초 admin 암호는 컨테이너의 `/opt/state/standalone_admin_password.txt`에서 확인합니다. DAG를 활성화하면 `factory_train`이 하루 한 번 현재 파일을 읽습니다. 수기 결합을 계속 유지하려면 `.env`의 `TRAIN_FLAGS=--manual`을 설정하고 서비스를 다시 생성합니다. 기본 실행은 자동 공정 전용 버전을 공개합니다. `factory_test`, `factory_manual`, `factory_evaluation`은 수동 실행합니다. 재시도는 2분 간격 2회입니다. DAG 하나는 하나의 CLI 작업으로 실행하며 세부 배치 진행 상태는 DB에서 확인합니다.

[Metabase](http://localhost:3000)는 선택 사항입니다. 초기 계정 설정 후 호스트 `postgres`, 포트 `5432`, DB `manufacturing`으로 연결합니다. 아래 명령은 로컬 psql에서 한 번 실행합니다. 조회용 계정을 만들고 공개 분석 뷰만 읽도록 설정합니다.

```sql
create role bi_reader login;
\password bi_reader
grant usage on schema analytics to bi_reader;
grant select on all tables in schema analytics to bi_reader;
alter default privileges in schema analytics grant select on tables to bi_reader;
```

| 뷰 또는 테이블 | 행 기준 |
| --- | --- |
| `analytics.fact_production` | 공개 버전의 제품 행 |
| `analytics.mart_line_quality`, `mart_equipment_quality`, `mart_model_quality` | Dam 라인·설비·사양별 학습 데이터 검사 건수와 불량률 |
| `analytics.mart_data_quality` | 배치별 컬럼 결측률과 직전 배치 대비 변화 |
| `analytics.mart_manual_coverage` | 라인별 수기 결합 상태와 비율 |
| `analytics.mart_ml_features` | 공정 후보 154개와 선택적인 수기 입력. 작업지시와 식별 키는 별도 필드 |
| `factory.pipeline_run`, `factory.ingest_batch` | 실행 시각과 성공 여부, 버전별 배치 건수 |

## 4. 재실행과 복구

```sql
select run_id, split, status, error, started_at, finished_at
from factory.pipeline_run order by run_id desc limit 10;

select version, sum(input_rows) as source_rows, sum(accepted) as accepted_rows
from factory.ingest_batch group by version;

select version, reason, count(*) from factory.quarantine group by version, reason;
select * from factory.published;
```

- **파일 오류**가 있으면 원본 버전의 행 번호와 오류 사유를 확인하고 입력 파일을 수정해 다시 실행합니다. 헤더 검증 실패는 적재 전에 발생하므로 로컬 `schema_error.json`을 확인합니다.
- **DB 또는 MinIO 장애**가 나면 서비스를 복구한 뒤 같은 명령으로 실행합니다. DB 자문 잠금으로 적재를 직렬화하고, 공정별 COPY와 배치 기록을 한 트랜잭션에 묶습니다. 프로세스가 강제 종료되면 이전 실행이 running으로 남을 수 있습니다.
- **검증 실패** 시에는 기존 공개 포인터를 유지합니다. dbt로 후보 버전의 행 수와 라벨을 검사하고, 공개 포인터 변경과 실제 피처 뷰 검사를 한 트랜잭션에서 수행합니다. dbt 뷰 정의 변경 자체는 별도 작업입니다.
- **이전 데이터 재처리**는 보관한 원본을 입력 폴더로 복원하고 같은 설정으로 재실행합니다. `docker compose down`은 볼륨을 보존합니다.

## 5. 검증 및 성능 비교

```bash
python -m pipeline.bench runs/warehouse/train/<version>
python -m pipeline.bench runs/warehouse/train/<version> --spark
docker compose exec -T postgres psql -U postgres -d manufacturing < warehouse/benchmark.sql
```

위 경로의 `<version>`을 실제 폴더명으로 바꿉니다. 마지막 명령은 Bash 기준입니다. Spark 실험에는 로컬 Java 17과 `pip install pyspark==3.5.5`가 추가로 필요합니다. Python 명령은 저장 바이트와 작업지시별 집계 시간을 기록하고 결과가 같을 때만 `benchmark.json`을 생성합니다. Spark 세션 시작 시간은 제외합니다. SQL은 순차 스캔을 강제한 경우와 기본 플래너의 실행계획을 비교합니다. 동일한 환경에서 여러 번 실행해 캐시 영향을 확인하세요.

GitHub Actions는 별도 PostgreSQL 16에서 같은 버전을 두 번 적재한 뒤 잘못된 버전이 기존 집계를 바꾸지 않는지 검사합니다. 로컬 통합 테스트는 비어 있는 일회용 DB에만 연결하고 `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD`, `PGDATABASE`, `TEST_DB=1`을 설정한 뒤 `python -m pytest -q tests`를 실행합니다.
