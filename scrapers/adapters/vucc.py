"""ARRL VUCC adapter: discovery and multi-column PDF parsing (VUCC 50 MHz, etc.)."""

from __future__ import annotations

import re
from typing import Optional

from bs4 import BeautifulSoup

from scrapers.adapters.base import BaseAdapter, DiscoveredSource, FetchedSource, PoliteHttpClient
from scrapers.core.callsign import normalize_callsign
from scrapers.core.models import AwardConfig, CategoryConfig, RawStationEntry
from scrapers.core.pdf_layout import WordBox, extract_sorted_words_from_pdf

VUCC_HUB_URL = "https://www.arrl.org/vucc-standings"

VUCC_CODE_TO_CATEGORY: dict[str, str] = {
    "6M": "vucc_50m",
    "2M": "vucc_144m",
    "70CM": "vucc_432m",
    "SAT": "vucc_sat",
}

VUCC_PDF_LINK_RE = re.compile(
    r"/system/vucc/view/VUCC-([A-Z0-9_]+)-(\d{8})-USLetter\.pdf",
    re.IGNORECASE,
)
BLOCK_HEADER_RE = re.compile(r"^(\d{2,4})\.?$")


class VuccValidationError(ValueError):
    """Raised on B3 block-header ordering violations in VUCC PDFs."""


class VuccAdapter(BaseAdapter):
    """Adapter for ARRL VUCC Standings PDFs."""

    def __init__(self, award_config: AwardConfig, http_client: Optional[PoliteHttpClient] = None) -> None:
        client = http_client or PoliteHttpClient(min_delay_sec=5.0)
        super().__init__(award_config, http_client=client)

    def discover(self) -> list[DiscoveredSource]:
        html = self.http_client.get_bytes(VUCC_HUB_URL).decode("utf-8", errors="replace")
        return self.discover_from_html(html)

    def discover_from_html(self, html: str) -> list[DiscoveredSource]:
        soup = BeautifulSoup(html, "html.parser")
        configured_keys = {c.key for c in self.award_config.categories}
        discovered: dict[str, DiscoveredSource] = {}

        for a in soup.find_all("a", href=True):
            href = a["href"]
            m = VUCC_PDF_LINK_RE.search(href)
            if not m:
                continue
            code = m.group(1).upper()
            ymd = m.group(2)
            pub_date = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
            full_url = href if href.startswith("http") else f"https://www.arrl.org{href}"

            cat_key = VUCC_CODE_TO_CATEGORY.get(code)
            if cat_key and cat_key in configured_keys and cat_key not in discovered:
                discovered[cat_key] = DiscoveredSource(
                    category_key=cat_key,
                    url=full_url,
                    source_published_at=pub_date,
                    title=a.get_text(strip=True),
                )
        return list(discovered.values())

    def parse_global(
        self,
        fetched: FetchedSource,
        category: CategoryConfig,
    ) -> tuple[list[RawStationEntry], list[str]]:
        if fetched.local_path is None:
            raise ValueError("FetchedSource.local_path is required for PDF parsing")
        words = extract_sorted_words_from_pdf(fetched.local_path, page1_body_y_ratio=0.21)
        return self.parse_words(words, category)

    def parse_words(
        self,
        words: list[WordBox],
        category: CategoryConfig,
    ) -> tuple[list[RawStationEntry], list[str]]:
        if not words:
            return [], []

        current_header: Optional[int] = None
        entries: list[RawStationEntry] = []
        warnings: list[str] = []

        for w in words:
            # Page 1 preamble ends around y0=160-170
            if w.page_num == 1 and w.y0 < 165.0:
                continue

            token = w.text.strip()
            if not token:
                continue

            m_hdr = BLOCK_HEADER_RE.match(token)
            if m_hdr:
                val = int(m_hdr.group(1))
                if current_header is not None and val > current_header:
                    raise VuccValidationError(
                        f"[B3] {category.key}: 블록 머리 내림차순 위반 ({current_header} → {val}, "
                        f"P.{w.page_num}, x={w.x0:.1f}, y={w.y0:.1f})"
                    )
                current_header = val
                continue

            if current_header is None:
                continue

            raw_token = f"{current_header}. {token}"
            norm_call = normalize_callsign(token)
            if not norm_call or norm_call.isdigit() or not any(c.isdigit() for c in norm_call):
                continue

            entries.append(
                RawStationEntry(
                    raw_token=raw_token,
                    callsign=norm_call,
                    current_count=current_header if category.has_current else None,
                    total_count=current_header if category.has_total else None,
                    source_global_rank=None,
                    data_origin="auto",
                    notes=None,
                )
            )

        return entries, warnings
