# 로컬 입력 파일

| 경로 | 내용 |
| --- | --- |
| `data/train.csv` | 대회 학습 공정 데이터와 `target`(Normal / AbNormal). 별도 ID가 있는 경우 제품 행마다 유일해야 합니다. |
| `data/test.csv` | 대회 추론 공정 데이터와 `Set ID`. |
| `data/sample_submission.csv` 또는 `data/submission.csv` | 공식 제출 양식. 같은 `Set ID` 집합과 양식의 순서를 사용합니다. |
| `data/auto_events.csv` | 수기 결합이 필요한 경우 제품 행마다 `Set ID`, `product_key`, `line`, `decision_at`을 제공합니다. |
| `data/manual_measurements.csv` | 수기 결합이 필요한 경우 `product_key`, `line`, `observed_at`, `logged_at`과 측정값을 제공합니다. |

수기 파일의 `product_key`와 `line`은 자동 파일과 같은 명세를 사용합니다. 시각에는 ISO 8601의 명시적 오프셋을 포함합니다(예: `2024-08-20T13:30:00+09:00`). `logged_at`은 현업 측정값이 모델에 실제로 제공될 수 있었던 시각입니다. 00 노트북의 `VALUE_COLUMNS`에 판단 시점에 사용 가능한 측정 항목을 적습니다.

00이 저장한 결합 피처는 `Set ID`로 연결합니다. 학습 CSV에 그 ID가 없는 경우에는 생산 제품 키와 대회 행을 연결한 매핑이 필요합니다. 평가와 제출은 02·03을 사용합니다. 원본과 실행 산출물은 로컬 경로에 둡니다. [공개 대회 안내](https://github.com/xooyong/LG-Aimers-5/blob/main/LG대회설명.txt)
