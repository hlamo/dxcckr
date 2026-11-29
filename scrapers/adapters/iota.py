"""IOTA World adapter: dynamic iframe PDF discovery, published-date parsing, and combined deduplication."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Optional
from urllib.parse import parse_qs, urljoin, urlparse

import pymupdf
from bs4 import BeautifulSoup

from scrapers.adapters.base import BaseAdapter, DiscoveredSource, FetchedSource, PoliteHttpClient
from scrapers.core.callsign import normalize_callsign
from scrapers.core.models import AwardConfig, CategoryConfig, RawStationEntry

IOTA_BASE_URL = "https://www.iota-world.org"
IOTA_PERFORMANCE_URL = "https://www.iota-world.org/islands-on-the-air/performance-listings.html"

PUBLISHED_DATE_RE = re.compile(r"Published:\s*(\d{1,2}\s+[A-Za-z]+\s+\d{4})", re.IGNORECASE)
IOTA_LINE_RE = re.compile(r"^(?:(\d{1,5})\s+)?([A-Z0-9/]{3,15})\s+(\d{2,4})$", re.IGNORECASE)


def parse_published_date(html: str) -> Optional[str]:
    """Extract 'Published: 15 February 2026' -> '2026-02-15'."""
    m = PUBLISHED_DATE_RE.search(html)
    if not m:
        return None
    raw_date = " ".join(m.group(1).split())
    for fmt in ("%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(raw_date, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def extract_iframe_pdf_url(html: str, base_url: str = IOTA_BASE_URL) -> Optional[str]:
    """Extract actual PDF URL from <iframe src='...viewer.html?file=/info/listings/...pdf'>."""
    soup = BeautifulSoup(html, "html.parser")
    for iframe in soup.find_all("iframe", src=True):
        src = iframe["src"].strip()
        parsed = urlparse(src)
        qs = parse_qs(parsed.query)
        if "file" in qs and qs["file"]:
            pdf_rel = qs["file"][0].strip()
            return urljoin(base_url, pdf_rel)
        if ".pdf" in src.lower():
            return urljoin(base_url, src)
    return None


def discover_subpage_links(perf_html: str, base_url: str = IOTA_BASE_URL) -> dict[str, str]:
    """Dynamically find Honour Roll and Annual Listing page URLs from Performance Listings HTML."""
    soup = BeautifulSoup(perf_html, "html.parser")
    found: dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        text = a.get_text(strip=True).lower()
        href = a["href"].strip()
        if "honour roll" in text or "honor roll" in text:
            found["iota_hr"] = urljoin(base_url, href)
        elif "annual listing" in text:
            found["iota_annual"] = urljoin(base_url, href)
    return found


def combine_iota_editions(
    entries_with_dates: list[tuple[RawStationEntry, Optional[str]]],
) -> list[RawStationEntry]:
    """Merge multiple IOTA lists (platform_combined):
    - Same edition date -> pick higher score
    - Different edition dates -> pick latest edition
    """
    best: dict[str, tuple[RawStationEntry, str]] = {}
    for entry, pub_date in entries_with_dates:
        date_str = pub_date or "0000-00-00"
        cs = normalize_callsign(entry.callsign)
        if cs not in best:
            best[cs] = (entry, date_str)
            continue

        prev_entry, prev_date = best[cs]
        if date_str > prev_date:
            best[cs] = (
                RawStationEntry(
                    raw_token=entry.raw_token,
                    callsign=cs,
                    current_count=entry.current_count,
                    total_count=entry.total_count,
                    source_global_rank=entry.source_global_rank,
                    data_origin=entry.data_origin,
                    notes=f"platform_combined: latest_edition ({date_str})",
                ),
                date_str,
            )
        elif date_str == prev_date:
            cur_score = entry.current_count or 0
            prev_score = prev_entry.current_count or 0
            if cur_score > prev_score:
                best[cs] = (
                    RawStationEntry(
                        raw_token=entry.raw_token,
                        callsign=cs,
                        current_count=entry.current_count,
                        total_count=entry.total_count,
                        source_global_rank=entry.source_global_rank,
                        data_origin=entry.data_origin,
                        notes=f"platform_combined: max_same_edition ({date_str})",
                    ),
                    date_str,
                )
    return [pair[0] for pair in best.values()]


class IotaAdapter(BaseAdapter):
    """Adapter for IOTA World Honour Roll and Annual Listing PDFs."""

    def __init__(self, award_config: AwardConfig, http_client: Optional[PoliteHttpClient] = None) -> None:
        super().__init__(award_config, http_client=http_client or PoliteHttpClient(min_delay_sec=2.0))

    def discover(self) -> list[DiscoveredSource]:
        perf_html = self.http_client.get_bytes(IOTA_PERFORMANCE_URL).decode("utf-8", errors="replace")
        subpages = discover_subpage_links(perf_html)
        discovered: list[DiscoveredSource] = []

        for cat in self.award_config.categories:
            page_url = subpages.get(cat.key)
            if not page_url:
                continue
            page_html = self.http_client.get_bytes(page_url).decode("utf-8", errors="replace")
            pdf_url = extract_iframe_pdf_url(page_html)
            pub_date = parse_published_date(page_html)
            if pdf_url:
                discovered.append(
                    DiscoveredSource(
                        category_key=cat.key,
                        url=pdf_url,
                        source_published_at=pub_date,
                        title=cat.label,
                    )
                )
        return discovered

    def parse_global(
        self,
        fetched: FetchedSource,
        category: CategoryConfig,
    ) -> tuple[list[RawStationEntry], list[str]]:
        if fetched.local_path is None:
            raise ValueError("FetchedSource.local_path is required")
        doc = pymupdf.open(str(fetched.local_path))
        try:
            lines: list[str] = []
            for page in doc:
                lines.extend(page.get_text("text").splitlines())
        finally:
            doc.close()
        return self.parse_lines(lines)

    def parse_lines(self, lines: list[str]) -> tuple[list[RawStationEntry], list[str]]:
        entries: list[RawStationEntry] = []
        warnings: list[str] = []
        for raw_line in lines:
            line = " ".join(raw_line.split())
            if not line:
                continue
            m = IOTA_LINE_RE.match(line)
            if not m:
                continue
            rank_str, call_str, score_str = m.group(1), m.group(2), m.group(3)
            norm_call = normalize_callsign(call_str)
            if not norm_call or norm_call.isdigit():
                continue
            entries.append(
                RawStationEntry(
                    raw_token=line,
                    callsign=norm_call,
                    current_count=int(score_str),
                    total_count=None,
                    source_global_rank=int(rank_str) if rank_str else None,
                    data_origin="auto",
                )
            )
        return entries, warnings
