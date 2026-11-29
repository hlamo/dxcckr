"""Tests for ARRL DXCC adapter against synthetic fixtures and validation rules (B1/B3/W3)."""

import json
from pathlib import Path

import pytest

from scrapers.adapters.dxcc import DxccAdapter, DxccValidationError, check_cross_file_totals
from scrapers.core.callsign import AliasResolver
from scrapers.core.config import load_awards_config
from scrapers.core.models import RawStationEntry
from scrapers.core.override import merge_global_entries
from scrapers.core.pdf_layout import WordBox, words_from_mock_dicts
from scrapers.core.ranking import rank_category

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _get_dxcc_adapter_and_cat(cat_key: str):
    cfg = load_awards_config()
    dxcc_cfg = next(a for a in cfg.awards if a.award_id == "dxcc")
    cat_cfg = next(c for c in dxcc_cfg.categories if c.key == cat_key)
    return DxccAdapter(dxcc_cfg), dxcc_cfg, cat_cfg


@pytest.mark.parametrize(
    "fixture_name, cat_key",
    [
        ("dxcc_hr_synthetic.json", "mixed_hr"),
        ("dxcc_mixed_synthetic.json", "mixed"),
        ("dxcc_chal_synthetic.json", "challenge"),
    ],
)
def test_dxcc_synthetic_fixtures_match_expected(fixture_name, cat_key):
    data = json.loads((FIXTURES_DIR / fixture_name).read_text(encoding="utf-8"))
    adapter, dxcc_cfg, cat_cfg = _get_dxcc_adapter_and_cat(cat_key)
    words = words_from_mock_dicts(data["mock_words"])

    raw_entries, warnings = adapter.parse_words(words, cat_cfg)
    assert not warnings

    # Compare parsed world entries
    for got, exp in zip(raw_entries, data["expected_world_entries"]):
        assert got.callsign == exp["callsign"]
        assert got.current_count == exp["current_count"]
        assert got.total_count == exp["total_count"]

    # Compare ranked Korean records
    merged = merge_global_entries(
        raw_entries, "dxcc", cat_key, cat_cfg.rank_metric, data["source_published_at"], AliasResolver()
    )
    ranked = rank_category(merged.entries, cat_cfg.rank_metric, dxcc_cfg.rank_basis)
    assert len(ranked.records) == len(data["expected_kr_records"])
    for got_kr, exp_kr in zip(ranked.records, data["expected_kr_records"]):
        assert got_kr.callsign == exp_kr["callsign"]
        assert got_kr.kr_rank == exp_kr["kr_rank"]
        assert got_kr.current_count == exp_kr["current_count"]
        assert got_kr.total_count == exp_kr["total_count"]
        assert got_kr.computed_global_rank == exp_kr["computed_global_rank"]


def test_dxcc_block_header_inheritance_across_columns_and_pages():
    adapter, _, cat_cfg = _get_dxcc_adapter_and_cat("mixed_hr")
    # Page 1 Col 1 has 340, Page 1 Col 2 has HL0AAA, Page 2 Col 1 has DS0BBB (inherits 340!)
    words = words_from_mock_dicts(
        [
            {"text": "ARRL", "x0": 240.0, "top": 53.0, "page": 1},
            {"text": "Honor", "x0": 280.0, "top": 53.0, "page": 1},
            {"text": "Roll", "x0": 320.0, "top": 53.0, "page": 1},
            {"text": "340", "x0": 54.0, "top": 220.0, "page": 1},
            {"text": "JA0BBB/354", "x0": 54.0, "top": 240.0, "page": 1},
            {"text": "HL0AAA", "x0": 200.0, "top": 220.0, "page": 1},
            {"text": "DS0BBB/345", "x0": 54.0, "top": 60.0, "page": 2},
        ]
    )
    entries, _ = adapter.parse_words(words, cat_cfg)
    by_call = {e.callsign: e for e in entries}
    assert by_call["JA0BBB"].current_count == 340 and by_call["JA0BBB"].total_count == 354
    assert by_call["HL0AAA"].current_count == 340 and by_call["HL0AAA"].total_count == 340
    assert by_call["DS0BBB"].current_count == 340 and by_call["DS0BBB"].total_count == 345


def test_dxcc_non_descending_block_header_raises_b3():
    adapter, _, cat_cfg = _get_dxcc_adapter_and_cat("mixed")
    words = [
        WordBox(240.0, 53.0, 270.0, 68.0, "ARRL", 1),
        WordBox(275.0, 53.0, 310.0, 68.0, "Mixed", 1),
        WordBox(54.0, 220.0, 78.0, 235.0, "200", 1),
        WordBox(54.0, 240.0, 100.0, 252.0, "HL0AAA", 1),
        WordBox(54.0, 260.0, 78.0, 275.0, "215", 1),  # Ascending inversion!
        WordBox(54.0, 280.0, 100.0, 292.0, "HL0BBB", 1),
    ]
    with pytest.raises(DxccValidationError, match=r"\[B3\]"):
        adapter.parse_words(words, cat_cfg)


def test_dxcc_title_mismatch_raises_b1():
    adapter, _, standings_cat = _get_dxcc_adapter_and_cat("mixed")
    # Standings category fed an Honor Roll title PDF
    words = [
        WordBox(240.0, 53.0, 280.0, 68.0, "ARRL", 1),
        WordBox(285.0, 53.0, 320.0, 68.0, "Honor", 1),
        WordBox(325.0, 53.0, 350.0, 68.0, "Roll", 1),
    ]
    with pytest.raises(DxccValidationError, match=r"\[B1\]"):
        adapter.parse_words(words, standings_cat)


def test_dxcc_cross_file_total_mismatch_warns_w3():
    hr = [RawStationEntry("340 HL0AAA/345", "HL0AAA", 340, 345)]
    st = [RawStationEntry("344 HL0AAA", "HL0AAA", None, 344)]
    warnings = check_cross_file_totals(hr, st)
    assert len(warnings) == 1
    assert "[W3]" in warnings[0]
