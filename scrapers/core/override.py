"""Opt-out filtering, alias merging, and override rule application (Global-First)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Iterable, Optional

from scrapers.core.callsign import (
    AliasResolver,
    normalize_callsign,
    read_utf8_bom_csv,
)
from scrapers.core.models import OverrideRule, RawStationEntry

KST = timezone(timedelta(hours=9))


@dataclass(frozen=True)
class OptOutEntry:
    callsign: str
    scope: str  # "all" or award_id
    requested_at: str = ""
    note: str = ""


@dataclass
class MergedStationEntry:
    callsign: str
    aliases: list[str]
    current_count: Optional[int]
    total_count: Optional[int]
    source_global_rank: Optional[int]
    raw_token: str
    data_origin: str
    notes: Optional[str]


@dataclass
class MergeResult:
    entries: list[MergedStationEntry]
    warnings: list[str]
    stale_rules: list[str]


def load_optouts_csv(path: Path | str) -> list[OptOutEntry]:
    p = Path(path)
    if not p.exists():
        return []
    rows = read_utf8_bom_csv(p)
    result: list[OptOutEntry] = []
    for _, row in rows:
        cs = (row.get("callsign") or "").strip()
        if not cs:
            continue
        result.append(
            OptOutEntry(
                callsign=cs,
                scope=(row.get("scope") or "all").strip().lower(),
                requested_at=(row.get("requested_at") or "").strip(),
                note=(row.get("note") or "").strip(),
            )
        )
    return result


def load_overrides_csv(path: Path | str) -> list[OverrideRule]:
    p = Path(path)
    if not p.exists():
        return []
    rows = read_utf8_bom_csv(p)
    rules: list[OverrideRule] = []
    for _, row in rows:
        cat = (row.get("category_key") or "").strip()
        cs = (row.get("callsign") or "").strip()
        act = (row.get("action") or "").strip().lower()
        if not cat or not cs or not act:
            continue
        cur_s = (row.get("current_count") or "").strip()
        tot_s = (row.get("total_count") or "").strip()
        sgr_s = (row.get("source_global_rank") or "").strip()
        rules.append(
            OverrideRule(
                category_key=cat,
                callsign=cs,
                action=act,
                current_count=int(cur_s) if cur_s else None,
                total_count=int(tot_s) if tot_s else None,
                source_global_rank=int(sgr_s) if sgr_s else None,
                applies_to_source_date=(row.get("applies_to_source_date") or "").strip() or None,
                expires_at=(row.get("expires_at") or "").strip() or None,
                notes=(row.get("notes") or "").strip() or None,
                updated_by=(row.get("updated_by") or "").strip() or None,
                updated_at=(row.get("updated_at") or "").strip() or None,
            )
        )
    return rules


def _metric_sort_tuple(
    cur: Optional[int],
    tot: Optional[int],
    rank_metric: str,
) -> tuple[int, int]:
    primary = (cur if rank_metric == "current" else tot) or -1
    secondary = (tot if rank_metric == "current" else cur) or -1
    return (primary, secondary)


def merge_global_entries(
    raw_entries: Iterable[RawStationEntry],
    award_id: str,
    category_key: str,
    rank_metric: str,
    source_published_at: Optional[str],
    alias_resolver: AliasResolver,
    optouts: Iterable[OptOutEntry] = (),
    overrides: Iterable[OverrideRule] = (),
    today_kst: Optional[str] = None,
) -> MergeResult:
    """Apply Opt-out (bidirectional alias), alias merge, and overrides to global entries."""
    warnings: list[str] = []
    stale_rules: list[str] = []

    if today_kst is None:
        today_kst = datetime.now(KST).strftime("%Y-%m-%d")

    # 1. Build bidirectional Opt-out set for this award
    blocked_calls: set[str] = set()
    for opt in optouts:
        if opt.scope in ("all", award_id.lower()):
            blocked_calls.update(alias_resolver.get_equivalence_group(opt.callsign))

    # 2. Filter Opt-out, normalize via Alias, and merge simultaneous old/new callsigns
    merged_map: dict[str, MergedStationEntry] = {}
    for raw in raw_entries:
        norm_raw_call = normalize_callsign(raw.callsign)
        canonical_call, public_aliases = alias_resolver.resolve(norm_raw_call)

        if norm_raw_call in blocked_calls or canonical_call in blocked_calls:
            continue

        candidate = MergedStationEntry(
            callsign=canonical_call,
            aliases=public_aliases,
            current_count=raw.current_count,
            total_count=raw.total_count,
            source_global_rank=raw.source_global_rank,
            raw_token=raw.raw_token,
            data_origin=raw.data_origin,
            notes=raw.notes,
        )

        if canonical_call in merged_map:
            existing = merged_map[canonical_call]
            cand_score = _metric_sort_tuple(candidate.current_count, candidate.total_count, rank_metric)
            exist_score = _metric_sort_tuple(existing.current_count, existing.total_count, rank_metric)
            warnings.append(
                f"[W3] {award_id}/{category_key}: 동일 판 내 호출부호 '{canonical_call}' 중복/구신 동시 등재 감지 → 최고값 1건으로 병합"
            )
            if cand_score > exist_score:
                merged_map[canonical_call] = candidate
        else:
            merged_map[canonical_call] = candidate

    # 3. Apply valid overrides for this category
    for rule in overrides:
        if rule.category_key != category_key:
            continue

        rule_call, rule_aliases = alias_resolver.resolve(rule.callsign)
        if rule_call in blocked_calls:
            continue

        # Validity check
        is_valid = False
        if rule.applies_to_source_date:
            if source_published_at and rule.applies_to_source_date == source_published_at:
                is_valid = True
            else:
                stale_rules.append(
                    f"[W1] {award_id}/{category_key} {rule_call}: applies_to_source_date({rule.applies_to_source_date}) != 현재 판({source_published_at})"
                )
        elif rule.expires_at:
            if today_kst <= rule.expires_at:
                is_valid = True
            else:
                stale_rules.append(
                    f"[W1] {award_id}/{category_key} {rule_call}: 만료된 규칙 잔존 (expires_at={rule.expires_at})"
                )
        else:
            is_valid = True
            stale_rules.append(
                f"[W1] {award_id}/{category_key} {rule_call}: 무기한 규칙 (applies_to_source_date, expires_at 모두 미지정)"
            )

        if not is_valid:
            continue

        if rule.action == "exclude":
            if rule_call in merged_map:
                del merged_map[rule_call]
            else:
                stale_rules.append(
                    f"[W1] {award_id}/{category_key} {rule_call}: exclude 대상이 원본 목록에 없음"
                )
        elif rule.action == "upsert":
            if rule_call in merged_map:
                existing = merged_map[rule_call]
                exist_score = _metric_sort_tuple(existing.current_count, existing.total_count, rank_metric)
                rule_score = _metric_sort_tuple(rule.current_count, rule.total_count, rank_metric)
                if exist_score >= rule_score:
                    stale_rules.append(
                        f"[W1] {award_id}/{category_key} {rule_call}: 원본이 이미 오버라이드 이상 값으로 파싱됨"
                    )
                    continue

            merged_map[rule_call] = MergedStationEntry(
                callsign=rule_call,
                aliases=rule_aliases,
                current_count=rule.current_count,
                total_count=rule.total_count,
                source_global_rank=rule.source_global_rank,
                raw_token=f"override:{rule_call}",
                data_origin="manual_override",
                notes=rule.notes,
            )

    warnings.extend(stale_rules)
    return MergeResult(
        entries=list(merged_map.values()),
        warnings=warnings,
        stale_rules=stale_rules,
    )
