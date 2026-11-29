"""Tests for Opt-out (bidirectional alias), simultaneous old/new merge, and Override rules."""

from scrapers.core.callsign import AliasEntry, AliasResolver
from scrapers.core.models import OverrideRule, RawStationEntry
from scrapers.core.override import OptOutEntry, merge_global_entries


def test_optout_bidirectional_blocks_old_callsign():
    resolver = AliasResolver([AliasEntry(old_callsign="DS0OPT", new_callsign="HL0OPT")])
    raw = [
        RawStationEntry(raw_token="340 DS0OPT/345", callsign="DS0OPT", current_count=340, total_count=345),
        RawStationEntry(raw_token="339 HL0AAA/340", callsign="HL0AAA", current_count=339, total_count=340),
    ]
    # Opt-out only lists the new callsign HL0OPT
    optouts = [OptOutEntry(callsign="HL0OPT", scope="all")]

    res = merge_global_entries(
        raw_entries=raw,
        award_id="dxcc",
        category_key="mixed_hr",
        rank_metric="current",
        source_published_at="2026-11-15",
        alias_resolver=resolver,
        optouts=optouts,
    )
    calls = [e.callsign for e in res.entries]
    assert "DS0OPT" not in calls
    assert "HL0OPT" not in calls
    assert calls == ["HL0AAA"]


def test_simultaneous_old_and_new_callsign_merges_to_highest_with_w3():
    resolver = AliasResolver([AliasEntry(old_callsign="DS0ABC", new_callsign="HL0ABC", public_alias=True)])
    raw = [
        RawStationEntry(raw_token="335 DS0ABC/340", callsign="DS0ABC", current_count=335, total_count=340),
        RawStationEntry(raw_token="338 HL0ABC/344", callsign="HL0ABC", current_count=338, total_count=344),
    ]
    res = merge_global_entries(
        raw_entries=raw,
        award_id="dxcc",
        category_key="mixed_hr",
        rank_metric="current",
        source_published_at="2026-11-15",
        alias_resolver=resolver,
    )
    assert len(res.entries) == 1
    assert res.entries[0].callsign == "HL0ABC"
    assert res.entries[0].current_count == 338
    assert res.entries[0].total_count == 344
    assert res.entries[0].aliases == ["DS0ABC"]
    assert any("[W3]" in w for w in res.warnings)


def test_override_upsert_exclude_and_stale_detection():
    resolver = AliasResolver()
    raw = [
        RawStationEntry(raw_token="340 W0AAA/350", callsign="W0AAA", current_count=340, total_count=350),
        RawStationEntry(raw_token="338 HL0BAD/338", callsign="HL0BAD", current_count=338, total_count=338),
    ]
    overrides = [
        OverrideRule(
            category_key="mixed_hr",
            callsign="HL0NEW",
            action="upsert",
            current_count=339,
            total_count=342,
            applies_to_source_date="2026-11-15",
            notes="PDF 누락 보완",
        ),
        OverrideRule(
            category_key="mixed_hr",
            callsign="HL0BAD",
            action="exclude",
            expires_at="2027-06-30",
            notes="오탐 제외",
        ),
        # Stale: already parsed at >= override score
        OverrideRule(
            category_key="mixed_hr",
            callsign="W0AAA",
            action="upsert",
            current_count=340,
            total_count=348,
            applies_to_source_date="2026-11-15",
        ),
        # Stale: expired
        OverrideRule(
            category_key="mixed_hr",
            callsign="HL0EXP",
            action="upsert",
            current_count=335,
            total_count=335,
            expires_at="2026-01-01",
        ),
        # Stale: indefinite (no date)
        OverrideRule(
            category_key="mixed_hr",
            callsign="HL0INF",
            action="exclude",
        ),
    ]

    res = merge_global_entries(
        raw_entries=raw,
        award_id="dxcc",
        category_key="mixed_hr",
        rank_metric="current",
        source_published_at="2026-11-15",
        alias_resolver=resolver,
        overrides=overrides,
        today_kst="2026-11-29",
    )
    by_call = {e.callsign: e for e in res.entries}
    assert "HL0BAD" not in by_call
    assert "HL0NEW" in by_call
    assert by_call["HL0NEW"].data_origin == "manual_override"
    assert len(res.stale_rules) == 4  # W0AAA already >=, HL0EXP expired, HL0INF indefinite, HL0INF not in raw
