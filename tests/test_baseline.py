"""Tests for annual baseline freezing (KST cutoff), idempotency, grace period (B6), backfill, and 400-day cleanup."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from scrapers.core.baseline import (
    BaselineImmutableError,
    backfill_annual_baseline,
    freeze_annual_baseline,
)
from scrapers.core.config import load_awards_config
from scrapers.core.storage import cleanup_old_history


def _dxcc_cfg():
    cfg = load_awards_config()
    return next(a for a in cfg.awards if a.award_id == "dxcc")


def _write_snapshot(history_dir, filename: str, snapshot_at_utc: str, cur_score: int, pub_date: str):
    payload = {
        "schema_version": "2.4",
        "award_id": "dxcc",
        "rank_basis": "official_single",
        "tie_rule": "standard_competition_1224",
        "source": {
            "hub_url": "https://www.arrl.org/dxcc-standings",
            "source_published_at": pub_date,
            "source_bundle_hash": "sha256:" + "a" * 64,
        },
        "data_changed_at": snapshot_at_utc,
        "snapshot_at": snapshot_at_utc,
        "content_hash": "sha256:" + ("b" if cur_score == 338 else "c") * 64,
        "baseline": {"year": None, "available": False, "source_published_at": None, "frozen_at": None, "origin": None},
        "categories": [
            {
                "key": "mixed_hr",
                "label": "Mixed Honor Roll",
                "source_kind": "honor_roll",
                "rank_metric": "current",
                "has_current": True,
                "has_total": True,
                "source": {"url": "", "source_published_at": pub_date, "source_hash": "sha256:" + "a" * 64},
                "total_world_stations": 100,
                "kr_station_count": 1,
                "records": [
                    {
                        "kr_rank": 1,
                        "source_global_rank": None,
                        "computed_global_rank": 10,
                        "callsign": "HL0AAA",
                        "aliases": [],
                        "current_count": cur_score,
                        "total_count": 350,
                        "raw_token": f"{cur_score} HL0AAA/350",
                        "data_origin": "auto",
                        "notes": None,
                    }
                ],
            }
        ],
    }
    (history_dir / filename).write_text(json.dumps(payload), encoding="utf-8")


def test_freeze_kst_cutoff_idempotency_and_grace_period(tmp_path):
    dxcc_cfg = _dxcc_cfg()
    h_dir = tmp_path / "history"
    a_dir = tmp_path / "annual"
    h_dir.mkdir()

    # KST 2026-12-31 23:50 == UTC 2026-12-31 14:50 (should be selected for 2026!)
    _write_snapshot(h_dir, "2026-12-31_11111111.json", "2026-12-31T14:50:00Z", 338, "2026-12-30")
    # KST 2027-01-01 00:10 == UTC 2026-12-31 15:10 (belongs to 2027, MUST NOT be selected for 2026!)
    _write_snapshot(h_dir, "2027-01-01_22222222.json", "2026-12-31T15:10:00Z", 339, "2027-01-01")

    jan1_utc = datetime(2027, 1, 1, 0, 30, tzinfo=timezone.utc)
    b1, st1 = freeze_annual_baseline(dxcc_cfg, 2026, h_dir, a_dir, now_utc=jan1_utc)
    assert st1 == "created"
    assert b1 is not None
    assert b1.categories[0].records[0].current_count == 338
    assert b1.source_snapshot == "2026-12-31_11111111.json"

    # Idempotent second run
    b2, st2 = freeze_annual_baseline(dxcc_cfg, 2026, h_dir, a_dir, now_utc=jan1_utc)
    assert st2 == "unchanged"
    assert b2.content_hash == b1.content_hash

    # Simulate a new snapshot before cutoff (e.g. grace period overwrite vs post-grace B6 block)
    _write_snapshot(h_dir, "2026-12-31_33333333.json", "2026-12-31T14:55:00Z", 340, "2026-12-31")
    feb2_utc = datetime(2027, 2, 2, 0, 0, tzinfo=timezone.utc)
    with pytest.raises(BaselineImmutableError, match=r"\[B6\]"):
        freeze_annual_baseline(dxcc_cfg, 2026, h_dir, a_dir, now_utc=feb2_utc)


def test_backfill_with_meta_json_and_amendment_reason_required(tmp_path):
    dxcc_cfg = _dxcc_cfg()
    bf_dir = tmp_path / "backfill"
    a_dir = tmp_path / "annual"
    bf_dir.mkdir()

    csv_p = bf_dir / "2025.csv"
    csv_p.write_text(
        "category_key,callsign,current_count,total_count,source_global_rank,source_published_at,evidence\n"
        "mixed_hr,HL0AAA,334,348,,2025-12-10,ARRL 2025-12\n",
        encoding="utf-8-sig",
    )
    meta_p = bf_dir / "2025.meta.json"
    meta_p.write_text(
        json.dumps({"world": {"mixed_hr": 410}, "reason": "초기 2025 백필"}),
        encoding="utf-8",
    )

    b1 = backfill_annual_baseline(dxcc_cfg, 2025, csv_p, a_dir)
    assert b1.categories[0].total_world_stations == 410
    assert b1.amendments == []

    # Amending existing 2025.json without reason -> B6
    meta_p.write_text(json.dumps({"world": {"mixed_hr": 412}, "reason": ""}), encoding="utf-8")
    with pytest.raises(BaselineImmutableError, match=r"\[B6\]"):
        backfill_annual_baseline(dxcc_cfg, 2025, csv_p, a_dir)

    # With reason -> records amendment
    b2 = backfill_annual_baseline(dxcc_cfg, 2025, csv_p, a_dir, reason="세계 등재자 수 정정", pr=42)
    assert len(b2.amendments) == 1
    assert b2.amendments[0].reason == "세계 등재자 수 정정"
    assert b2.amendments[0].pr == 42


def test_cleanup_protects_single_latest_snapshot_even_over_400_days(tmp_path):
    h_dir = tmp_path / "history"
    a_dir = tmp_path / "annual"
    h_dir.mkdir()
    a_dir.mkdir()

    # Single snapshot from 500 days ago
    now_utc = datetime(2026, 11, 29, 0, 0, tzinfo=timezone.utc)
    old_utc = (now_utc - timedelta(days=500)).strftime("%Y-%m-%dT%H:%M:%SZ")
    _write_snapshot(h_dir, "2025-07-17_11111111.json", old_utc, 338, "2025-07-17")

    deleted = cleanup_old_history(h_dir, a_dir, now_utc=now_utc, retention_days=400)
    assert deleted == []
    assert (h_dir / "2025-07-17_11111111.json").exists()
