"""Manual CSV award adapter (Section 3.7.1)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from scrapers.adapters.base import BaseAdapter, DiscoveredSource, FetchedSource, PoliteHttpClient
from scrapers.core.callsign import normalize_callsign, read_utf8_bom_csv
from scrapers.core.models import AwardConfig, CategoryConfig, RawStationEntry, sha256_prefixed

REQUIRED_MANUAL_COLUMNS = {
    "category_key",
    "callsign",
    "current_count",
    "total_count",
    "source_global_rank",
    "notes",
}


class ManualCsvError(ValueError):
    """Raised on B1 format/schema errors in manual CSV inputs."""


class ManualCsvAdapter(BaseAdapter):
    """Generic adapter for manually curated CSV awards (e.g. KDN)."""

    def __init__(
        self,
        award_config: AwardConfig,
        manual_inputs_dir: Path | str = "manual_inputs",
        http_client: Optional[PoliteHttpClient] = None,
    ) -> None:
        super().__init__(award_config, http_client=http_client)
        self.award_dir = Path(manual_inputs_dir) / "awards" / award_config.award_id

    def discover(self) -> list[DiscoveredSource]:
        meta_path = self.award_dir / "meta.json"
        records_path = self.award_dir / "records.csv"
        if not meta_path.exists() or not records_path.exists():
            return []

        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        pub_date = meta.get("source_published_at")
        src_url = meta.get("source_url", "")
        return [
            DiscoveredSource(
                category_key=cat.key,
                url=src_url or records_path.as_posix(),
                source_published_at=pub_date,
                title=cat.label,
            )
            for cat in self.award_config.categories
        ]

    def fetch(self, sources: list[DiscoveredSource], tmp_dir: Path) -> list[FetchedSource]:
        records_path = self.award_dir / "records.csv"
        raw_bytes = records_path.read_bytes()
        src_hash = sha256_prefixed(raw_bytes)
        return [
            FetchedSource(
                category_key=src.category_key,
                url=src.url,
                source_published_at=src.source_published_at,
                source_hash=src_hash,
                local_path=records_path,
            )
            for src in sources
        ]

    def parse_global(
        self,
        fetched: FetchedSource,
        category: CategoryConfig,
    ) -> tuple[list[RawStationEntry], list[str]]:
        if fetched.local_path is None:
            raise ValueError("FetchedSource.local_path is required")
        csv_path = fetched.local_path
        lower_name = csv_path.name.lower()
        if "_view.csv" in lower_name:
            raise ManualCsvError(
                f"[B1] {csv_path.as_posix()}: 조회용 CSV(_view.csv)는 업로드할 수 없습니다."
            )
        if "_profile.csv" in lower_name:
            raise ManualCsvError(
                f"[B1] {csv_path.as_posix()}: 프로필 CSV(_profile.csv)는 업로드할 수 없습니다."
            )

        rows = read_utf8_bom_csv(csv_path)
        if rows:
            actual_cols = set(rows[0][1].keys())
            missing = REQUIRED_MANUAL_COLUMNS - actual_cols
            if missing:
                raise ManualCsvError(
                    f"[B1] {csv_path.as_posix()} Line 1: 필수 열이 누락되었습니다: {sorted(missing)}"
                )

        entries: list[RawStationEntry] = []
        warnings: list[str] = []

        for line_no, row in rows:
            cat_key = (row.get("category_key") or "").strip()
            if cat_key != category.key:
                continue

            raw_call = (row.get("callsign") or "").strip()
            if not raw_call:
                raise ManualCsvError(
                    f"[B1] {csv_path.as_posix()} Line {line_no}, 열 callsign: 호출부호가 비어 있습니다."
                )

            cur_str = (row.get("current_count") or "").strip()
            tot_str = (row.get("total_count") or "").strip()
            sgr_str = (row.get("source_global_rank") or "").strip()
            notes = (row.get("notes") or "").strip() or None

            cur_val = int(cur_str) if cur_str else None
            tot_val = int(tot_str) if tot_str else None
            sgr_val = int(sgr_str) if sgr_str else None

            if cur_val is not None and not category.has_current:
                raise ManualCsvError(
                    f"[B1] {csv_path.as_posix()} Line {line_no}, 열 current_count: "
                    f"'{category.key}' 카테고리는 current_count를 지원하지 않습니다."
                )
            if tot_val is not None and not category.has_total:
                raise ManualCsvError(
                    f"[B1] {csv_path.as_posix()} Line {line_no}, 열 total_count: "
                    f"'{category.key}' 카테고리는 total_count를 지원하지 않습니다."
                )

            norm_call = normalize_callsign(raw_call)
            entries.append(
                RawStationEntry(
                    raw_token=raw_call,
                    callsign=norm_call,
                    current_count=cur_val,
                    total_count=tot_val,
                    source_global_rank=sgr_val,
                    data_origin="manual_award",
                    notes=notes,
                )
            )

        return entries, warnings
