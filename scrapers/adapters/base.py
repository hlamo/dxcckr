"""Base adapter interface with polite HTTP client, robots.txt check, delay, and retry."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from scrapers.core.models import AwardConfig, CategoryConfig, RawStationEntry, sha256_prefixed


DEFAULT_USER_AGENT = "AwardRankWeb/2.4 (+https://github.com/my-org/AwardRankWeb)"


@dataclass
class DiscoveredSource:
    category_key: str
    url: str
    source_published_at: Optional[str] = None
    title: Optional[str] = None


@dataclass
class FetchedSource:
    category_key: str
    url: str
    source_published_at: Optional[str]
    source_hash: str
    local_path: Optional[Path] = None
    raw_bytes: Optional[bytes] = None


class PoliteHttpClient:
    """HTTP client enforcing User-Agent, robots.txt, minimum request interval, and retries."""

    def __init__(
        self,
        user_agent: str = DEFAULT_USER_AGENT,
        min_delay_sec: float = 2.0,
        timeout_sec: float = 30.0,
        max_retries: int = 3,
    ) -> None:
        self.user_agent = user_agent
        self.min_delay_sec = min_delay_sec
        self.timeout_sec = timeout_sec
        self.max_retries = max_retries
        self._last_request_at: float = 0.0
        self._robots_cache: dict[str, Optional[RobotFileParser]] = {}

    def _wait_delay(self) -> None:
        elapsed = time.monotonic() - self._last_request_at
        if self._last_request_at > 0 and elapsed < self.min_delay_sec:
            time.sleep(self.min_delay_sec - elapsed)

    def _check_robots(self, url: str) -> bool:
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._robots_cache:
            rp = RobotFileParser()
            robots_url = f"{origin}/robots.txt"
            try:
                resp = httpx.get(
                    robots_url,
                    headers={"User-Agent": self.user_agent},
                    timeout=10.0,
                    follow_redirects=True,
                )
                if resp.status_code == 200:
                    rp.parse(resp.text.splitlines())
                    self._robots_cache[origin] = rp
                else:
                    self._robots_cache[origin] = None
            except Exception:
                self._robots_cache[origin] = None

        cached_rp = self._robots_cache[origin]
        if cached_rp is None:
            return True
        return cached_rp.can_fetch(self.user_agent, url)

    def get_bytes(self, url: str, check_robots: bool = True) -> bytes:
        if check_robots and not self._check_robots(url):
            raise PermissionError(f"robots.txt disallows fetching {url}")

        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries):
            self._wait_delay()
            self._last_request_at = time.monotonic()
            try:
                resp = httpx.get(
                    url,
                    headers={"User-Agent": self.user_agent},
                    timeout=self.timeout_sec,
                    follow_redirects=True,
                )
                resp.raise_for_status()
                return resp.content
            except Exception as exc:
                last_exc = exc
                if attempt < self.max_retries - 1:
                    time.sleep(2 ** attempt)
        raise RuntimeError(f"Failed to fetch {url} after {self.max_retries} attempts: {last_exc}")


class BaseAdapter(ABC):
    """Abstract base class for all award adapters."""

    def __init__(self, award_config: AwardConfig, http_client: Optional[PoliteHttpClient] = None) -> None:
        self.award_config = award_config
        self.http_client = http_client or PoliteHttpClient()

    @abstractmethod
    def discover(self) -> list[DiscoveredSource]:
        """Discover source URLs and publication dates for configured categories."""

    def fetch(self, sources: list[DiscoveredSource], tmp_dir: Path) -> list[FetchedSource]:
        """Download sources into tmp_dir (deduplicating identical URLs) and compute SHA-256."""
        tmp_dir.mkdir(parents=True, exist_ok=True)
        url_cache: dict[str, tuple[Path, str]] = {}
        fetched: list[FetchedSource] = []

        for src in sources:
            if src.url in url_cache:
                local_path, src_hash = url_cache[src.url]
            else:
                raw_bytes = self.http_client.get_bytes(src.url)
                src_hash = sha256_prefixed(raw_bytes)
                filename = f"{self.award_config.award_id}_{src.category_key}_{src_hash[7:15]}.bin"
                local_path = tmp_dir / filename
                local_path.write_bytes(raw_bytes)
                url_cache[src.url] = (local_path, src_hash)

            fetched.append(
                FetchedSource(
                    category_key=src.category_key,
                    url=src.url,
                    source_published_at=src.source_published_at,
                    source_hash=src_hash,
                    local_path=local_path,
                )
            )
        return fetched

    @abstractmethod
    def parse_global(
        self,
        fetched: FetchedSource,
        category: CategoryConfig,
    ) -> tuple[list[RawStationEntry], list[str]]:
        """Parse global station entries from a fetched source, returning (entries, warnings)."""
