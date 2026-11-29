"""Tests for callsign normalization, Korean classification, and alias resolution."""

import pytest

from scrapers.core.callsign import (
    AliasCycleError,
    AliasEntry,
    AliasResolver,
    is_korean_callsign,
    normalize_callsign,
)


@pytest.mark.parametrize(
    "raw_token, expected_base, expected_kr",
    [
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
        # 3. D7 ~ D9 계열
        ("D70A", "D70A", True),
        ("DT8J", "DT8J", True),
        ("D90K", "D90K", True),
        ("D73G", "D73G", True),
        # 4. 한국 기념국 및 특별국
        ("HL0KOREA", "HL0KOREA", True),
        ("HL80KOREA", "HL80KOREA", True),
        ("HL0HQ", "HL0HQ", True),
        ("HL90K", "HL90K", True),
        # 5. 포터블 및 슬래시 표기
        ("W1/HL1ABC", "HL1ABC", True),
        ("HL1ABC/W1", "HL1ABC", True),
        ("HL1/W1ABC", "W1ABC", False),
        ("HL1ABC/P", "HL1ABC", True),
        ("HL1ABC/4", "HL1ABC", True),
        ("HL1ABC/2026", "HL1ABC", True),
        ("KH6/HL2IFR/P", "HL2IFR", True),
        # 6. 구두점 제거
        ("*HL1AAA*", "HL1AAA", True),
        ("*W2OKM*", "W2OKM", False),
        ("#HL5NBM", "HL5NBM", True),
        # 7. 외국 호출부호
        ("JA1BK", "JA1BK", False),
        ("W1AW", "W1AW", False),
        ("4X4DK", "4X4DK", False),
        ("EA8AK", "EA8AK", False),
        ("CT1EEB", "CT1EEB", False),
        # 8. 접미부 0자 및 숫자 전용 토큰 차단
        ("HL1", "HL1", False),
        ("DS5", "DS5", False),
        ("HL2026", "HL2026", False),
        ("D71", "D71", False),
        ("6M2026", "6M2026", False),
    ],
)
def test_callsign_parsing_and_korean_classification(raw_token, expected_base, expected_kr):
    base = normalize_callsign(raw_token)
    assert base == expected_base
    assert is_korean_callsign(base) == expected_kr


def test_alias_chain_and_public_alias_visibility():
    resolver = AliasResolver(
        [
            AliasEntry(old_callsign="DS0AAA", new_callsign="HL0AAA", public_alias=True),
            AliasEntry(old_callsign="HL0AAA", new_callsign="HL0BBB", public_alias=False),
        ]
    )
    canon, pub_aliases = resolver.resolve("DS0AAA")
    assert canon == "HL0BBB"
    assert pub_aliases == ["DS0AAA"]

    group = resolver.get_equivalence_group("HL0BBB")
    assert group == {"DS0AAA", "HL0AAA", "HL0BBB"}


def test_alias_cycle_raises_b2():
    with pytest.raises(AliasCycleError, match=r"\[B2\]"):
        AliasResolver(
            [
                AliasEntry(old_callsign="HL0AAA", new_callsign="HL0BBB"),
                AliasEntry(old_callsign="HL0BBB", new_callsign="HL0AAA"),
            ]
        )
