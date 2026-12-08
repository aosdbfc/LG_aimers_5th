"""Interpret LG AIMERS 5th sensor headers for auditing and feature selection."""

import re


STAGES = ("Dam", "Fill1", "Fill2", "AutoClave")
ID = "Set ID"
TARGET = "target"
BATCH = "Workorder_Dam"
LINE = "Wip Line_Dam"
MODEL = "Model.Suffix_Dam"
EQUIPMENT = "Equipment_Dam"
STAGE_RE = re.compile(r"_(Dam|Fill1|Fill2|AutoClave)(?:\.\d+)?$")
SUFFIXES = {" Collect Result": "collected", " Unit Time": "unit_time", " Judge Value": "judgment"}
SECTIONS = {"1": "CID", "2": "Seg", "3": "Cluster"}


def domain_for(column):
    process_match = STAGE_RE.search(column)
    process = process_match.group(1) if process_match else "공통"
    field = column[:process_match.start()] if process_match else column
    role = "source_field"
    for suffix, kind in SUFFIXES.items():
        if field.endswith(suffix):
            field, role = field[:-len(suffix)], kind
            break

    word = field.casefold()
    section_match = re.search(r"stage\s*([123])\b", word)
    section = SECTIONS[section_match.group(1)] if section_match else ""
    axis_match = re.search(r"(?<!\w)([xyz]|θ)(?:\s+axis)?(?:\s*\(stage[123]\))?$", word)
    axis = axis_match.group(1).upper() if axis_match else ""
    meaning, check = _measurement(word)
    use = "candidate"

    if column == TARGET:
        role, use, meaning = "target", "exclude", "제품 이상 레이블"
    elif column == ID or re.search(r"workorder|insp\. seq|pallet\s*id|production qty", word):
        role, use = "traceability", "audit_only"
    elif "judge" in word or role == "judgment":
        role, use = "judgment", "exclude"
        check = "판정 발생 시각과 목표 레이블 중복 여부를 확인"
    elif role == "unit_time" or "unit time" in word:
        role, use = "unit_time", "audit_only"
        check = "측정 항목에 딸린 시간 기록의 단위·의미 확인. 시각 결합 키는 별도 확인"
    elif column.startswith("manual_value_") or column in {"manual_matched", "manual_age_minutes"}:
        role, meaning = "manual_signal", "판단 시점 이전에 연결된 수기 관측 또는 관측 상태"
        check = "동일 제품 키, 측정 시각, 입력 시각, 허용 경과 시간 확인"
    elif column.startswith("manual_") or re.search(r"collect date|timestamp|decision_at|observed_at|logged_at", word):
        role, use = "timestamp_or_audit", "audit_only"
    elif re.search(r"wip line|equipment|model\.suffix|process desc|receip no|workmode", word):
        role = "category"
    elif not process_match and role == "source_field":
        role, use = "unmapped", "audit_only"
        check = "원천과 관측 가능 시점을 확인한 뒤 피처로 등록"

    return {
        "column": column, "process": process, "field": field, "record_type": role,
        "section": section, "axis": axis, "meaning_ko": meaning, "model_use": use, "audit_ko": check,
    }


def _measurement(word):
    for pattern, meaning, check in (
        (r"^set id$", "제출 및 외부 기록 연결용 제품 행 ID", "동일 제품·재작업 여부와 키 유일성 확인"),
        (r"wip line", "생산 라인 코드", "라인별 설비·레시피 구성과 불량 표본 수 확인"),
        (r"process desc", "공정 단계 이름", "열의 단계 접미사와 값의 일치 여부 확인"),
        (r"equipment", "공정 설비 코드", "설비 교체와 모델·라인 조합 확인"),
        (r"model\.suffix", "제품 모델·사양 코드", "사양별 기준 범위와 신규 코드 확인"),
        (r"workorder", "생산 작업지시 식별자", "동일 작업지시가 학습·평가에 걸치는지 확인"),
        (r"insp\. seq", "검사 순번", "제품 ID 또는 절대시각과의 관계 확인"),
        (r"judge", "공정 검사 결과 또는 판정 코드", "최종 검사와의 관계 및 예측 시점 사용 가능 여부 확인"),
        (r"discharged speed", "레진 토출 속도", "동일 제품·설비의 속도 분포와 단위 확인"),
        (r"discharged time", "해당 제품 구간의 레진 토출 시간", "토출량과 같은 구간인지 확인하고 0과 미기록을 구분"),
        (r"dispense volume", "해당 제품 구간의 레진 토출량", "구간·레시피·단위를 맞춰 비교"),
        (r"head normal coordinate", "해당 제품 구간의 도포 좌표", "축 방향·원점·레시피를 맞춰 비교"),
        (r"standby position", "작업 대기 위치 좌표", "대기 위치와 실제 도포 경로를 구분"),
        (r"head clean", "노즐 세척 위치 좌표", "동일 노즐·설비에서 세척 위치 범위 확인"),
        (r"head purge", "레진 배출 위치 좌표", "도포 위치와 purge 위치의 좌표계를 확인"),
        (r"head zero", "헤드 기준 위치 좌표", "좌표 원점 및 보정 이력 확인"),
        (r"cure.*position", "경화 단계의 시작·종료·대기 위치 좌표", "위치 종류, X/Z/회전축, 좌표 원점을 맞춰 비교"),
        (r"cure speed", "경화 이동 속도", "경화 레시피와 단위를 확인"),
        (r"circle\d+ distance speed", "원호 구간의 R 계열 설정 항목", "구간 번호와 R 항목의 의미·단위 확인"),
        (r"line\d+ distance speed", "직선 구간의 레진 토출 속도 항목", "동일 구간 번호와 레시피 내 속도 확인"),
        (r"machine tact", "해당 공정의 소요시간 기록", "실제 경과 시간 단위와 정지·재가동 기록 확인"),
        (r"pallet\s*id", "운반 팔레트 식별자", "팔레트 재사용 주기 확인. 제품 식별자로 단독 사용 금지"),
        (r"production qty", "생산 수량 기록", "누적·제품 단위와 관측 시점 확인"),
        (r"receip no", "레시피 번호로 표기된 코드", "코드북 확인 후 범주형 처리"),
        (r"workmode", "설비 작업 모드 코드", "모드별 허용 범위와 코드북 확인"),
        (r"pressure", "Autoclave 단계별 압력 기록", "1·2·3단계를 구분하고 압력·시간 단위를 확인"),
        (r"chamber temp", "Autoclave 챔버 온도 기록", "온도 단위와 레시피별 기준 범위 확인"),
        (r"thickness", "두께로 표기된 계측 항목", "측정 위치와 0의 의미·단위 확인"),
    ):
        if re.search(pattern, word):
            return meaning, check
    return "원천 공정에 기록된 개별 항목", "장비 명세, 수집 시점, 원천 단위를 확인"
