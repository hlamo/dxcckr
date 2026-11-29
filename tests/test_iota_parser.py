"""Tests for IOTA World dynamic discovery, iframe extraction, and combined deduplication."""

from scrapers.adapters.iota import (
    IotaAdapter,
    combine_iota_editions,
    discover_subpage_links,
    extract_iframe_pdf_url,
    parse_published_date,
)
from scrapers.core.config import load_awards_config
from scrapers.core.models import RawStationEntry


def test_iota_dynamic_discovery_and_iframe_extraction():
    perf_html = """
    <html><body>
      <a href="/islands-on-the-air/performance-listings/honour-roll-2017.html">Honour Roll 2026</a>
      <a href="/islands-on-the-air/performance-listings/annual-listings-2017.html">Annual Listing 2026</a>
    </body></html>
    """
    links = discover_subpage_links(perf_html)
    assert links["iota_hr"].endswith("honour-roll-2017.html")
    assert links["iota_annual"].endswith("annual-listings-2017.html")

    hr_html = """
    <html><body>
      <p>Published: 15 February 2026</p>
      <iframe src="/plugins/content/pdf_embed/assets/viewer/pdfjs/web/viewer.html?file=/info/listings/iotamhr2026a.pdf"></iframe>
    </body></html>
    """
    assert parse_published_date(hr_html) == "2026-02-15"
    assert extract_iframe_pdf_url(hr_html) == "https://www.iota-world.org/info/listings/iotamhr2026a.pdf"


def test_iota_parse_lines_and_combined_dedup():
    cfg = load_awards_config()
    iota_cfg = next(a for a in cfg.awards if a.award_id == "iota")
    adapter = IotaAdapter(iota_cfg)

    entries, warnings = adapter.parse_lines(
        [
            "1 HL0AAA 1100",
            "45 DS0BBB 950",
        ]
    )
    assert not warnings
    assert len(entries) == 2
    assert entries[0].callsign == "HL0AAA" and entries[0].current_count == 1100
    assert entries[0].source_global_rank == 1

    # Combine same edition (max score) and different edition (latest date)
    combined = combine_iota_editions(
        [
            (RawStationEntry("HL0AAA 1100", "HL0AAA", 1100, None), "2026-02-15"),
            (RawStationEntry("HL0AAA 1120", "HL0AAA", 1120, None), "2026-02-15"),
            (RawStationEntry("DS0BBB 980", "DS0BBB", 980, None), "2025-02-15"),
            (RawStationEntry("DS0BBB 950", "DS0BBB", 950, None), "2026-02-15"),
        ]
    )
    by_call = {e.callsign: e for e in combined}
    assert by_call["HL0AAA"].current_count == 1120
    assert "max_same_edition" in (by_call["HL0AAA"].notes or "")
    assert by_call["DS0BBB"].current_count == 950
    assert "latest_edition" in (by_call["DS0BBB"].notes or "")
