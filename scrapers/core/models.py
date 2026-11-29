"""Data models and deterministic serialization / hashing utilities (Schema v2.4)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any, Optional


SCHEMA_VERSION = "2.4"


def canonical_json_dumps(data: Any) -> str:
    """Serialize data deterministically for hashing (compact, sorted keys)."""
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def deterministic_json_dumps(data: Any) -> str:
    """Serialize data deterministically for file output (formatted, sorted keys)."""
    return json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def sha256_prefixed(payload: bytes | str) -> str:
    """Compute SHA-256 hash with 'sha256:' prefix."""
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def compute_source_bundle_hash(category_sources: list[tuple[str, str]]) -> str:
    """Compute source_bundle_hash from sorted (category_key, source_hash) pairs."""
    sorted_pairs = sorted(category_sources, key=lambda pair: pair[0])
    return sha256_prefixed(canonical_json_dumps(sorted_pairs))


@dataclass
class CategoryConfig:
    key: str
    label: str
    source_kind: str
    rank_metric: str
    has_current: bool
    has_total: bool
    current_range: Optional[list[int]]
    total_range: Optional[list[int]]
    min_world_count: int
    group: Optional[str] = None


@dataclass
class AwardConfig:
    award_id: str
    label: str
    type: str
    adapter: str
    enabled: bool
    rank_basis: str
    baseline_policy: str
    stale_after_days: Optional[int]
    kr_policy: str
    categories: list[CategoryConfig]


@dataclass
class AwardsMasterConfig:
    schema_version: str
    timezone: str
    repo_url: str
    awards: list[AwardConfig]


@dataclass
class RawStationEntry:
    raw_token: str
    callsign: str
    current_count: Optional[int]
    total_count: Optional[int]
    source_global_rank: Optional[int] = None
    data_origin: str = "auto"
    notes: Optional[str] = None


@dataclass
class OverrideRule:
    category_key: str
    callsign: str
    action: str  # "upsert" | "exclude"
    current_count: Optional[int] = None
    total_count: Optional[int] = None
    source_global_rank: Optional[int] = None
    applies_to_source_date: Optional[str] = None
    expires_at: Optional[str] = None
    notes: Optional[str] = None
    updated_by: Optional[str] = None
    updated_at: Optional[str] = None


@dataclass
class CategorySource:
    url: str
    source_published_at: Optional[str]
    source_hash: str


@dataclass
class YoyDelta:
    baseline_year: Optional[int]
    status: str  # "up" | "down" | "same" | "new" | "no_baseline"
    prev_current_count: Optional[int] = None
    prev_total_count: Optional[int] = None
    prev_kr_rank: Optional[int] = None
    prev_computed_global_rank: Optional[int] = None
    current_delta: Optional[int] = None
    total_delta: Optional[int] = None
    kr_rank_delta: Optional[int] = None
    global_rank_delta: Optional[int] = None


@dataclass
class StationRecord:
    kr_rank: int
    source_global_rank: Optional[int]
    computed_global_rank: Optional[int]
    callsign: str
    aliases: list[str]
    current_count: Optional[int]
    total_count: Optional[int]
    raw_token: str
    data_origin: str
    notes: Optional[str]
    yoy: YoyDelta


@dataclass
class CategoryData:
    key: str
    label: str
    source_kind: str
    rank_metric: str
    has_current: bool
    has_total: bool
    source: CategorySource
    total_world_stations: int
    kr_station_count: int
    records: list[StationRecord]


@dataclass
class AwardSourceSummary:
    hub_url: str
    source_published_at: Optional[str]
    source_bundle_hash: str


@dataclass
class BaselineSummary:
    year: Optional[int]
    available: bool
    source_published_at: Optional[str]
    frozen_at: Optional[str]
    origin: Optional[str]


@dataclass
class AwardLatestData:
    award_id: str
    rank_basis: str
    source: AwardSourceSummary
    data_changed_at: str
    baseline: BaselineSummary
    categories: list[CategoryData]
    schema_version: str = SCHEMA_VERSION
    tie_rule: str = "standard_competition_1224"
    content_hash: str = ""
    snapshot_at: Optional[str] = None

    def compute_content_hash(self) -> str:
        """Compute content_hash excluding timestamps and yoy blocks."""
        payload = {
            "schema_version": self.schema_version,
            "award_id": self.award_id,
            "rank_basis": self.rank_basis,
            "tie_rule": self.tie_rule,
            "categories": [
                {
                    "key": cat.key,
                    "label": cat.label,
                    "source_kind": cat.source_kind,
                    "rank_metric": cat.rank_metric,
                    "has_current": cat.has_current,
                    "has_total": cat.has_total,
                    "total_world_stations": cat.total_world_stations,
                    "kr_station_count": cat.kr_station_count,
                    "records": [
                        {
                            "kr_rank": rec.kr_rank,
                            "source_global_rank": rec.source_global_rank,
                            "computed_global_rank": rec.computed_global_rank,
                            "callsign": rec.callsign,
                            "aliases": rec.aliases,
                            "current_count": rec.current_count,
                            "total_count": rec.total_count,
                            "raw_token": rec.raw_token,
                            "data_origin": rec.data_origin,
                            "notes": rec.notes,
                        }
                        for rec in cat.records
                    ],
                }
                for cat in self.categories
            ],
        }
        return sha256_prefixed(canonical_json_dumps(payload))

    def to_dict(self, include_snapshot_at: bool = False) -> dict[str, Any]:
        if not self.content_hash:
            self.content_hash = self.compute_content_hash()
        d = asdict(self)
        if not include_snapshot_at and d.get("snapshot_at") is None:
            d.pop("snapshot_at", None)
        return d

    def to_json(self, include_snapshot_at: bool = False) -> str:
        return deterministic_json_dumps(self.to_dict(include_snapshot_at=include_snapshot_at))


@dataclass
class AnnualRecord:
    callsign: str
    current_count: Optional[int]
    total_count: Optional[int]
    kr_rank: int
    computed_global_rank: Optional[int]
    data_origin: str


@dataclass
class AnnualCategoryData:
    key: str
    source_published_at: Optional[str]
    total_world_stations: int
    records: list[AnnualRecord]


@dataclass
class AmendmentRecord:
    at: str
    by: str
    reason: str
    pr: Optional[str | int]
    changed_records: int


@dataclass
class AnnualBaseline:
    award_id: str
    year: int
    baseline_policy: str
    cutoff: str
    origin: str
    frozen_at: str
    frozen_by: str
    source_published_at: Optional[str]
    source_snapshot: Optional[str]
    categories: list[AnnualCategoryData]
    amendments: list[AmendmentRecord] = field(default_factory=list)
    schema_version: str = SCHEMA_VERSION
    content_hash: str = ""

    def compute_content_hash(self) -> str:
        payload = {
            "schema_version": self.schema_version,
            "award_id": self.award_id,
            "year": self.year,
            "baseline_policy": self.baseline_policy,
            "categories": [
                {
                    "key": cat.key,
                    "total_world_stations": cat.total_world_stations,
                    "records": [asdict(rec) for rec in cat.records],
                }
                for cat in self.categories
            ],
        }
        return sha256_prefixed(canonical_json_dumps(payload))

    def to_dict(self) -> dict[str, Any]:
        if not self.content_hash:
            self.content_hash = self.compute_content_hash()
        return asdict(self)

    def to_json(self) -> str:
        return deterministic_json_dumps(self.to_dict())


@dataclass
class TimelineYearMeta:
    source_published_at: Optional[str]
    world: dict[str, int]
    origin: Optional[str] = None


@dataclass
class TimelineEntry:
    cur: Optional[int]
    tot: Optional[int]
    kr: int
    g: Optional[int]


@dataclass
class TimelineData:
    award_id: str
    years: list[int]
    year_meta: dict[str, dict[str, Any]]
    categories: dict[str, dict[str, dict[str, Any]]]
    schema_version: str = SCHEMA_VERSION

    def compute_timeline_hash(self) -> str:
        return sha256_prefixed(canonical_json_dumps(self.to_dict()))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self) -> str:
        return deterministic_json_dumps(self.to_dict())


@dataclass
class RegistryCategoryRef:
    key: str
    label: str


@dataclass
class RegistryAwardSummary:
    award_id: str
    label: str
    type: str
    enabled: bool
    status: str
    error_message: Optional[str]
    checked_at: Optional[str]
    last_success_at: Optional[str]
    data_changed_at: Optional[str]
    source_published_at: Optional[str]
    content_hash: Optional[str]
    timeline_hash: Optional[str]
    baseline_year: Optional[int]
    annual_years: list[int]
    baseline_pending: bool
    manual_source_path: Optional[str]
    categories: list[RegistryCategoryRef]


@dataclass
class RegistryData:
    generated_at: str
    repo_url: str
    awards: list[RegistryAwardSummary]
    schema_version: str = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self) -> str:
        return deterministic_json_dumps(self.to_dict())
