"""Time-series builder (public/data/{award_id}/timeline.json, Section 3.5)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Optional

from scrapers.core.baseline import list_available_annual_years, load_annual_baseline
from scrapers.core.callsign import AliasResolver, normalize_callsign
from scrapers.core.models import AwardConfig, TimelineData
from scrapers.core.override import OptOutEntry
from scrapers.core.storage import atomic_write_text


def build_timeline(
    award_cfg: AwardConfig,
    annual_dir: Path | str,
    latest_path: Path | str,
    alias_resolver: AliasResolver,
    optouts: Iterable[OptOutEntry] = (),
) -> TimelineData:
    """Build TimelineData from all confirmed annual/*.json files and latest.json."""
    award_id = award_cfg.award_id
    a_dir = Path(annual_dir)
    l_path = Path(latest_path)

    # Bidirectional opt-out set
    blocked_calls: set[str] = set()
    for opt in optouts:
        if opt.scope in ("all", award_id.lower()):
            blocked_calls.update(alias_resolver.get_equivalence_group(opt.callsign))

    years = list_available_annual_years(a_dir)
    year_meta: dict[str, dict] = {}
    categories: dict[str, dict[str, dict]] = {}

    def _ensure_station(cat_key: str, canonical_call: str, pub_aliases: list[str]) -> dict:
        cat_dict = categories.setdefault(cat_key, {})
        if canonical_call not in cat_dict:
            cat_dict[canonical_call] = {"aliases": list(pub_aliases)}
        else:
            # Merge any newly discovered public aliases
            existing_aliases = set(cat_dict[canonical_call]["aliases"])
            existing_aliases.update(pub_aliases)
            cat_dict[canonical_call]["aliases"] = sorted(existing_aliases)
        return cat_dict[canonical_call]

    # 1. Load each confirmed annual baseline
    for y in years:
        baseline = load_annual_baseline(a_dir / f"{y}.json")
        world_counts: dict[str, int] = {}
        for cat in baseline.categories:
            world_counts[cat.key] = cat.total_world_stations
            for rec in cat.records:
                norm_c = normalize_callsign(rec.callsign)
                canonical, pub_aliases = alias_resolver.resolve(norm_c)
                if norm_c in blocked_calls or canonical in blocked_calls:
                    # Opted-out: hidden from timeline, original kr_rank of other records preserved
                    continue
                st_entry = _ensure_station(cat.key, canonical, pub_aliases)
                st_entry[str(y)] = {
                    "cur": rec.current_count,
                    "tot": rec.total_count,
                    "kr": rec.kr_rank,
                    "g": rec.computed_global_rank,
                }
        year_meta[str(y)] = {
            "origin": baseline.origin,
            "source_published_at": baseline.source_published_at,
            "world": world_counts,
        }

    # 2. Load latest.json if available
    if l_path.exists():
        latest_raw = json.loads(l_path.read_text(encoding="utf-8"))
        latest_world: dict[str, int] = {}
        for cat in latest_raw.get("categories", []):
            cat_key = cat["key"]
            latest_world[cat_key] = cat["total_world_stations"]
            for rec in cat.get("records", []):
                norm_c = normalize_callsign(rec["callsign"])
                canonical, pub_aliases = alias_resolver.resolve(norm_c)
                if norm_c in blocked_calls or canonical in blocked_calls:
                    continue
                rec_aliases = sorted(set(pub_aliases) | set(rec.get("aliases", [])))
                st_entry = _ensure_station(cat_key, canonical, rec_aliases)
                st_entry["latest"] = {
                    "cur": rec.get("current_count"),
                    "tot": rec.get("total_count"),
                    "kr": rec["kr_rank"],
                    "g": rec.get("computed_global_rank"),
                }
        year_meta["latest"] = {
            "source_published_at": (latest_raw.get("source") or {}).get("source_published_at"),
            "world": latest_world,
        }

    # 3. Ensure any station present in annual baselines but missing in latest has "latest": None
    if "latest" in year_meta:
        for cat_dict in categories.values():
            for st_entry in cat_dict.values():
                if "latest" not in st_entry:
                    st_entry["latest"] = None

    return TimelineData(
        award_id=award_id,
        years=years,
        year_meta=year_meta,
        categories=categories,
    )


def save_timeline(
    timeline: TimelineData,
    timeline_path: Path | str,
) -> str:
    """Atomically write timeline.json and return its timeline_hash."""
    atomic_write_text(timeline_path, timeline.to_json())
    return timeline.compute_timeline_hash()
