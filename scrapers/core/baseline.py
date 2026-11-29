"""Annual baseline loading and comparison-year selection (Section 1.2)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from scrapers.core.models import (
    AmendmentRecord,
    AnnualBaseline,
    AnnualCategoryData,
    AnnualRecord,
    BaselineSummary,
)

KST = timezone(timedelta(hours=9))


def load_annual_baseline(path: Path | str) -> AnnualBaseline:
    """Load an AnnualBaseline from a JSON file."""
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    categories = [
        AnnualCategoryData(
            key=cat["key"],
            source_published_at=cat.get("source_published_at"),
            total_world_stations=cat["total_world_stations"],
            records=[
                AnnualRecord(
                    callsign=r["callsign"],
                    current_count=r.get("current_count"),
                    total_count=r.get("total_count"),
                    kr_rank=r["kr_rank"],
                    computed_global_rank=r.get("computed_global_rank"),
                    data_origin=r["data_origin"],
                )
                for r in cat.get("records", [])
            ],
        )
        for cat in raw.get("categories", [])
    ]

    amendments = [
        AmendmentRecord(
            at=am["at"],
            by=am["by"],
            reason=am["reason"],
            pr=am.get("pr"),
            changed_records=am["changed_records"],
        )
        for am in raw.get("amendments", [])
    ]

    return AnnualBaseline(
        schema_version=raw["schema_version"],
        award_id=raw["award_id"],
        year=raw["year"],
        baseline_policy=raw["baseline_policy"],
        cutoff=raw["cutoff"],
        origin=raw["origin"],
        frozen_at=raw["frozen_at"],
        frozen_by=raw["frozen_by"],
        source_published_at=raw.get("source_published_at"),
        source_snapshot=raw.get("source_snapshot"),
        content_hash=raw.get("content_hash", ""),
        categories=categories,
        amendments=amendments,
    )


def list_available_annual_years(annual_dir: Path | str) -> list[int]:
    """Return sorted list of confirmed annual baseline years in annual_dir."""
    p = Path(annual_dir)
    if not p.exists():
        return []
    years: list[int] = []
    for f in p.glob("*.json"):
        if f.stem.isdigit() and len(f.stem) == 4:
            years.append(int(f.stem))
    return sorted(years)


def select_comparison_baseline(
    annual_dir: Path | str,
    now_utc: Optional[datetime] = None,
) -> Optional[AnnualBaseline]:
    """Select the most recent confirmed baseline year strictly less than current KST year."""
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)
    current_kst_year = now_utc.astimezone(KST).year

    years = list_available_annual_years(annual_dir)
    candidates = [y for y in years if y < current_kst_year]
    if not candidates:
        return None
    target_year = max(candidates)
    return load_annual_baseline(Path(annual_dir) / f"{target_year}.json")


def make_baseline_summary(baseline: Optional[AnnualBaseline]) -> BaselineSummary:
    if baseline is None:
        return BaselineSummary(
            year=None,
            available=False,
            source_published_at=None,
            frozen_at=None,
            origin=None,
        )
    return BaselineSummary(
        year=baseline.year,
        available=True,
        source_published_at=baseline.source_published_at,
        frozen_at=baseline.frozen_at,
        origin=baseline.origin,
    )
