import re
import pytest

# 한국 호출부호 정규식 (v2.4 설계서 3.8절)
KR_CALLSIGN_REGEX = re.compile(r'^(?:HL|DS|DT|6[K-N]|D[7-9])[0-9]{1,4}[A-Z][A-Z0-9]{0,7}$')


def normalize_callsign(token: str) -> str:
    """기본 호출부호 선택 및 정규화 (3.8절 규칙)"""
    clean = re.sub(r'^[^\w]+|[^\w]+$', '', token.strip().upper())
    if '/' in clean:
        parts = [p for p in clean.split('/') if any(c.isalpha() for c in p) and any(c.isdigit() for c in p)]
        if parts:
            # 영문과 숫자를 모두 포함하는 가장 긴 세그먼트
            return max(parts, key=len)
    return clean


def is_korean_callsign(base_callsign: str) -> bool:
    """기본 호출부호 기준 대한민국 호출부호 여부 판정"""
    return bool(KR_CALLSIGN_REGEX.match(base_callsign))


@pytest.mark.parametrize("raw_token, expected_base, expected_kr", [
    # 1. 표준 일반국 (HL1~9, DS1~5, DT1~9)
    ("HL1AAA", "HL1AAA", True),
    ("HL2IFR", "HL2IFR", True),
    ("HL3DE", "HL3DE", True),
    ("HL5NBM", "HL5NBM", True),
    ("DS1JFY", "DS1JFY", True),
    ("DS5USH", "DS5USH", True),
    ("DT8A", "DT8A", True),
    ("DT0HQ", "DT0HQ", True),
    
    # 2. 6K ~ 6N 특별/일반 할당 계열
    ("6K2AVL", "6K2AVL", True),
    ("6L0NJ", "6L0NJ", True),
    ("6M0M", "6M0M", True),
    ("6N2A", "6N2A", True),
    ("6K2026A", "6K2026A", True),
    ("6K2026KOREA", "6K2026KOREA", True),
    
    # 3. D7 ~ D9 계열 (남극 기지, 특별 이벤트)
    ("D70A", "D70A", True),
    ("DT8J", "DT8J", True),     # 남극 장보고기지
    ("D90K", "D90K", True),
    ("D73G", "D73G", True),
    
    # 4. 한국 기념국 및 특별국 (HL0KOREA, HL80..., 6K...)
    ("HL0KOREA", "HL0KOREA", True),
    ("HL80KOREA", "HL80KOREA", True),
    ("HL0HQ", "HL0HQ", True),
    ("HL90K", "HL90K", True),
    
    # 5. 포터블 및 슬래시 표기 처리 (해외 운용 vs 국내 운용)
    ("W1/HL1ABC", "HL1ABC", True),      # 해외 운용 한국국 (포함)
    ("HL1ABC/W1", "HL1ABC", True),      # 해외 운용 한국국 (포함)
    ("HL1/W1ABC", "W1ABC", False),      # 국내 운용 외국국 (제외)
    ("HL1ABC/P", "HL1ABC", True),       # 포터블
    ("HL1ABC/4", "HL1ABC", True),       # 지역 포터블
    ("HL1ABC/2026", "HL1ABC", True),    # 기념 연도 포터블
    ("KH6/HL2IFR/P", "HL2IFR", True),   # 다중 슬래시 포터블
    
    # 6. 구두점 및 기호 제거 (*HL1AAA*, #DS5USH 등)
    ("*HL1AAA*", "HL1AAA", True),
    ("*W2OKM*", "W2OKM", False),
    ("#HL5NBM", "HL5NBM", True),
    
    # 7. 외국 호출부호 (제외)
    ("JA1BK", "JA1BK", False),
    ("W1AW", "W1AW", False),
    ("4X4DK", "4X4DK", False),
    ("EA8AK", "EA8AK", False),
    ("CT1EEB", "CT1EEB", False),
    
    # 8. 오탐 방지: 접미부 0자 또는 숫자 전용 토큰 차단
    ("HL1", "HL1", False),              # 접미부 영문 없음 -> 차단
    ("DS5", "DS5", False),              # 접미부 영문 없음 -> 차단
    ("HL2026", "HL2026", False),        # 숫자만 있음 -> 차단
    ("D71", "D71", False),              # 접미부 영문 없음 -> 차단
    ("6M2026", "6M2026", False),        # 숫자만 있음 -> 차단
])
def test_callsign_parsing_and_korean_classification(raw_token, expected_base, expected_kr):
    base = normalize_callsign(raw_token)
    assert base == expected_base, f"Base callsign mismatch for '{raw_token}': got '{base}', expected '{expected_base}'"
    is_kr = is_korean_callsign(base)
    assert is_kr == expected_kr, f"Korean classification mismatch for '{raw_token}' (base '{base}'): got {is_kr}, expected {expected_kr}"
