# LG AIMERS 5기 | 자동차 디스플레이 불량 예측

자동차 디스플레이 생산 과정의 Dam·Fill·AutoClave 기록으로 제품의 `Normal` / `AbNormal` 여부를 분류합니다. 주평가지표는 **AbNormal을 양성으로 계산한 F1**입니다. [LG AIMERS 5기 공식 소개](https://www.lgresearch.ai/news/view?seq=488) · [공개 대회 안내](https://github.com/xooyong/LG-Aimers-5/blob/main/LG대회설명.txt)

## 분석의 출발점

| 현업 과제 | 이 저장소에서 확인하는 것 |
| --- | --- |
| 수기 기록과 자동 로그의 수집 시점 불일치 | 같은 제품·라인의 기록을 연결합니다. 측정과 입력이 모두 판단 시점 이전인 값만 사용하고, 허용 경과 시간에 따른 매칭률과 미결합 사유를 기록합니다. |
| 수기 기록의 낮은 비중 | 현업에서 제시한 수기 기록 약 10%를 원천 행 비중의 가설로 둡니다. 자동 제품 행에 연결된 수기 관측 비율과 원천 기록 비중을 각각 계산합니다. |
| 불량 라벨 희소성 | 학습 데이터에서 실제 AbNormal 비율을 확인합니다. 클래스 가중치, 과표집, 부표집과 임계값 조정이 F1·미탐·오탐에 주는 영향을 비교합니다. |

[컬럼 사전](column_dictionary.csv)에 공개 헤더의 **465개 열**(공정 변수 463개, ID, 레이블)을 공정·측정 항목·기록 역할별로 정리했습니다. [도메인 가이드](domain.md)

## 노트북

| 노트북 | 확인할 내용 | 실행 결과 |
| --- | --- | --- |
| [00. 수기 시점 정합](../notebooks/00_manual_alignment.ipynb) | 동일 제품·라인에서 입력 완료 시점과 측정 경과 시간을 확인합니다. | `alignment_summary.json`, `window_sensitivity.csv` |
| [01. 공정 EDA](../notebooks/01_eda.ipynb) | 컬럼 품질, 작업군별 불량률, 동일 모델 사양 내 계측값 차이를 점검합니다. | `column_profile.csv`, `slice_profile.csv`, `within_model_sensor_deltas.csv` |
| [02. CatBoost 기준선](../notebooks/02_baseline.ipynb) | 리샘플링 없는 모델에서 0.5 및 OOF로 정한 임계값을 비교합니다. | `validation.csv`, `holdout_slices.csv`, `submission.csv` |
| [03. 불균형 실험](../notebooks/03_imbalance.ipynb) | 기본, 클래스 가중치, Random Over/Under를 동일 홀드아웃에 적용합니다. | `validation.csv`, `holdout_slices.csv`, `submission.csv` |

각 모델링 노트북은 `Imports & Settings → Data Load → Model → Validation → Inference & Submission` 순서로 실행합니다. 반복되는 결합·전처리·평가만 Python 모듈에 둡니다.

## 비교 설계

- **동일 작업지시끼리 묶어 분할.** `Workorder_Dam`이 제공되면 개발과 홀드아웃 및 내부 fold에서 작업지시가 겹치지 않도록 나눕니다. 키가 없는 경우 행 단위 층화 분할로 기록합니다.
- **학습 구간에서만 결정.** 열 선택·수치 변환·리샘플링은 각 학습 fold에서 적용합니다. 임계값과 방법 선택은 개발 구간 OOF를 사용하고, 홀드아웃에서는 평가합니다.
- **전체와 작업군 함께 판독.** F1, 정밀도, 재현율, Average Precision, 미탐(FN)·오탐(FP)을 제공합니다. 라인·사양·설비와 수기 관측 상태별로 표본 수를 함께 기록합니다.

## 실행

1. Python 3.10 이상에서 `python -m pip install -r requirements.txt`를 실행합니다.
2. `data/train.csv`, `data/test.csv`와 제출 양식을 준비합니다. 수기 결합을 하려면 자동 이벤트와 수기 측정 파일도 준비합니다. [파일 형식](../data/README.md)
3. 필요한 노트북을 위에서부터 실행합니다. 수기 결합을 사용할 때는 00 결과를 01~03의 `MANUAL_PATH`에 지정합니다. 실행 결과는 `runs/`에 저장합니다.

현재 공개 헤더와 컬럼 설명을 바탕으로 실험을 구성했습니다. 대회 원본을 입력한 뒤 실제 불량 F1과 수기 커버리지를 기록합니다.
