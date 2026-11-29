"""Tests for baseline comparison year selection and YoY delta computation."""

from datetime import datetime, timezone

from scrapers.core.baseline import select_comparison_baseline
from scrapers.core.models import (
    AnnualBaseline,
    AnnualCategoryData,
    AnnualRecord,
    StationRecord,
    YoyDelta,
)
from scrapers.core.yoy import apply_yoy


def _make_annual(year: int) -> AnnualBaseline:
    return AnnualBaseline(
        award_id="dxcc",
        year=year,
        baseline_policy="as_held_dec31",
        cutoff=f"{year}-12-31T23:59:59+09:00",
        origin="auto_freeze",
        frozen_at=f"{year+1}-01-01T00:30:00+09:00",
        frozen_by="github:actions",
        source_published_at=f"{year}-12-28",
        source_snapshot=f"{year}-12-28_12345678.json",
        categories=[
            AnnualCategoryData(
                key="mixed_hr",
                source_published_at=f"{year}-12-28",
                total_world_stations=500,
                records=[
                    AnnualRecord("HL0UP", 334, 348, 2, 91, "auto"),
                    AnnualRecord("HL0DOWN", 339, 345, 1, 50, "auto"),
                    AnnualRecord("HL0SAME", 336, 340, 3, 70, "auto"),
                ],
            )
        ],
    )


def test_select_comparison_baseline_year_by_kst(tmp_path):
    annual_dir = tmp_path / "annual"
    annual_dir.mkdir()
    (annual_dir / "2024.json").write_text(_make_annual(2024).to_json(), encoding="utf-8")
    (annual_dir / "2025.json").write_text(_make_annual(2025).to_json(), encoding="utf-8")

    # 2026-12-31 23:50 KST (UTC 14:50) -> still 2026 in KST -> selects 2025
    b_dec = select_comparison_baseline(annual_dir, now_utc=datetime(2026, 12, 31, 14, 50, tzinfo=timezone.utc))
    assert b_dec is not None and b_dec.year == 2025

    # 2027-01-01 00:10 KST (UTC 2026-12-31 15:10) -> already 2027 in KST -> selects 2025 (or 2026 if frozen)
    (annual_dir / "2026.json").write_text(_make_annual(2026).to_json(), encoding="utf-8")
    b_jan = select_comparison_baseline(annual_dir, now_utc=datetime(2026, 12, 31, 15, 10, tzinfo=timezone.utc))
    assert b_jan is not None and b_jan.year == 2026


def test_yoy_all_five_statuses_and_kr_rank_delta_sign():
    baseline = _make_annual(2025)
    placeholder = YoyDelta(baseline_year=None, status="no_baseline")
    records = [
        StationRecord(1, None, 85, "HL0UP", [], 338, 352, "338 HL0UP/352", "auto", None, placeholder),
        StationRecord(2, None, 60, "HL0DOWN", [], 337, 343, "337 HL0DOWN/343", "auto", None, placeholder),
        StationRecord(3, None, 70, "HL0SAME", [], 336, 340, "336 HL0SAME/340", "auto", None, placeholder),
        StationRecord(4, None, 95, "HL0NEW", [], 335, 335, "335 HL0NEW", "auto", None, placeholder),
    ]

    apply_yoy(records, "mixed_hr", "current", baseline)
    by_call = {r.callsign: r.yoy for r in records}

    # up: rank 2 -> 1 => kr_rank_delta = +1
    assert by_call["HL0UP"].status == "up"
    assert by_call["HL0UP"].current_delta == 4
    assert by_call["HL0UP"].kr_rank_delta == 1
    assert by_call["HL0UP"].global_rank_delta == 6

    # down: rank 1 -> 2 => kr_rank_delta = -1
    assert by_call["HL0DOWN"].status == "down"
    assert by_call["HL0DOWN"].current_delta == -2
    assert by_call["HL0DOWN"].kr_rank_delta == -1

    # same
    assert by_call["HL0SAME"].status == "same"
    assert by_call["HL0SAME"].current_delta == 0
    assert by_call["HL0SAME"].kr_rank_delta == 0

    # new
    assert by_call["HL0NEW"].status == "new"
    assert by_call["HL0NEW"].prev_current_count is None
    assert by_call["HL0NEW"].kr_rank_delta is None

    # no_baseline
    apply_yoy(records, "mixed_hr", "current", None)
    assert all(r.yoy.status == "no_baseline" for r in records)


def test_timeline_optout_preserves_original_kr_rank_gap_and_departed_station(tmp_path):
    import json
    from scrapers.core.callsign import AliasEntry, AliasResolver
    from scrapers.core.config import load_awards_config, validate_against_schema
    from scrapers.core.override import OptOutEntry
    from scrapers.core.timeline import build_timeline

    cfg = load_awards_config()
    dxcc_cfg = next(a for a in cfg.awards if a.award_id == "dxcc")

    annual_dir = tmp_path / "annual"
    annual_dir.mkdir()
    # 2025 baseline has HL0UP (rank 2), HL0DOWN (rank 1 - will be opted out!), HL0SAME (rank 3)
    (annual_dir / "2025.json").write_text(_make_annual(2025).to_json(), encoding="utf-8")

    # latest.json only has HL0UP (HL0SAME departed!)
    latest_p = tmp_path / "latest.json"
    latest_p.write_text(
        json.dumps(
            {
                "source": {"source_published_at": "2026-11-29"},
                "categories": [
                    {
                        "key": "mixed_hr",
                        "total_world_stations": 520,
                        "records": [
                            {"callsign": "HL0UP", "aliases": [], "current_count": 338, "total_count": 352, "kr_rank": 1, "computed_global_rank": 80}
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    tl = build_timeline(
        dxcc_cfg,
        annual_dir,
        latest_p,
        AliasResolver([AliasEntry("DS0UP", "HL0UP", public_alias=True)]),
        optouts=[OptOutEntry(callsign="HL0DOWN", scope="all")],
    )
    validate_against_schema(tl.to_dict(), "timeline")

    hr_tl = tl.categories["mixed_hr"]
    assert "HL0DOWN" not in hr_tl
    # Original kr_rank=2 of HL0UP in 2025 is preserved (rank 1 is a gap due to opt-out)
    assert hr_tl["HL0UP"]["2025"]["kr"] == 2
    assert hr_tl["HL0UP"]["aliases"] == ["DS0UP"]
    # HL0SAME departed in latest -> None
    assert hr_tl["HL0SAME"]["latest"] is None

