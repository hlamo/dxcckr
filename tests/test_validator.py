"""Tests for Validation Gate (B1-B6, W1-W4, 5 broken CSV cases with Line N diagnostics)."""

from scrapers.core.config import load_awards_config
from scrapers.core.models import (
    AwardLatestData,
    AwardSourceSummary,
    BaselineSummary,
    CategoryData,
    CategorySource,
    StationRecord,
    YoyDelta,
)
from scrapers.core.validator import validate_award_latest, validate_manual_records_csv


def _kdn_cfg():
    cfg = load_awards_config()
    return next(a for a in cfg.awards if a.award_id == "kdn")


def _dxcc_cfg():
    cfg = load_awards_config()
    return next(a for a in cfg.awards if a.award_id == "dxcc")


def test_five_broken_csv_cases_blocked_with_line_numbers(tmp_path):
    kdn_cfg = _kdn_cfg()
    dxcc_cfg = _dxcc_cfg()

    # 1. CP949 encoding
    p1 = tmp_path / "cp949.csv"
    p1.write_bytes("category_key,callsign,current_count,total_count,source_global_rank,notes\nkdn_all,HL0AAA,200,,,한글\n".encode("cp949"))
    r1 = validate_manual_records_csv(p1, kdn_cfg)
    assert not r1.passed and "CP949" in r1.blocking_errors[0] and "Line 1" in r1.blocking_errors[0]

    # 2. Missing required column
    p2 = tmp_path / "missing_col.csv"
    p2.write_text("category_key,callsign,current_count\nkdn_all,HL0AAA,200\n", encoding="utf-8-sig")
    r2 = validate_manual_records_csv(p2, kdn_cfg)
    assert not r2.passed and "[B1]" in r2.blocking_errors[0] and "Line 1" in r2.blocking_errors[0]

    # 3. Duplicate callsign (Line 3)
    p3 = tmp_path / "dup.csv"
    p3.write_text(
        "category_key,callsign,current_count,total_count,source_global_rank,notes\n"
        "kdn_all,HL0AAA,200,,,\n"
        "kdn_all,HL0AAA,210,,,\n",
        encoding="utf-8-sig",
    )
    r3 = validate_manual_records_csv(p3, kdn_cfg)
    assert not r3.passed and "[B2]" in r3.blocking_errors[0] and "Line 3" in r3.blocking_errors[0]

    # 4. Out of range (Line 2)
    p4 = tmp_path / "range.csv"
    p4.write_text(
        "category_key,callsign,current_count,total_count,source_global_rank,notes\n"
        "kdn_all,HL0AAA,999,,,\n",
        encoding="utf-8-sig",
    )
    r4 = validate_manual_records_csv(p4, kdn_cfg)
    assert not r4.passed and "[B3]" in r4.blocking_errors[0] and "Line 2" in r4.blocking_errors[0]

    # 5. current_count > total_count (Line 2)
    p5 = tmp_path / "cur_gt_tot.csv"
    p5.write_text(
        "category_key,callsign,current_count,total_count,source_global_rank,notes\n"
        "mixed_hr,HL0AAA,340,335,,\n",
        encoding="utf-8-sig",
    )
    r5 = validate_manual_records_csv(p5, dxcc_cfg)
    assert not r5.passed and "[B3]" in r5.blocking_errors[0] and "Line 2" in r5.blocking_errors[0]


def test_b4_drop_and_b5_date_regression_and_force_bypass():
    dxcc_cfg = _dxcc_cfg()
    yoy_ph = YoyDelta(None, "no_baseline")

    prev = AwardLatestData(
        award_id="dxcc",
        rank_basis="official_single",
        source=AwardSourceSummary("", "2026-11-20", "sha256:" + "a" * 64),
        data_changed_at="2026-11-20T00:00:00Z",
        baseline=BaselineSummary(None, False, None, None, None),
        categories=[
            CategoryData(
                key="mixed_hr",
                label="Mixed Honor Roll",
                source_kind="honor_roll",
                rank_metric="current",
                has_current=True,
                has_total=True,
                source=CategorySource("", "2026-11-20", "sha256:" + "a" * 64),
                total_world_stations=100,
                kr_station_count=20,
                records=[],
            )
        ],
    )
    # 50% drop (100 -> 50) and date regression (11-20 -> 11-10)
    curr = AwardLatestData(
        award_id="dxcc",
        rank_basis="official_single",
        source=AwardSourceSummary("", "2026-11-10", "sha256:" + "b" * 64),
        data_changed_at="2026-11-29T00:00:00Z",
        baseline=BaselineSummary(None, False, None, None, None),
        categories=[
            CategoryData(
                key="mixed_hr",
                label="Mixed Honor Roll",
                source_kind="honor_roll",
                rank_metric="current",
                has_current=True,
                has_total=True,
                source=CategorySource("", "2026-11-10", "sha256:" + "b" * 64),
                total_world_stations=50,
                kr_station_count=1,
                records=[StationRecord(1, None, 1, "HL0AAA", [], 338, 340, "338 HL0AAA/340", "auto", None, yoy_ph)],
            )
        ],
    )

    res_blocked = validate_award_latest(curr, dxcc_cfg, prev_data=prev, force=False)
    assert not res_blocked.passed
    assert any("[B4]" in e for e in res_blocked.blocking_errors)
    assert any("[B5]" in e for e in res_blocked.blocking_errors)

    res_forced = validate_award_latest(curr, dxcc_cfg, prev_data=prev, force=True)
    assert res_forced.passed


def test_b1_blocks_view_and_profile_csv_uploads(tmp_path, ):
    kdn_cfg = _kdn_cfg()
    for suffix in ("_view.csv", "_profile.csv"):
        p = tmp_path / f"HL3IUA_20261209{suffix}"
        p.write_text("\ufeffcategory_key,callsign,current_count,total_count,source_global_rank,notes\n", encoding="utf-8")
        res = validate_manual_records_csv(p, kdn_cfg)
        assert not res.passed
        assert any("[B1]" in e for e in res.blocking_errors)
