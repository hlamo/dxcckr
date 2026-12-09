"""Validation gate for automated pipelines and manual CSV uploads (Section 5: B1-B6, W1-W4)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

from scrapers.core.callsign import (
    AliasCycleError,
    AliasResolver,
    CsvEncodingError,
    normalize_callsign,
    read_utf8_bom_csv,
)
from scrapers.core.models import AwardConfig, AwardLatestData, CategoryConfig

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

MANUAL_RECORDS_COLS = {
    "category_key",
    "callsign",
    "current_count",
    "total_count",
    "source_global_rank",
    "notes",
}

OVERRIDES_COLS = {
    "category_key",
    "callsign",
    "action",
    "current_count",
    "total_count",
    "source_global_rank",
    "applies_to_source_date",
    "expires_at",
    "notes",
    "updated_by",
    "updated_at",
}

BACKFILL_COLS = {
    "category_key",
    "callsign",
    "current_count",
    "total_count",
    "source_global_rank",
    "source_published_at",
    "evidence",
}


@dataclass
class ValidationResult:
    blocking_errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return len(self.blocking_errors) == 0


def _fmt_csv_error(
    code: str,
    path: Path,
    line_no: int,
    col: str,
    reason: str,
    example: Optional[str] = None,
) -> str:
    msg = f"[{code}] {path.as_posix()} Line {line_no}, 열 {col}: {reason}"
    if example:
        msg += f"\n  수정 예시: {example}"
    return msg


def _parse_optional_int(
    raw: str,
    code: str,
    path: Path,
    line_no: int,
    col: str,
    errors: list[str],
) -> tuple[bool, Optional[int]]:
    s = raw.strip()
    if not s:
        return True, None
    try:
        return True, int(s)
    except ValueError:
        errors.append(_fmt_csv_error(code, path, line_no, col, f"정수가 아닙니다 ('{s}')."))
        return False, None


def validate_award_latest(
    new_data: AwardLatestData,
    award_cfg: AwardConfig,
    prev_data: Optional[AwardLatestData] = None,
    force: bool = False,
    extra_warnings: Iterable[str] = (),
) -> ValidationResult:
    """Run B1-B5 and W2-W3 checks on a built AwardLatestData object."""
    errors: list[str] = []
    warnings: list[str] = list(extra_warnings)

    cat_cfg_map = {c.key: c for c in award_cfg.categories}
    prev_cat_map = {c.key: c for c in prev_data.categories} if prev_data else {}
    new_cat_keys = {c.key for c in new_data.categories}

    # B4: Category disappearance
    if not force and prev_data:
        for prev_key in prev_cat_map:
            if prev_key not in new_cat_keys:
                errors.append(f"[B4] {award_cfg.award_id}/{prev_key}: 기존 카테고리가 새 데이터에서 소멸되었습니다.")

    for cat in new_data.categories:
        cfg = cat_cfg_map.get(cat.key)
        if cfg is None:
            errors.append(f"[B1] {award_cfg.award_id}/{cat.key}: config/awards.json에 정의되지 않은 카테고리입니다.")
            continue

        seen_calls: set[str] = set()
        for rec in cat.records:
            # B2: Duplicate callsign within category
            if rec.callsign in seen_calls:
                errors.append(f"[B2] {award_cfg.award_id}/{cat.key}: 호출부호 '{rec.callsign}'이 중복되었습니다.")
            seen_calls.add(rec.callsign)

            # B1: has_current / has_total adherence
            if not cfg.has_current and rec.current_count is not None:
                errors.append(
                    f"[B1] {award_cfg.award_id}/{cat.key} {rec.callsign}: has_current=false이나 current_count({rec.current_count})가 있습니다."
                )
            if not cfg.has_total and rec.total_count is not None:
                errors.append(
                    f"[B1] {award_cfg.award_id}/{cat.key} {rec.callsign}: has_total=false이나 total_count({rec.total_count})가 있습니다."
                )

            # B3: Value range & current <= total
            if rec.current_count is not None and cfg.current_range:
                lo, hi = cfg.current_range
                if not (lo <= rec.current_count <= hi):
                    errors.append(
                        f"[B3] {award_cfg.award_id}/{cat.key} {rec.callsign}: current_count({rec.current_count})가 범위 [{lo}, {hi}]를 벗어났습니다."
                    )
            if rec.total_count is not None and cfg.total_range:
                lo, hi = cfg.total_range
                if not (lo <= rec.total_count <= hi):
                    errors.append(
                        f"[B3] {award_cfg.award_id}/{cat.key} {rec.callsign}: total_count({rec.total_count})가 범위 [{lo}, {hi}]를 벗어났습니다."
                    )
            if rec.current_count is not None and rec.total_count is not None:
                if rec.current_count > rec.total_count:
                    errors.append(
                        f"[B3] {award_cfg.award_id}/{cat.key} {rec.callsign}: current_count({rec.current_count}) > total_count({rec.total_count})."
                    )

            # W2: YoY current_count decrease
            if rec.yoy.current_delta is not None and rec.yoy.current_delta < 0:
                warnings.append(
                    f"[W2] {award_cfg.award_id}/{cat.key} {rec.callsign}: 전년 대비 current_count 감소 ({rec.yoy.prev_current_count} → {rec.current_count})."
                )

        # W3: 0 KR stations when world > 0
        if cat.total_world_stations > 0 and cat.kr_station_count == 0:
            warnings.append(f"[W3] {award_cfg.award_id}/{cat.key}: 세계 목록({cat.total_world_stations}건) 중 한국 호출부호가 0건입니다.")

        # B4 & B5 against previous data
        prev_cat = prev_cat_map.get(cat.key)
        if prev_cat and not force:
            # B4: >= 30% drop AND >= 10 drop
            if prev_cat.total_world_stations > 0:
                drop_w = prev_cat.total_world_stations - cat.total_world_stations
                if drop_w >= 10 and (drop_w / prev_cat.total_world_stations) >= 0.30:
                    errors.append(
                        f"[B4] {award_cfg.award_id}/{cat.key}: 세계 건수 급감 ({prev_cat.total_world_stations} → {cat.total_world_stations})."
                    )
            if prev_cat.kr_station_count > 0:
                drop_kr = prev_cat.kr_station_count - cat.kr_station_count
                if drop_kr >= 10 and (drop_kr / prev_cat.kr_station_count) >= 0.30:
                    errors.append(
                        f"[B4] {award_cfg.award_id}/{cat.key}: 한국 건수 급감 ({prev_cat.kr_station_count} → {cat.kr_station_count})."
                    )

            # B5: source_published_at regression
            if cat.source.source_published_at and prev_cat.source.source_published_at:
                if cat.source.source_published_at < prev_cat.source.source_published_at:
                    errors.append(
                        f"[B5] {award_cfg.award_id}/{cat.key}: 원본 기준일 역행 ({prev_cat.source.source_published_at} → {cat.source.source_published_at})."
                    )

    return ValidationResult(blocking_errors=errors, warnings=warnings)


def validate_manual_records_csv(
    csv_path: Path | str,
    award_cfg: AwardConfig,
) -> ValidationResult:
    """Validate manual_inputs/awards/{award_id}/records.csv with line-level diagnostics."""
    p = Path(csv_path)
    errors: list[str] = []

    lower_name = p.name.lower()
    if "_view.csv" in lower_name:
        errors.append(f"[B1] {p.as_posix()} Line 1: 조회용 CSV(_view.csv)는 업로드할 수 없습니다.")
        return ValidationResult(blocking_errors=errors)
    if "_profile.csv" in lower_name:
        errors.append(f"[B1] {p.as_posix()} Line 1: 프로필 CSV(_profile.csv)는 업로드할 수 없습니다.")
        return ValidationResult(blocking_errors=errors)

    try:
        rows = read_utf8_bom_csv(p)
    except CsvEncodingError as exc:
        errors.append(str(exc))
        return ValidationResult(blocking_errors=errors)

    if not rows:
        return ValidationResult(blocking_errors=[])

    actual_cols = set(rows[0][1].keys())
    missing_cols = sorted(MANUAL_RECORDS_COLS - actual_cols)
    if missing_cols:
        errors.append(
            _fmt_csv_error(
                "B1",
                p,
                1,
                ",".join(missing_cols),
                f"필수 열이 누락되었습니다: {missing_cols}",
                "category_key,callsign,current_count,total_count,source_global_rank,notes",
            )
        )
        return ValidationResult(blocking_errors=errors)

    cat_map = {c.key: c for c in award_cfg.categories}
    seen: set[tuple[str, str]] = set()

    for line_no, row in rows:
        cat_key = (row.get("category_key") or "").strip()
        raw_call = (row.get("callsign") or "").strip()

        if cat_key not in cat_map:
            errors.append(
                _fmt_csv_error("B1", p, line_no, "category_key", f"알 수 없는 카테고리 '{cat_key}'입니다.")
            )
            continue
        cfg = cat_map[cat_key]

        if not raw_call:
            errors.append(_fmt_csv_error("B1", p, line_no, "callsign", "호출부호가 비어 있습니다."))
            continue
        norm_call = normalize_callsign(raw_call)

        if (cat_key, norm_call) in seen:
            errors.append(
                _fmt_csv_error("B2", p, line_no, "callsign", f"카테고리 '{cat_key}' 내 호출부호 '{norm_call}'가 중복되었습니다.")
            )
        seen.add((cat_key, norm_call))

        ok_cur, cur_val = _parse_optional_int(row.get("current_count") or "", "B1", p, line_no, "current_count", errors)
        ok_tot, tot_val = _parse_optional_int(row.get("total_count") or "", "B1", p, line_no, "total_count", errors)
        _parse_optional_int(row.get("source_global_rank") or "", "B1", p, line_no, "source_global_rank", errors)

        if ok_cur and cur_val is not None:
            if not cfg.has_current:
                errors.append(
                    _fmt_csv_error("B1", p, line_no, "current_count", f"'{cat_key}'는 current_count를 지원하지 않습니다.")
                )
            elif cfg.current_range and not (cfg.current_range[0] <= cur_val <= cfg.current_range[1]):
                lo, hi = cfg.current_range
                errors.append(
                    _fmt_csv_error(
                        "B3",
                        p,
                        line_no,
                        "current_count",
                        f"값 {cur_val}이 범위 [{lo}, {hi}]를 벗어났습니다.",
                        f"{cat_key},{norm_call},{min(hi, max(lo, 100))},,,",
                    )
                )

        if ok_tot and tot_val is not None:
            if not cfg.has_total:
                errors.append(
                    _fmt_csv_error("B1", p, line_no, "total_count", f"'{cat_key}'는 total_count를 지원하지 않습니다.")
                )
            elif cfg.total_range and not (cfg.total_range[0] <= tot_val <= cfg.total_range[1]):
                lo, hi = cfg.total_range
                errors.append(
                    _fmt_csv_error("B3", p, line_no, "total_count", f"값 {tot_val}이 범위 [{lo}, {hi}]를 벗어났습니다.")
                )

        if ok_cur and ok_tot and cur_val is not None and tot_val is not None and cur_val > tot_val:
            errors.append(
                _fmt_csv_error(
                    "B3",
                    p,
                    line_no,
                    "current_count",
                    f"current_count({cur_val})가 total_count({tot_val})보다 큽니다.",
                    f"{cat_key},{norm_call},{tot_val},{tot_val},,",
                )
            )

    return ValidationResult(blocking_errors=errors)


def validate_overrides_csv(csv_path: Path | str, award_cfg: AwardConfig) -> ValidationResult:
    """Validate manual_inputs/overrides/{award_id}.csv."""
    p = Path(csv_path)
    errors: list[str] = []

    try:
        rows = read_utf8_bom_csv(p)
    except CsvEncodingError as exc:
        return ValidationResult(blocking_errors=[str(exc)])

    if not rows:
        return ValidationResult(blocking_errors=[])

    actual_cols = set(rows[0][1].keys())
    missing_cols = sorted(OVERRIDES_COLS - actual_cols)
    if missing_cols:
        errors.append(_fmt_csv_error("B1", p, 1, ",".join(missing_cols), f"필수 열 누락: {missing_cols}"))
        return ValidationResult(blocking_errors=errors)

    cat_map = {c.key: c for c in award_cfg.categories}
    for line_no, row in rows:
        cat_key = (row.get("category_key") or "").strip()
        call = (row.get("callsign") or "").strip()
        action = (row.get("action") or "").strip().lower()

        if cat_key not in cat_map:
            errors.append(_fmt_csv_error("B1", p, line_no, "category_key", f"알 수 없는 카테고리 '{cat_key}'"))
            continue
        if not call:
            errors.append(_fmt_csv_error("B1", p, line_no, "callsign", "호출부호가 비어 있습니다."))
        if action not in ("upsert", "exclude"):
            errors.append(_fmt_csv_error("B1", p, line_no, "action", f"action은 upsert 또는 exclude여야 합니다 ('{action}')."))

        for dcol in ("applies_to_source_date", "expires_at", "updated_at"):
            dval = (row.get(dcol) or "").strip()
            if dval and not DATE_RE.match(dval):
                errors.append(_fmt_csv_error("B1", p, line_no, dcol, f"날짜 형식이 YYYY-MM-DD가 아닙니다 ('{dval}')."))

        ok_cur, cur_val = _parse_optional_int(row.get("current_count") or "", "B1", p, line_no, "current_count", errors)
        ok_tot, tot_val = _parse_optional_int(row.get("total_count") or "", "B1", p, line_no, "total_count", errors)
        if ok_cur and ok_tot and cur_val is not None and tot_val is not None and cur_val > tot_val:
            errors.append(_fmt_csv_error("B3", p, line_no, "current_count", f"current_count({cur_val}) > total_count({tot_val})"))

    return ValidationResult(blocking_errors=errors)


def validate_backfill_csv(csv_path: Path | str, award_cfg: AwardConfig) -> ValidationResult:
    """Validate manual_inputs/annual_backfill/{award_id}/{YYYY}.csv."""
    p = Path(csv_path)
    errors: list[str] = []

    try:
        rows = read_utf8_bom_csv(p)
    except CsvEncodingError as exc:
        return ValidationResult(blocking_errors=[str(exc)])

    if not rows:
        return ValidationResult(blocking_errors=[])

    actual_cols = set(rows[0][1].keys())
    missing_cols = sorted(BACKFILL_COLS - actual_cols)
    if missing_cols:
        errors.append(_fmt_csv_error("B1", p, 1, ",".join(missing_cols), f"필수 열 누락: {missing_cols}"))
        return ValidationResult(blocking_errors=errors)

    cat_map = {c.key: c for c in award_cfg.categories}
    seen: set[tuple[str, str]] = set()

    for line_no, row in rows:
        cat_key = (row.get("category_key") or "").strip()
        raw_call = (row.get("callsign") or "").strip()
        pub_date = (row.get("source_published_at") or "").strip()

        if cat_key not in cat_map:
            errors.append(_fmt_csv_error("B1", p, line_no, "category_key", f"알 수 없는 카테고리 '{cat_key}'"))
            continue
        cfg = cat_map[cat_key]

        if not raw_call:
            errors.append(_fmt_csv_error("B1", p, line_no, "callsign", "호출부호가 비어 있습니다."))
            continue
        norm_call = normalize_callsign(raw_call)
        if (cat_key, norm_call) in seen:
            errors.append(_fmt_csv_error("B2", p, line_no, "callsign", f"중복 호출부호 '{norm_call}'"))
        seen.add((cat_key, norm_call))

        if pub_date and not DATE_RE.match(pub_date):
            errors.append(_fmt_csv_error("B1", p, line_no, "source_published_at", f"날짜 형식 오류 ('{pub_date}')"))

        ok_cur, cur_val = _parse_optional_int(row.get("current_count") or "", "B1", p, line_no, "current_count", errors)
        ok_tot, tot_val = _parse_optional_int(row.get("total_count") or "", "B1", p, line_no, "total_count", errors)

        if ok_cur and cur_val is not None and not cfg.has_current:
            errors.append(_fmt_csv_error("B1", p, line_no, "current_count", f"'{cat_key}'는 current_count 미지원"))
        if ok_tot and tot_val is not None and not cfg.has_total:
            errors.append(_fmt_csv_error("B1", p, line_no, "total_count", f"'{cat_key}'는 total_count 미지원"))
        if ok_cur and ok_tot and cur_val is not None and tot_val is not None and cur_val > tot_val:
            errors.append(_fmt_csv_error("B3", p, line_no, "current_count", f"current_count({cur_val}) > total_count({tot_val})"))

    return ValidationResult(blocking_errors=errors)


def validate_aliases_csv(csv_path: Path | str) -> ValidationResult:
    p = Path(csv_path)
    if not p.exists():
        return ValidationResult()
    try:
        AliasResolver.from_csv(p)
        return ValidationResult()
    except (CsvEncodingError, AliasCycleError) as exc:
        return ValidationResult(blocking_errors=[str(exc)])
