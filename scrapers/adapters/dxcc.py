"""ARRL DXCC adapter: discovery, multi-syntax PDF parsing, and validation (Section 3.10)."""

from __future__ import annotations

import re
from typing import Optional

from bs4 import BeautifulSoup

from scrapers.adapters.base import BaseAdapter, DiscoveredSource, FetchedSource, PoliteHttpClient
from scrapers.core.callsign import normalize_callsign
from scrapers.core.models import AwardConfig, CategoryConfig, RawStationEntry
from scrapers.core.pdf_layout import WordBox, extract_sorted_words_from_pdf

DXCC_HUB_URL = "https://www.arrl.org/dxcc-standings"

DXCC_CODE_TO_CATEGORIES: dict[str, list[str]] = {
    "HR": ["mixed_hr", "phone_hr", "cw_hr", "digital_hr"],
    "CHAL": ["challenge"],
    "MIXED": ["mixed"],
    "PHONE": ["phone"],
    "CW": ["cw"],
    "RTTY": ["rtty"],
    "SATELLITE": ["satellite"],
    "160M": ["160m"],
    "80M": ["80m"],
    "40M": ["40m"],
    "30M": ["30m"],
    "20M": ["20m"],
    "17M": ["17m"],
    "15M": ["15m"],
    "12M": ["12m"],
    "10M": ["10m"],
    "6M": ["6m"],
    "2M": ["2m"],
    "70CM": ["70cm"],
    "23CM": ["23cm"],
}

CATEGORY_TO_HR_SECTION: dict[str, str] = {
    "mixed_hr": "Mixed",
    "phone_hr": "Phone",
    "cw_hr": "CW",
    "digital_hr": "Digital",
}

PDF_LINK_RE = re.compile(r"/system/dxcc/view/DXCC-([A-Z0-9]+)-(\d{8})-USLetter\.pdf", re.IGNORECASE)
BLOCK_HEADER_RE = re.compile(r"^(\d{2,4})\.?$")
INLINE_NUM_RE = re.compile(r"/(?P<num>\d{3,4})$")


class DxccValidationError(ValueError):
    """Raised on B1/B3 structural or semantic validation failures in DXCC PDFs."""


class DxccAdapter(BaseAdapter):
    """Adapter for ARRL DXCC Standings PDFs."""

    def __init__(self, award_config: AwardConfig, http_client: Optional[PoliteHttpClient] = None) -> None:
        # ARRL robots.txt specifies Crawl-delay: 5
        client = http_client or PoliteHttpClient(min_delay_sec=5.0)
        super().__init__(award_config, http_client=client)

    def discover(self) -> list[DiscoveredSource]:
        html = self.http_client.get_bytes(DXCC_HUB_URL).decode("utf-8", errors="replace")
        return self.discover_from_html(html)

    def discover_from_html(self, html: str) -> list[DiscoveredSource]:
        soup = BeautifulSoup(html, "html.parser")
        configured_keys = {c.key for c in self.award_config.categories}
        discovered: dict[str, DiscoveredSource] = {}

        for a in soup.find_all("a", href=True):
            href = a["href"]
            m = PDF_LINK_RE.search(href)
            if not m:
                continue
            code = m.group(1).upper()
            ymd = m.group(2)
            pub_date = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
            full_url = href if href.startswith("http") else f"https://www.arrl.org{href}"

            for cat_key in DXCC_CODE_TO_CATEGORIES.get(code, []):
                if cat_key in configured_keys and cat_key not in discovered:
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
        words = extract_sorted_words_from_pdf(fetched.local_path, page1_body_y_ratio=0.25)
        return self.parse_words(words, category)

    def parse_words(
        self,
        words: list[WordBox],
        category: CategoryConfig,
    ) -> tuple[list[RawStationEntry], list[str]]:
        """Parse sorted WordBox tokens into RawStationEntry list and warnings."""
        if not words:
            return [], []

        # 1. Title vs source_kind verification (B1) - strictly title line (y0 < 75)
        page1_top_text = " ".join(
            w.text for w in words if w.page_num == 1 and w.y0 < 75.0
        )
        has_hr_title = "honor roll" in page1_top_text.lower()
        has_chal_title = "challenge" in page1_top_text.lower()

        if category.source_kind == "honor_roll" and page1_top_text and not has_hr_title:
            raise DxccValidationError(
                f"[B1] {category.key}: source_kind='honor_roll'이나 PDF 제목에 'Honor Roll'이 없습니다 ({page1_top_text!r})"
            )
        if category.source_kind != "honor_roll" and has_hr_title:
            raise DxccValidationError(
                f"[B1] {category.key}: source_kind='{category.source_kind}'이나 PDF 제목이 Honor Roll입니다"
            )
        if category.source_kind == "challenge" and page1_top_text and not has_chal_title:
            raise DxccValidationError(
                f"[B1] {category.key}: source_kind='challenge'이나 PDF 제목에 'Challenge'가 없습니다"
            )

        # 2. Identify HR section markers if multiple modes exist in one PDF
        hr_section_markers = {"Mixed", "Phone", "CW", "Digital"}
        target_hr_section = CATEGORY_TO_HR_SECTION.get(category.key)
        has_multiple_hr_sections = (
            category.source_kind == "honor_roll"
            and any(w.text in {"Phone", "CW", "Digital"} for w in words)
        )

        current_section = "Mixed"
        current_header: Optional[int] = None
        entries: list[RawStationEntry] = []
        warnings: list[str] = []

        # Skip page 1 preamble (typically y0 < 200)
        for w in words:
            if w.page_num == 1 and w.y0 < 200.0:
                continue

            token = w.text.strip()
            if not token:
                continue

            # Track Honor Roll mode section transitions
            if has_multiple_hr_sections and token in hr_section_markers:
                if token != current_section:
                    current_section = token
                    current_header = None  # Reset block header for new mode section
                continue

            if has_multiple_hr_sections and target_hr_section and current_section != target_hr_section:
                continue

            # Check block header (e.g. "340" or "340.")
            m_hdr = BLOCK_HEADER_RE.match(token)
            if m_hdr:
                val = int(m_hdr.group(1))
                if current_header is not None and val > current_header:
                    raise DxccValidationError(
                        f"[B3] {category.key}: 블록 머리 내림차순 위반 ({current_header} → {val}, "
                        f"P.{w.page_num}, x={w.x0:.1f}, y={w.y0:.1f})"
                    )
                current_header = val
                continue

            if current_header is None:
                continue

            # Parse item token
            raw_token = f"{current_header}. {token}"
            clean_token = token.strip("*#+!,").upper()
            if not clean_token:
                continue

            current_count: Optional[int] = None
            total_count: Optional[int] = None
            call_part = clean_token

            if category.source_kind == "honor_roll":
                m_inline = INLINE_NUM_RE.search(clean_token)
                if m_inline:
                    total_count = int(m_inline.group("num"))
                    call_part = clean_token[: m_inline.start()]
                else:
                    total_count = current_header
                current_count = current_header

                if total_count < current_count:
                    raise DxccValidationError(
                        f"[B3] {category.key}: total_count({total_count}) < current_count({current_count}) "
                        f"항목='{token}' (P.{w.page_num}, x={w.x0:.1f}, y={w.y0:.1f})"
                    )
            elif category.source_kind == "challenge":
                if INLINE_NUM_RE.search(clean_token):
                    warnings.append(
                        f"[W3] {category.key}: Challenge 목록에 인라인 숫자 토큰 감지 ({token})"
                    )
                current_count = current_header
                total_count = None
            else:  # standings
                if INLINE_NUM_RE.search(clean_token):
                    warnings.append(
                        f"[W3] {category.key}: 일반 목록에 인라인 숫자 토큰 감지 ({token})"
                    )
                current_count = None
                total_count = current_header

            norm_call = normalize_callsign(call_part)
            if not norm_call or norm_call.isdigit() or not any(c.isdigit() for c in norm_call):
                continue

            entries.append(
                RawStationEntry(
                    raw_token=raw_token,
                    callsign=norm_call,
                    current_count=current_count,
                    total_count=total_count,
                    source_global_rank=None,
                    data_origin="auto",
                    notes="Honor Roll" if category.source_kind == "honor_roll" else None,
                )
            )

        return entries, warnings


def check_cross_file_totals(
    hr_entries: list[RawStationEntry],
    standings_entries: list[RawStationEntry],
    label: str = "mixed",
) -> list[str]:
    """Cross-check Total counts between Honor Roll and Standings for the same edition (W3)."""
    hr_totals = {e.callsign: e.total_count for e in hr_entries if e.total_count is not None}
    warnings: list[str] = []
    for st in standings_entries:
        if st.callsign in hr_totals and st.total_count is not None:
            if hr_totals[st.callsign] != st.total_count:
                warnings.append(
                    f"[W3] {label}: Honor Roll Total({hr_totals[st.callsign]}) != "
                    f"Standings Total({st.total_count}) for {st.callsign}"
                )
    return warnings
