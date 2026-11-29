"""Tests for ARRL VUCC adapter (discovery, VUCC 50 MHz parsing, B3 descending check)."""

import pytest

from scrapers.adapters.vucc import VuccAdapter, VuccValidationError
from scrapers.core.config import load_awards_config
from scrapers.core.pdf_layout import WordBox, words_from_mock_dicts


def _get_vucc():
    cfg = load_awards_config()
    vucc_cfg = next(a for a in cfg.awards if a.award_id == "vucc")
    cat_50m = next(c for c in vucc_cfg.categories if c.key == "vucc_50m")
    return VuccAdapter(vucc_cfg), cat_50m


def test_vucc_discover_from_html():
    adapter, _ = _get_vucc()
    html = """
    <html><body>
      <a href="/system/vucc/view/VUCC-6M-20261129-USLetter.pdf">US Letter</a>
      <a href="/system/vucc/view/VUCC-6M-20261129-A4.pdf">ISO A4</a>
    </body></html>
    """
    found = adapter.discover_from_html(html)
    assert len(found) == 1
    assert found[0].category_key == "vucc_50m"
    assert found[0].source_published_at == "2026-11-29"
    assert found[0].url == "https://www.arrl.org/system/vucc/view/VUCC-6M-20261129-USLetter.pdf"


def test_vucc_50m_parse_words_and_descending_check():
    adapter, cat_50m = _get_vucc()
    words = words_from_mock_dicts(
        [
            {"text": "ARRL - 50 MHz Award", "x0": 240.0, "top": 53.0, "page": 1},
            {"text": "1900", "x0": 54.0, "top": 180.0, "page": 1},
            {"text": "K0AAA", "x0": 54.0, "top": 195.0, "page": 1},
            {"text": "915", "x0": 54.0, "top": 220.0, "page": 1},
            {"text": "DS0AAA", "x0": 54.0, "top": 235.0, "page": 1},
        ]
    )
    entries, warnings = adapter.parse_words(words, cat_50m)
    assert not warnings
    assert len(entries) == 2
    assert entries[0].callsign == "K0AAA" and entries[0].current_count == 1900 and entries[0].total_count is None
    assert entries[1].callsign == "DS0AAA" and entries[1].current_count == 915

    bad_words = [
        WordBox(54.0, 180.0, 80.0, 195.0, "900", 1),
        WordBox(54.0, 200.0, 100.0, 212.0, "DS0AAA", 1),
        WordBox(54.0, 220.0, 80.0, 235.0, "1000", 1),
    ]
    with pytest.raises(VuccValidationError, match=r"\[B3\]"):
        adapter.parse_words(bad_words, cat_50m)
