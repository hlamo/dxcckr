"""Tests for Global-First ranking engine (1-2-2-4 ties, deterministic display order)."""

from scrapers.core.callsign import AliasResolver
from scrapers.core.models import OverrideRule, RawStationEntry
from scrapers.core.override import MergedStationEntry, merge_global_entries
from scrapers.core.ranking import rank_category


def test_global_first_upsert_shifts_foreign_station_rank():
    resolver = AliasResolver()
    raw = [
        RawStationEntry(raw_token="340 W0AAA/350", callsign="W0AAA", current_count=340, total_count=350),
        RawStationEntry(raw_token="338 JA0BBB/340", callsign="JA0BBB", current_count=338, total_count=340),
        RawStationEntry(raw_token="337 HL0CCC/339", callsign="HL0CCC", current_count=337, total_count=339),
    ]
    # Without override, JA0BBB is global #2, HL0CCC is global #3
    merged_base = merge_global_entries(raw, "dxcc", "mixed_hr", "current", "2026-11-15", resolver)
    ranked_base = rank_category(merged_base.entries, "current", "official_single")
    assert ranked_base.records[0].computed_global_rank == 3

    # Upsert HL0NEW at 339 -> shifts JA0BBB to #3 and HL0CCC to #4
    overrides = [
        OverrideRule(
            category_key="mixed_hr",
            callsign="HL0NEW",
            action="upsert",
            current_count=339,
            total_count=342,
            applies_to_source_date="2026-11-15",
        )
    ]
    merged_ov = merge_global_entries(
        raw, "dxcc", "mixed_hr", "current", "2026-11-15", resolver, overrides=overrides
    )
    ranked_ov = rank_category(merged_ov.entries, "current", "official_single")
    by_call = {r.callsign: r for r in ranked_ov.records}
    assert by_call["HL0NEW"].computed_global_rank == 2
    assert by_call["HL0NEW"].kr_rank == 1
    assert by_call["HL0CCC"].computed_global_rank == 4
    assert by_call["HL0CCC"].kr_rank == 2


def test_standard_competition_1224_and_display_order_with_secondary_metric():
    entries = [
        MergedStationEntry("HL0BBB", [], 340, 340, None, "340 HL0BBB", "auto", None),
        MergedStationEntry("HL0AAA", [], 340, 352, None, "340 HL0AAA/352", "auto", None),
        MergedStationEntry("DS0CCC", [], 339, 345, None, "339 DS0CCC/345", "auto", None),
        MergedStationEntry("W0XXX", [], 340, 360, None, "340 W0XXX/360", "auto", None),
    ]
    res = rank_category(entries, rank_metric="current", rank_basis="official_single")
    assert res.total_world_stations == 4
    assert res.kr_station_count == 3

    # Display order: HL0AAA (340, tot 352) -> HL0BBB (340, tot 340) -> DS0CCC (339, tot 345)
    assert [r.callsign for r in res.records] == ["HL0AAA", "HL0BBB", "DS0CCC"]
    # Ranks follow 1-1-3 (secondary metric does NOT affect kr_rank or computed_global_rank)
    assert [r.kr_rank for r in res.records] == [1, 1, 3]
    assert [r.computed_global_rank for r in res.records] == [1, 1, 4]
