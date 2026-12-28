# Windows 개인 PC · CPU + Ollama

기본 모델은 [qwen3:1.7b](https://ollama.com/library/qwen3:1.7b)입니다. [기존 GPU 구성](agent.md)은 그대로 사용할 수 있습니다. CPU 서비스는 별도 Compose 프로젝트 `lg5cpu`에서 실행합니다. CPU 모드는 MinIO를 시작하지 않고 원본 스냅샷과 Parquet를 로컬 runs 폴더에 보관합니다. 두 구성을 동시에 실행하면 8081 포트가 충돌할 수 있습니다.

## 1. 처음 실행

Git과 Docker Desktop(Linux 컨테이너, Compose 2.30 이상)을 준비합니다. PC에 Python 또는 Ollama를 별도로 설치할 필요가 없습니다. 컨테이너 이미지와 모델을 처음 받을 때는 인터넷 연결이 필요합니다.

```powershell
git clone https://github.com/aosdbfc/LG_aimers_5th.git
Set-Location LG_aimers_5th
docker compose version
explorer.exe .\data
```

이미 저장소가 있다면 기존 작업을 보존하고 최신 main으로 업데이트합니다. 탐색기에서 대회 원본을 `data\train.csv`로 복사합니다. 압축 파일, 제출 양식, test.csv는 필수가 아닙니다.

```powershell
.\Start-CPU.ps1
```

스크립트는 없을 때만 로컬 암호를 생성합니다. 기존 `.env`가 있다면 DB와 MinIO 암호가 예시 값이 아닌지 확인하세요. 이 파일은 Git에 올리지 않습니다. 실행 순서는 PostgreSQL 준비, 기존 파이프라인 적재, 읽기 계정 설정, 모델 다운로드, API 실행, 실제 문서 질의와 SQL 확인입니다.

[분석 화면](http://127.0.0.1:8081)에서 “Dam 설비별 불량률 상위 3개를 알려줘”를 입력합니다. 첫 요청에는 모델 로딩 시간이 포함될 수 있습니다. Ollama API는 호스트에 공개하지 않으며 모델 요청은 내부 네트워크를 사용합니다. 원본 CSV 전체가 모델에 전달되지 않습니다.

## 2. 검증

```powershell
.\Start-CPU.ps1 -Action Check
.\Start-CPU.ps1 -Action Check -Repeats 5
```

| 확인 항목 | 통과 조건 |
| --- | --- |
| CPU 실행 | 모델 로딩 후 Ollama /api/ps의 size_vram이 0 |
| 연결 | 문서 질문의 인용 번호 유효, 설비 불량률 질의 결과 존재 |
| 정확도 | Dam 설비·라인·사양 각각 최소 검사 1건과 100건의 상위 3개를 원본 CSV에서 독립 집계한 결과와 비교. 6개 모두 일치 |
| 재현성 | 같은 조건으로 5회 반복하면 30개 모두 일치하고 조회 결과의 버전이 하나 |
| 시간 | 워밍업 1회 제외, 요청별 경과 시간과 P50·P95 기록. PC별로 최초 기준값을 측정한 뒤 같은 환경에서 비교 |

계획의 그룹·최소 건수·순위·필터와 실제 ID·검사 건수·불량 건수·불량률(소수점 넷째 자리)을 확인합니다. 순위 동률은 검사 건수 내림차순, ID 바이트 순으로 비교합니다. DB 정렬 규칙이 다르면 동률을 확인하세요. 결과가 없는 조건도 계획과 빈 집합이 맞아야 통과합니다. 파일을 교체하면 Start를 다시 실행하세요.

결과는 `runs/cpu/*.json`에 모델 해시, 원본 해시, 판단 조건, 성공 여부와 시간을 함께 기록합니다. 실패 요청도 분모와 시간에 포함됩니다. 6개 대표 질의는 초기 회귀 검사용입니다. 광범위한 질문 정확도, RAG 근거 충실도와 별도로 해석합니다. [CI](../.github/workflows/cpu-smoke.yml)는 공개 가능한 임시 입력만 사용합니다.

## 3. 모델 변경과 종료

```powershell
.\Start-CPU.ps1 -Model qwen3:4b
.\Start-CPU.ps1 -Action Check -Model qwen3:4b -Repeats 5
.\Start-CPU.ps1 -Action Logs
.\Start-CPU.ps1 -Action Stop
```

메모리 여유가 부족하면 두 명령에서 모델명을 `qwen3:0.6b`로 지정합니다. 설정은 temperature 0, seed 110, think false, context 8192, 출력 최대 768토큰입니다. 모델을 바꾸면 첫 실행에서 다운로드합니다. Stop은 컨테이너는 내리되 DB 및 모델 볼륨과 결과 파일은 보존합니다.

[Ollama CPU Docker](https://docs.ollama.com/docker) · [구조화 출력](https://docs.ollama.com/capabilities/structured-outputs) · [실행 모델 정보](https://docs.ollama.com/api/ps)
