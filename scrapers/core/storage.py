"""Atomic file storage, history snapshot management, safe 400-day cleanup, and registry updates."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from scrapers.core.baseline import KST, list_available_annual_years
from scrapers.core.models import (
    AwardConfig,
    AwardLatestData,
    AwardsMasterConfig,
    RegistryAwardSummary,
    RegistryCategoryRef,
    RegistryData,
    deterministic_json_dumps,
)


def atomic_write_text(path: Path | str, content: str) -> None:
    """Write text to a temporary file and atomically replace target via os.replace()."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(f"{target.name}.tmp")
    tmp_path.write_text(content, encoding="utf-8")
    os.replace(tmp_path, target)


def load_existing_latest(path: Path | str) -> Optional[dict]:
    p = Path(path)
    if not p.exists():
        return None
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def save_latest_and_history(
    latest_data: AwardLatestData,
    public_data_dir: Path | str,
    data_store_dir: Path | str,
    now_utc: Optional[datetime] = None,
) -> tuple[bool, list[Path]]:
    """Save public/data/{award}/latest.json and create history snapshot if content_hash changed.

    Returns (content_changed, list_of_written_files).
    """
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)
    now_iso = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    today_kst_str = now_utc.astimezone(KST).strftime("%Y-%m-%d")

    award_id = latest_data.award_id
    latest_path = Path(public_data_dir) / award_id / "latest.json"
    history_dir = Path(data_store_dir) / award_id / "history"

    new_hash = latest_data.compute_content_hash()
    latest_data.content_hash = new_hash

    prev_raw = load_existing_latest(latest_path)
    prev_hash = prev_raw.get("content_hash") if prev_raw else None
    content_changed = prev_hash != new_hash

    written: list[Path] = []
    if content_changed:
        latest_data.data_changed_at = now_iso
        latest_data.snapshot_at = now_iso
        hash8 = new_hash.split(":")[-1][:8]
        hist_path = history_dir / f"{today_kst_str}_{hash8}.json"
        atomic_write_text(hist_path, latest_data.to_json(include_snapshot_at=True))
        written.append(hist_path)
        latest_data.snapshot_at = None
    elif prev_raw:
        latest_data.data_changed_at = prev_raw.get("data_changed_at", now_iso)

    atomic_write_text(latest_path, latest_data.to_json(include_snapshot_at=False))
    written.append(latest_path)
    return content_changed, written


def _parse_iso_utc(ts: str) -> Optional[datetime]:
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def cleanup_old_history(
    history_dir: Path | str,
    annual_dir: Path | str,
    now_utc: Optional[datetime] = None,
    retention_days: int = 400,
) -> list[Path]:
    """Remove history snapshots older than retention_days, while protecting:
    1. The single latest snapshot for the award.
    2. The last snapshot of any KST year that does not yet have a confirmed annual/{YYYY}.json.
    """
    h_dir = Path(history_dir)
    if not h_dir.exists():
        return []
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)

    confirmed_years = set(list_available_annual_years(annual_dir))
    cutoff_utc = now_utc - timedelta(days=retention_days)

    snapshots: list[tuple[datetime, int, Path]] = []
    for p in h_dir.glob("*.json"):
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            snap_str = raw.get("snapshot_at") or raw.get("data_changed_at")
            dt = _parse_iso_utc(snap_str) if snap_str else None
        except Exception:
            dt = None
        if dt is None:
            dt = datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc)
        kst_year = dt.astimezone(KST).year
        snapshots.append((dt, kst_year, p))

    if not snapshots:
        return []

    snapshots.sort(key=lambda x: x[0])
    protected: set[Path] = {snapshots[-1][2]}  # Protect the single latest snapshot

    # Protect the last snapshot of each unconfirmed KST year
    last_by_year: dict[int, Path] = {}
    for _, kst_year, p in snapshots:
        last_by_year[kst_year] = p
    for y, p in last_by_year.items():
        if y not in confirmed_years:
            protected.add(p)

    deleted: list[Path] = []
    for dt, _, p in snapshots:
        if p in protected:
            continue
        if dt < cutoff_utc:
            p.unlink()
            deleted.append(p)
    return deleted


def check_stale_status(
    last_success_at: Optional[str],
    stale_after_days: Optional[int],
    now_utc: Optional[datetime] = None,
) -> bool:
    if stale_after_days is None or not last_success_at:
        return False
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)
    dt = _parse_iso_utc(last_success_at)
    if dt is None:
        return False
    return (now_utc - dt) > timedelta(days=stale_after_days)


def update_registry_entry(
    registry_path: Path | str,
    master_cfg: AwardsMasterConfig,
    award_cfg: AwardConfig,
    status: str,
    checked_at: str,
    error_message: Optional[str] = None,
    last_success_at: Optional[str] = None,
    data_changed_at: Optional[str] = None,
    source_published_at: Optional[str] = None,
    content_hash: Optional[str] = None,
    timeline_hash: Optional[str] = None,
    baseline_year: Optional[int] = None,
    annual_years: Optional[list[int]] = None,
    baseline_pending: bool = False,
) -> Path:
    """Atomically update a single award entry in public/registry.json."""
    r_path = Path(registry_path)
    existing_awards: dict[str, dict] = {}
    if r_path.exists():
        raw_reg = json.loads(r_path.read_text(encoding="utf-8"))
        for a in raw_reg.get("awards", []):
            existing_awards[a["award_id"]] = a

    prev = existing_awards.get(award_cfg.award_id, {})
    manual_src = (
        f"manual_inputs/awards/{award_cfg.award_id}/records.csv"
        if award_cfg.type == "manual"
        else None
    )

    entry = RegistryAwardSummary(
        award_id=award_cfg.award_id,
        label=award_cfg.label,
        type=award_cfg.type,
        enabled=award_cfg.enabled,
        status=status,
        error_message=error_message,
        checked_at=checked_at,
        last_success_at=last_success_at if last_success_at is not None else prev.get("last_success_at"),
        data_changed_at=data_changed_at if data_changed_at is not None else prev.get("data_changed_at"),
        source_published_at=source_published_at if source_published_at is not None else prev.get("source_published_at"),
        content_hash=content_hash if content_hash is not None else prev.get("content_hash"),
        timeline_hash=timeline_hash if timeline_hash is not None else prev.get("timeline_hash"),
        baseline_year=baseline_year if baseline_year is not None else prev.get("baseline_year"),
        annual_years=annual_years if annual_years is not None else prev.get("annual_years", []),
        baseline_pending=baseline_pending,
        manual_source_path=manual_src,
        categories=[RegistryCategoryRef(key=c.key, label=c.label) for c in award_cfg.categories],
    )
    existing_awards[award_cfg.award_id] = entry.__dict__ if False else json.loads(
        deterministic_json_dumps(
            {
                "award_id": entry.award_id,
                "label": entry.label,
                "type": entry.type,
                "enabled": entry.enabled,
                "status": entry.status,
                "error_message": entry.error_message,
                "checked_at": entry.checked_at,
                "last_success_at": entry.last_success_at,
                "data_changed_at": entry.data_changed_at,
                "source_published_at": entry.source_published_at,
                "content_hash": entry.content_hash,
                "timeline_hash": entry.timeline_hash,
                "baseline_year": entry.baseline_year,
                "annual_years": entry.annual_years,
                "baseline_pending": entry.baseline_pending,
                "manual_source_path": entry.manual_source_path,
                "categories": [{"key": c.key, "label": c.label} for c in entry.categories],
            }
        )
    )

    ordered_awards = [
        existing_awards[a.award_id]
        for a in master_cfg.awards
        if a.award_id in existing_awards
    ]

    reg = {
        "schema_version": master_cfg.schema_version,
        "generated_at": checked_at,
        "repo_url": master_cfg.repo_url,
        "awards": ordered_awards,
    }
    atomic_write_text(r_path, deterministic_json_dumps(reg))
    return r_path
