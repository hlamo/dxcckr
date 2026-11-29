"""Annual baseline loading, comparison-year selection, freezing, and backfill (Section 1.2)."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from scrapers.core.callsign import normalize_callsign, read_utf8_bom_csv
from scrapers.core.models import (
    AmendmentRecord,
    AnnualBaseline,
    AnnualCategoryData,
    AnnualRecord,
    AwardConfig,
    BaselineSummary,
)
from scrapers.core.ranking import _assign_1224_ranks

KST = timezone(timedelta(hours=9))


class BaselineImmutableError(ValueError):
    """Raised on B6 violations (post-grace modification or missing backfill reason)."""


def _atomic_write_json(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.name}.tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, target)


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


def is_within_grace_period(year: int, now_utc: Optional[datetime] = None) -> bool:
    """Return True if now_utc (in KST) is on or before {year+1}-01-31 23:59:59+09:00."""
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)
    now_kst = now_utc.astimezone(KST)
    grace_end = datetime(year + 1, 1, 31, 23, 59, 59, tzinfo=KST)
    return now_kst <= grace_end


def _parse_iso_utc(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def freeze_annual_baseline(
    award_cfg: AwardConfig,
    year: int,
    history_dir: Path | str,
    annual_dir: Path | str,
    frozen_by: str = "github:actions",
    now_utc: Optional[datetime] = None,
    dry_run: bool = False,
) -> tuple[Optional[AnnualBaseline], str]:
    """Freeze annual baseline for `year` from history snapshots.

    Returns (AnnualBaseline | None, status_msg):
      status_msg in ('created', 'unchanged', 'pending', 'dry_run')
    """
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)
    h_dir = Path(history_dir)
    a_dir = Path(annual_dir)
    target_path = a_dir / f"{year}.json"

    cutoff_kst = datetime(year, 12, 31, 23, 59, 59, tzinfo=KST)
    cutoff_iso = cutoff_kst.isoformat()

    if not h_dir.exists():
        return None, "pending"

    candidates: list[tuple[datetime, Path, dict]] = []
    for p in h_dir.glob("*.json"):
        raw = json.loads(p.read_text(encoding="utf-8"))
        snap_str = raw.get("snapshot_at") or raw.get("data_changed_at")
        if not snap_str:
            continue
        dt_utc = _parse_iso_utc(snap_str)
        dt_kst = dt_utc.astimezone(KST)

        if award_cfg.baseline_policy == "source_edition_year":
            pub = (raw.get("source") or {}).get("source_published_at") or ""
            if pub.startswith(f"{year}-"):
                candidates.append((dt_utc, p, raw))
        else:
            if dt_kst <= cutoff_kst:
                candidates.append((dt_utc, p, raw))

    if not candidates:
        return None, "pending"

    candidates.sort(key=lambda item: item[0])
    _, chosen_path, chosen_raw = candidates[-1]

    categories: list[AnnualCategoryData] = []
    for cat in chosen_raw.get("categories", []):
        cat_pub = (cat.get("source") or {}).get("source_published_at")
        records = [
            AnnualRecord(
                callsign=r["callsign"],
                current_count=r.get("current_count"),
                total_count=r.get("total_count"),
                kr_rank=r["kr_rank"],
                computed_global_rank=r.get("computed_global_rank"),
                data_origin=r["data_origin"],
            )
            for r in cat.get("records", [])
        ]
        categories.append(
            AnnualCategoryData(
                key=cat["key"],
                source_published_at=cat_pub,
                total_world_stations=cat["total_world_stations"],
                records=records,
            )
        )

    new_baseline = AnnualBaseline(
        award_id=award_cfg.award_id,
        year=year,
        baseline_policy=award_cfg.baseline_policy,
        cutoff=cutoff_iso,
        origin="auto_freeze",
        frozen_at=now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        frozen_by=frozen_by,
        source_published_at=(chosen_raw.get("source") or {}).get("source_published_at"),
        source_snapshot=chosen_path.name,
        categories=categories,
        amendments=[],
    )
    new_baseline.content_hash = new_baseline.compute_content_hash()

    if target_path.exists():
        existing = load_annual_baseline(target_path)
        if existing.compute_content_hash() == new_baseline.content_hash:
            return existing, "unchanged"
        if not is_within_grace_period(year, now_utc=now_utc):
            raise BaselineImmutableError(
                f"[B6] {award_cfg.award_id}/{year}: 유예 기간(익년 1월 31일)이 지나 기준선을 직접 변경할 수 없습니다. "
                "manual_inputs/annual_backfill/ 백필 PR을 사용해 주세요."
            )

    if dry_run:
        return new_baseline, "dry_run"

    _atomic_write_json(target_path, new_baseline.to_json())
    return new_baseline, "created"


def backfill_annual_baseline(
    award_cfg: AwardConfig,
    year: int,
    csv_path: Path | str,
    annual_dir: Path | str,
    meta_path: Optional[Path | str] = None,
    world_overrides: Optional[dict[str, int]] = None,
    reason: Optional[str] = None,
    frozen_by: str = "github:admin",
    now_utc: Optional[datetime] = None,
    pr: Optional[str | int] = None,
    dry_run: bool = False,
) -> AnnualBaseline:
    """Create or amend an AnnualBaseline from manual_inputs/annual_backfill/{award}/{YYYY}.csv."""
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)
    now_iso = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    csv_p = Path(csv_path)
    meta_p = Path(meta_path) if meta_path else csv_p.with_suffix(".meta.json")

    world_map: dict[str, int] = {}
    meta_reason: Optional[str] = None
    if meta_p.exists():
        meta_raw = json.loads(meta_p.read_text(encoding="utf-8"))
        world_map.update({k: int(v) for k, v in (meta_raw.get("world") or {}).items()})
        meta_reason = (meta_raw.get("reason") or "").strip() or None

    if world_overrides:
        world_map.update(world_overrides)
    effective_reason = (reason or meta_reason or "").strip() or None

    a_dir = Path(annual_dir)
    target_path = a_dir / f"{year}.json"

    existing: Optional[AnnualBaseline] = None
    if target_path.exists():
        existing = load_annual_baseline(target_path)
        if not effective_reason:
            raise BaselineImmutableError(
                f"[B6] {award_cfg.award_id}/{year}: 이미 확정된 기준선을 정정하려면 reason이 필수입니다."
            )

    rows = read_utf8_bom_csv(csv_p)
    cat_cfg_map = {c.key: c for c in award_cfg.categories}
    by_cat: dict[str, list[dict]] = {}
    all_pub_dates: list[str] = []

    for _, row in rows:
        cat_key = (row.get("category_key") or "").strip()
        if cat_key not in cat_cfg_map:
            continue
        pub_d = (row.get("source_published_at") or "").strip()
        if pub_d:
            all_pub_dates.append(pub_d)
        by_cat.setdefault(cat_key, []).append(row)

    categories: list[AnnualCategoryData] = []
    total_changed = 0
    for cat_key, cat_rows in by_cat.items():
        cfg = cat_cfg_map[cat_key]
        parsed_items: list[tuple[str, Optional[int], Optional[int], Optional[int], int]] = []
        cat_dates: list[str] = []

        for r in cat_rows:
            call = normalize_callsign(r["callsign"])
            cur = int(r["current_count"]) if (r.get("current_count") or "").strip() else None
            tot = int(r["total_count"]) if (r.get("total_count") or "").strip() else None
            sgr = int(r["source_global_rank"]) if (r.get("source_global_rank") or "").strip() else None
            pub_d = (r.get("source_published_at") or "").strip()
            if pub_d:
                cat_dates.append(pub_d)
            primary = (cur if cfg.rank_metric == "current" else tot) or -1
            parsed_items.append((call, cur, tot, sgr, primary))

        # Sort descending by primary metric, then callsign asc
        parsed_items.sort(key=lambda x: (-x[4], x[0]))
        ranks = _assign_1224_ranks([x[4] for x in parsed_items])

        records = [
            AnnualRecord(
                callsign=item[0],
                current_count=item[1],
                total_count=item[2],
                kr_rank=kr_r,
                computed_global_rank=item[3],
                data_origin="manual_backfill",
            )
            for item, kr_r in zip(parsed_items, ranks)
        ]
        total_changed += len(records)
        categories.append(
            AnnualCategoryData(
                key=cat_key,
                source_published_at=max(cat_dates) if cat_dates else None,
                total_world_stations=world_map.get(cat_key, len(records)),
                records=records,
            )
        )

    amendments = list(existing.amendments) if existing else []
    if existing:
        amendments.append(
            AmendmentRecord(
                at=now_iso,
                by=frozen_by,
                reason=effective_reason or "정정 백필",
                pr=pr,
                changed_records=total_changed,
            )
        )

    baseline = AnnualBaseline(
        award_id=award_cfg.award_id,
        year=year,
        baseline_policy=award_cfg.baseline_policy,
        cutoff=f"{year}-12-31T23:59:59+09:00",
        origin="manual_backfill",
        frozen_at=now_iso,
        frozen_by=frozen_by,
        source_published_at=max(all_pub_dates) if all_pub_dates else None,
        source_snapshot=None,
        categories=categories,
        amendments=amendments,
    )
    baseline.content_hash = baseline.compute_content_hash()

    if not dry_run:
        _atomic_write_json(target_path, baseline.to_json())
    return baseline
