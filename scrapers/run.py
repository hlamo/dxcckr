"""Main pipeline CLI entrypoint: python -m scrapers.run --award <id|all> [--dry-run] [--force]."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from scrapers.adapters.base import BaseAdapter
from scrapers.adapters.dxcc import DXCC_HUB_URL, DxccAdapter, check_cross_file_totals
from scrapers.adapters.iota import IOTA_PERFORMANCE_URL, IotaAdapter
from scrapers.adapters.manual_csv import ManualCsvAdapter
from scrapers.adapters.vucc import VUCC_HUB_URL, VuccAdapter
from scrapers.core.baseline import (
    list_available_annual_years,
    make_baseline_summary,
    select_comparison_baseline,
)
from scrapers.core.callsign import AliasResolver
from scrapers.core.config import load_awards_config, validate_against_schema
from scrapers.core.models import (
    AwardConfig,
    AwardLatestData,
    AwardSourceSummary,
    AwardsMasterConfig,
    CategoryData,
    CategorySource,
    RawStationEntry,
    compute_source_bundle_hash,
)
from scrapers.core.override import load_optouts_csv, load_overrides_csv, merge_global_entries
from scrapers.core.ranking import rank_category
from scrapers.core.storage import (
    check_stale_status,
    cleanup_old_history,
    load_existing_latest,
    save_latest_and_history,
    update_registry_entry,
)
from scrapers.core.timeline import build_timeline, save_timeline
from scrapers.core.validator import validate_award_latest
from scrapers.core.yoy import apply_yoy


def get_adapter(
    award_cfg: AwardConfig,
    manual_inputs_dir: Path,
) -> BaseAdapter:
    if award_cfg.adapter == "dxcc":
        return DxccAdapter(award_cfg)
    if award_cfg.adapter == "vucc":
        return VuccAdapter(award_cfg)
    if award_cfg.adapter == "iota":
        return IotaAdapter(award_cfg)
    if award_cfg.adapter == "manual_csv":
        return ManualCsvAdapter(award_cfg, manual_inputs_dir=manual_inputs_dir)
    raise ValueError(f"Unknown adapter '{award_cfg.adapter}' for award '{award_cfg.award_id}'")


def _hub_url_for_award(award_cfg: AwardConfig) -> str:
    if award_cfg.adapter == "dxcc":
        return DXCC_HUB_URL
    if award_cfg.adapter == "vucc":
        return VUCC_HUB_URL
    if award_cfg.adapter == "iota":
        return IOTA_PERFORMANCE_URL
    return ""


def _dict_to_prev_latest(raw: dict) -> AwardLatestData:
    """Minimal conversion of existing latest.json dict for B4/B5 comparison."""
    cats = [
        CategoryData(
            key=c["key"],
            label=c["label"],
            source_kind=c["source_kind"],
            rank_metric=c["rank_metric"],
            has_current=c["has_current"],
            has_total=c["has_total"],
            source=CategorySource(
                url=c["source"]["url"],
                source_published_at=c["source"].get("source_published_at"),
                source_hash=c["source"]["source_hash"],
            ),
            total_world_stations=c["total_world_stations"],
            kr_station_count=c["kr_station_count"],
            records=[],
        )
        for c in raw.get("categories", [])
    ]
    return AwardLatestData(
        award_id=raw["award_id"],
        rank_basis=raw["rank_basis"],
        source=AwardSourceSummary(
            hub_url=raw["source"]["hub_url"],
            source_published_at=raw["source"].get("source_published_at"),
            source_bundle_hash=raw["source"]["source_bundle_hash"],
        ),
        data_changed_at=raw["data_changed_at"],
        baseline=make_baseline_summary(None),
        categories=cats,
        content_hash=raw.get("content_hash", ""),
    )


def run_award_pipeline(
    master_cfg: AwardsMasterConfig,
    award_cfg: AwardConfig,
    base_dir: Path = Path("."),
    dry_run: bool = False,
    force: bool = False,
    now_utc: Optional[datetime] = None,
) -> tuple[bool, list[Path], list[str]]:
    """Run the full 7-stage pipeline for a single award.

    Returns (success, written_files, messages).
    """
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)
    now_iso = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    manual_dir = base_dir / "manual_inputs"
    data_store_dir = base_dir / "data_store"
    public_dir = base_dir / "public"
    public_data_dir = public_dir / "data"
    registry_path = public_dir / "registry.json"
    tmp_dir = base_dir / "tmp"

    award_id = award_cfg.award_id
    annual_dir = data_store_dir / award_id / "annual"
    history_dir = data_store_dir / award_id / "history"
    latest_path = public_data_dir / award_id / "latest.json"
    timeline_path = public_data_dir / award_id / "timeline.json"

    messages: list[str] = []
    written_files: list[Path] = []

    try:
        alias_resolver = AliasResolver.from_csv(manual_dir / "callsign_aliases.csv")
        optouts = load_optouts_csv(manual_dir / "optout.csv")
        overrides = load_overrides_csv(manual_dir / "overrides" / f"{award_id}.csv")
        baseline = select_comparison_baseline(annual_dir, now_utc=now_utc)
        baseline_summary = make_baseline_summary(baseline)

        adapter = get_adapter(award_cfg, manual_inputs_dir=manual_dir)
        discovered = adapter.discover()
        fetched_list = adapter.fetch(discovered, tmp_dir=tmp_dir)
        fetched_by_cat = {f.category_key: f for f in fetched_list}

        categories_data: list[CategoryData] = []
        bundle_pairs: list[tuple[str, str]] = []
        pub_dates: list[str] = []
        raw_by_cat: dict[str, list[RawStationEntry]] = {}

        for cat_cfg in award_cfg.categories:
            fetched = fetched_by_cat.get(cat_cfg.key)
            if fetched is None:
                continue

            raw_entries, parse_warnings = adapter.parse_global(fetched, cat_cfg)
            raw_by_cat[cat_cfg.key] = raw_entries
            messages.extend(parse_warnings)

            merge_res = merge_global_entries(
                raw_entries=raw_entries,
                award_id=award_id,
                category_key=cat_cfg.key,
                rank_metric=cat_cfg.rank_metric,
                source_published_at=fetched.source_published_at,
                alias_resolver=alias_resolver,
                optouts=optouts,
                overrides=overrides,
            )
            messages.extend(merge_res.warnings)

            ranked = rank_category(
                entries=merge_res.entries,
                rank_metric=cat_cfg.rank_metric,
                rank_basis=award_cfg.rank_basis,
            )
            apply_yoy(
                records=ranked.records,
                category_key=cat_cfg.key,
                rank_metric=cat_cfg.rank_metric,
                baseline=baseline,
            )

            bundle_pairs.append((cat_cfg.key, fetched.source_hash))
            if fetched.source_published_at:
                pub_dates.append(fetched.source_published_at)

            categories_data.append(
                CategoryData(
                    key=cat_cfg.key,
                    label=cat_cfg.label,
                    source_kind=cat_cfg.source_kind,
                    rank_metric=cat_cfg.rank_metric,
                    has_current=cat_cfg.has_current,
                    has_total=cat_cfg.has_total,
                    source=CategorySource(
                        url=fetched.url,
                        source_published_at=fetched.source_published_at,
                        source_hash=fetched.source_hash,
                    ),
                    total_world_stations=ranked.total_world_stations,
                    kr_station_count=ranked.kr_station_count,
                    records=ranked.records,
                )
            )

        # DXCC cross-file total check (W3)
        if award_id == "dxcc" and "mixed_hr" in raw_by_cat and "mixed" in raw_by_cat:
            messages.extend(check_cross_file_totals(raw_by_cat["mixed_hr"], raw_by_cat["mixed"], "mixed"))

        max_pub_date = max(pub_dates) if pub_dates else None
        bundle_hash = compute_source_bundle_hash(bundle_pairs)
        latest_data = AwardLatestData(
            award_id=award_id,
            rank_basis=award_cfg.rank_basis,
            source=AwardSourceSummary(
                hub_url=_hub_url_for_award(award_cfg),
                source_published_at=max_pub_date,
                source_bundle_hash=bundle_hash,
            ),
            data_changed_at=now_iso,
            baseline=baseline_summary,
            categories=categories_data,
        )
        latest_data.content_hash = latest_data.compute_content_hash()

        prev_raw = load_existing_latest(latest_path)
        prev_latest = _dict_to_prev_latest(prev_raw) if prev_raw else None

        val_res = validate_award_latest(
            new_data=latest_data,
            award_cfg=award_cfg,
            prev_data=prev_latest,
            force=force,
            extra_warnings=messages,
        )
        messages = val_res.warnings

        if not val_res.passed:
            messages.extend(val_res.blocking_errors)
            if not dry_run:
                update_registry_entry(
                    registry_path=registry_path,
                    master_cfg=master_cfg,
                    award_cfg=award_cfg,
                    status="error",
                    checked_at=now_iso,
                    error_message="; ".join(val_res.blocking_errors),
                )
                written_files.append(registry_path)
            return False, written_files, messages

        validate_against_schema(latest_data.to_dict(), "latest")

        if dry_run:
            messages.append(f"[DRY-RUN] {award_id}: 검증 통과 (content_hash={latest_data.content_hash})")
            return True, [], messages

        _, saved_paths = save_latest_and_history(
            latest_data=latest_data,
            public_data_dir=public_data_dir,
            data_store_dir=data_store_dir,
            now_utc=now_utc,
        )
        written_files.extend(saved_paths)

        cleanup_old_history(history_dir, annual_dir, now_utc=now_utc)

        timeline = build_timeline(
            award_cfg=award_cfg,
            annual_dir=annual_dir,
            latest_path=latest_path,
            alias_resolver=alias_resolver,
            optouts=optouts,
        )
        timeline_hash = save_timeline(timeline, timeline_path)
        written_files.append(timeline_path)

        is_stale = check_stale_status(now_iso, award_cfg.stale_after_days, now_utc=now_utc)
        annual_years = list_available_annual_years(annual_dir)
        reg_path = update_registry_entry(
            registry_path=registry_path,
            master_cfg=master_cfg,
            award_cfg=award_cfg,
            status="stale" if is_stale else "ok",
            checked_at=now_iso,
            error_message=None,
            last_success_at=now_iso,
            data_changed_at=latest_data.data_changed_at,
            source_published_at=max_pub_date,
            content_hash=latest_data.content_hash,
            timeline_hash=timeline_hash,
            baseline_year=baseline.year if baseline else None,
            annual_years=annual_years,
            baseline_pending=False,
        )
        written_files.append(reg_path)
        return True, written_files, messages

    except Exception as exc:
        err_msg = f"{type(exc).__name__}: {exc}"
        messages.append(err_msg)
        if not dry_run:
            update_registry_entry(
                registry_path=registry_path,
                master_cfg=master_cfg,
                award_cfg=award_cfg,
                status="error",
                checked_at=now_iso,
                error_message=err_msg,
            )
            written_files.append(registry_path)
        return False, written_files, messages


def main(argv: Optional[list[str]] = None) -> int:
    cfg = load_awards_config()
    award_choices = [a.award_id for a in cfg.awards] + ["all"]

    parser = argparse.ArgumentParser(description="AwardRankWeb pipeline runner")
    parser.add_argument("--award", required=True, choices=award_choices, help="Award ID or 'all'")
    parser.add_argument("--dry-run", action="store_true", help="Validate without writing output files")
    parser.add_argument("--force", action="store_true", help="Bypass B4/B5 soft-blocking checks")
    args = parser.parse_args(argv)

    targets = (
        [a for a in cfg.awards if a.enabled]
        if args.award == "all"
        else [a for a in cfg.awards if a.award_id == args.award]
    )

    overall_ok = True
    all_written: list[Path] = []
    for award_cfg in targets:
        ok, written, msgs = run_award_pipeline(
            master_cfg=cfg,
            award_cfg=award_cfg,
            dry_run=args.dry_run,
            force=args.force,
        )
        all_written.extend(written)
        for m in msgs:
            print(f"[{award_cfg.award_id}] {m}")
        if not ok:
            overall_ok = False

    if all_written:
        print("Written files:")
        for p in sorted(set(all_written)):
            print(f"  {p.as_posix()}")

    return 0 if overall_ok else 1


if __name__ == "__main__":
    sys.exit(main())
