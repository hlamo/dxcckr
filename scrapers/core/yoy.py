"""Year-over-Year (YoY) delta calculation against a confirmed annual baseline."""

from __future__ import annotations

from typing import Optional

from scrapers.core.models import AnnualBaseline, AnnualRecord, StationRecord, YoyDelta


def compute_yoy_for_record(
    rec: StationRecord,
    rank_metric: str,
    baseline_year: int,
    prev_map: dict[str, AnnualRecord],
) -> YoyDelta:
    """Compute YoyDelta for a single StationRecord against baseline records."""
    prev = prev_map.get(rec.callsign)
    if prev is None:
        for alias in rec.aliases:
            if alias in prev_map:
                prev = prev_map[alias]
                break

    if prev is None:
        return YoyDelta(baseline_year=baseline_year, status="new")

    cur_primary = rec.current_count if rank_metric == "current" else rec.total_count
    prev_primary = prev.current_count if rank_metric == "current" else prev.total_count

    if cur_primary is not None and prev_primary is not None:
        if cur_primary > prev_primary:
            status = "up"
        elif cur_primary < prev_primary:
            status = "down"
        else:
            status = "same"
    else:
        status = "same"

    current_delta = (
        rec.current_count - prev.current_count
        if rec.current_count is not None and prev.current_count is not None
        else None
    )
    total_delta = (
        rec.total_count - prev.total_count
        if rec.total_count is not None and prev.total_count is not None
        else None
    )
    kr_rank_delta = prev.kr_rank - rec.kr_rank
    global_rank_delta = (
        prev.computed_global_rank - rec.computed_global_rank
        if prev.computed_global_rank is not None and rec.computed_global_rank is not None
        else None
    )

    return YoyDelta(
        baseline_year=baseline_year,
        status=status,
        prev_current_count=prev.current_count,
        prev_total_count=prev.total_count,
        prev_kr_rank=prev.kr_rank,
        prev_computed_global_rank=prev.computed_global_rank,
        current_delta=current_delta,
        total_delta=total_delta,
        kr_rank_delta=kr_rank_delta,
        global_rank_delta=global_rank_delta,
    )


def apply_yoy(
    records: list[StationRecord],
    category_key: str,
    rank_metric: str,
    baseline: Optional[AnnualBaseline],
) -> list[StationRecord]:
    """Attach YoyDelta to each StationRecord in-place and return the list."""
    if baseline is None:
        for rec in records:
            rec.yoy = YoyDelta(baseline_year=None, status="no_baseline")
        return records

    cat_baseline = next((c for c in baseline.categories if c.key == category_key), None)
    if cat_baseline is None:
        for rec in records:
            rec.yoy = YoyDelta(baseline_year=None, status="no_baseline")
        return records

    prev_map = {r.callsign: r for r in cat_baseline.records}
    for rec in records:
        rec.yoy = compute_yoy_for_record(rec, rank_metric, baseline.year, prev_map)
    return records
