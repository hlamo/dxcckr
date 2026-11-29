"""Tests for Schema v2.4 validation, deterministic serialization, and hashing."""

from copy import deepcopy

from scrapers.core.config import load_awards_config, validate_against_schema
from scrapers.core.models import (
    AnnualBaseline,
    AnnualCategoryData,
    AnnualRecord,
    AwardLatestData,
    AwardSourceSummary,
    BaselineSummary,
    CategoryData,
    CategorySource,
    RegistryAwardSummary,
    RegistryCategoryRef,
    RegistryData,
    StationRecord,
    TimelineData,
    YoyDelta,
    compute_source_bundle_hash,
)


def _make_sample_latest() -> AwardLatestData:
    bundle_hash = compute_source_bundle_hash([
        ("mixed_hr", "sha256:" + "a" * 64),
    ])
    return AwardLatestData(
        award_id="dxcc",
        rank_basis="official_single",
        source=AwardSourceSummary(
            hub_url="https://www.arrl.org/dxcc-standings",
            source_published_at="2026-11-15",
            source_bundle_hash=bundle_hash,
        ),
        data_changed_at="2026-11-23T02:18:40Z",
        baseline=BaselineSummary(
            year=2025,
            available=True,
            source_published_at="2025-12-10",
            frozen_at="2025-12-31T15:31:02Z",
            origin="manual_backfill",
        ),
        categories=[
            CategoryData(
                key="mixed_hr",
                label="Mixed Honor Roll",
                source_kind="honor_roll",
                rank_metric="current",
                has_current=True,
                has_total=True,
                source=CategorySource(
                    url="https://www.arrl.org/system/dxcc/view/DXCC-HR-20261115-USLetter.pdf",
                    source_published_at="2026-11-15",
                    source_hash="sha256:" + "a" * 64,
                ),
                total_world_stations=1234,
                kr_station_count=1,
                records=[
                    StationRecord(
                        kr_rank=1,
                        source_global_rank=None,
                        computed_global_rank=85,
                        callsign="HL0AAA",
                        aliases=[],
                        current_count=338,
                        total_count=352,
                        raw_token="338 HL0AAA/352",
                        data_origin="auto",
                        notes="Honor Roll",
                        yoy=YoyDelta(
                            baseline_year=2025,
                            status="up",
                            prev_current_count=334,
                            prev_total_count=348,
                            prev_kr_rank=2,
                            prev_computed_global_rank=91,
                            current_delta=4,
                            total_delta=4,
                            kr_rank_delta=1,
                            global_rank_delta=6,
                        ),
                    )
                ],
            )
        ],
    )


def test_awards_config_loads_and_validates():
    cfg = load_awards_config()
    assert cfg.schema_version == "2.4"
    assert cfg.timezone == "Asia/Seoul"
    award_ids = [a.award_id for a in cfg.awards]
    assert "dxcc" in award_ids
    assert "iota" in award_ids
    assert "kdn" in award_ids


def test_latest_schema_validation():
    latest = _make_sample_latest()
    validate_against_schema(latest.to_dict(), "latest")


def test_annual_schema_validation():
    annual = AnnualBaseline(
        award_id="dxcc",
        year=2025,
        baseline_policy="as_held_dec31",
        cutoff="2025-12-31T23:59:59+09:00",
        origin="manual_backfill",
        frozen_at="2026-01-05T03:10:00Z",
        frozen_by="github:admin-id",
        source_published_at="2025-12-10",
        source_snapshot=None,
        categories=[
            AnnualCategoryData(
                key="mixed_hr",
                source_published_at="2025-12-10",
                total_world_stations=410,
                records=[
                    AnnualRecord(
                        callsign="HL0AAA",
                        current_count=334,
                        total_count=348,
                        kr_rank=2,
                        computed_global_rank=91,
                        data_origin="manual_backfill",
                    )
                ],
            )
        ],
    )
    validate_against_schema(annual.to_dict(), "annual")


def test_timeline_schema_validation():
    timeline = TimelineData(
        award_id="dxcc",
        years=[2024, 2025],
        year_meta={
            "2024": {"origin": "manual_backfill", "source_published_at": "2024-12-05", "world": {"mixed_hr": 398}},
            "2025": {"origin": "manual_backfill", "source_published_at": "2025-12-10", "world": {"mixed_hr": 410}},
            "latest": {"source_published_at": "2026-11-15", "world": {"mixed_hr": 421}},
        },
        categories={
            "mixed_hr": {
                "HL0AAA": {
                    "aliases": [],
                    "2024": {"cur": 332, "tot": 346, "kr": 2, "g": 97},
                    "2025": {"cur": 334, "tot": 348, "kr": 2, "g": 91},
                    "latest": {"cur": 338, "tot": 352, "kr": 1, "g": 85},
                },
                "HL0BBB": {
                    "aliases": ["DS0BBB"],
                    "2025": {"cur": 330, "tot": 330, "kr": 5, "g": 120},
                    "latest": None,
                },
            }
        },
    )
    validate_against_schema(timeline.to_dict(), "timeline")
    assert timeline.compute_timeline_hash().startswith("sha256:")


def test_registry_schema_validation():
    registry = RegistryData(
        generated_at="2026-11-23T02:18:45Z",
        repo_url="https://github.com/my-org/AwardRankWeb",
        awards=[
            RegistryAwardSummary(
                award_id="dxcc",
                label="ARRL DXCC",
                type="auto",
                enabled=True,
                status="ok",
                error_message=None,
                checked_at="2026-11-23T02:15:12Z",
                last_success_at="2026-11-23T02:18:40Z",
                data_changed_at="2026-11-23T02:18:40Z",
                source_published_at="2026-11-15",
                content_hash="sha256:" + "b" * 64,
                timeline_hash="sha256:" + "c" * 64,
                baseline_year=2025,
                annual_years=[2024, 2025],
                baseline_pending=False,
                manual_source_path=None,
                categories=[RegistryCategoryRef(key="mixed_hr", label="Mixed Honor Roll")],
            )
        ],
    )
    validate_against_schema(registry.to_dict(), "registry")


def test_deterministic_serialization_byte_identical():
    latest1 = _make_sample_latest()
    latest2 = _make_sample_latest()
    bytes1 = latest1.to_json().encode("utf-8")
    bytes2 = latest2.to_json().encode("utf-8")
    assert bytes1 == bytes2


def test_content_hash_ignores_yoy_and_timestamps_but_detects_count_change():
    base = _make_sample_latest()
    base_hash = base.compute_content_hash()

    # Differ only in timestamps and yoy
    modified_meta = deepcopy(base)
    modified_meta.data_changed_at = "2026-12-01T00:00:00Z"
    modified_meta.snapshot_at = "2026-12-01T00:00:00Z"
    modified_meta.source.source_published_at = "2026-11-30"
    modified_meta.categories[0].source.source_published_at = "2026-11-30"
    modified_meta.categories[0].records[0].yoy = YoyDelta(
        baseline_year=2024,
        status="same",
        prev_current_count=338,
        prev_total_count=352,
        prev_kr_rank=1,
        prev_computed_global_rank=85,
        current_delta=0,
        total_delta=0,
        kr_rank_delta=0,
        global_rank_delta=0,
    )
    assert modified_meta.compute_content_hash() == base_hash

    # Differ in a single current_count
    modified_count = deepcopy(base)
    modified_count.categories[0].records[0].current_count = 339
    assert modified_count.compute_content_hash() != base_hash


def test_source_bundle_hash_order_independent():
    h1 = compute_source_bundle_hash([("mixed", "sha256:111"), ("cw", "sha256:222")])
    h2 = compute_source_bundle_hash([("cw", "sha256:222"), ("mixed", "sha256:111")])
    assert h1 == h2
    assert h1.startswith("sha256:")
