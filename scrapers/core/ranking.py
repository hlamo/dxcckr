"""Global-First ranking engine (standard competition 1-2-2-4, deterministic display order)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional

from scrapers.core.callsign import is_korean_callsign
from scrapers.core.models import StationRecord, YoyDelta
from scrapers.core.override import MergedStationEntry


@dataclass
class RankedCategoryResult:
    total_world_stations: int
    kr_station_count: int
    records: list[StationRecord]


def _primary_score(entry: MergedStationEntry, rank_metric: str) -> int:
    val = entry.current_count if rank_metric == "current" else entry.total_count
    return val if val is not None else -1


def _secondary_score(entry: MergedStationEntry, rank_metric: str) -> int:
    val = entry.total_count if rank_metric == "current" else entry.current_count
    return val if val is not None else -1


def _assign_1224_ranks(scores: list[int]) -> list[int]:
    """Assign standard competition ranks (1, 1, 3, ...) to a descending-sorted list of scores."""
    ranks: list[int] = []
    for idx, score in enumerate(scores):
        if idx == 0 or score != scores[idx - 1]:
            ranks.append(idx + 1)
        else:
            ranks.append(ranks[-1])
    return ranks


def rank_category(
    entries: Iterable[MergedStationEntry],
    rank_metric: str,
    rank_basis: str,
) -> RankedCategoryResult:
    """Compute Global-First rankings and filter/rank South Korean stations."""
    entry_list = list(entries)
    total_world = len(entry_list)

    # Sort deterministically: primary desc -> secondary desc -> callsign asc
    sorted_global = sorted(
        entry_list,
        key=lambda e: (
            -_primary_score(e, rank_metric),
            -_secondary_score(e, rank_metric),
            e.callsign,
        ),
    )

    # Assign computed_global_rank (1224) based on primary_score only
    is_manual_domestic = rank_basis == "manual_curated"
    global_scores = [_primary_score(e, rank_metric) for e in sorted_global]
    global_ranks = _assign_1224_ranks(global_scores)

    kr_items: list[tuple[MergedStationEntry, Optional[int]]] = []
    for entry, g_rank in zip(sorted_global, global_ranks):
        if is_korean_callsign(entry.callsign):
            computed_g = None if is_manual_domestic else g_rank
            kr_items.append((entry, computed_g))

    # Assign kr_rank (1224) based on primary_score only
    kr_scores = [_primary_score(e, rank_metric) for e, _ in kr_items]
    kr_ranks = _assign_1224_ranks(kr_scores)

    placeholder_yoy = YoyDelta(baseline_year=None, status="no_baseline")
    records: list[StationRecord] = []
    for (entry, computed_g), kr_r in zip(kr_items, kr_ranks):
        records.append(
            StationRecord(
                kr_rank=kr_r,
                source_global_rank=entry.source_global_rank,
                computed_global_rank=computed_g,
                callsign=entry.callsign,
                aliases=list(entry.aliases),
                current_count=entry.current_count,
                total_count=entry.total_count,
                raw_token=entry.raw_token,
                data_origin=entry.data_origin,
                notes=entry.notes,
                yoy=placeholder_yoy,
            )
        )

    return RankedCategoryResult(
        total_world_stations=total_world,
        kr_station_count=len(records),
        records=records,
    )
