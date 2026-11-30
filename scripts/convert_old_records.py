"""Convert 2010-2025 historical Excel files in old-records/ to annual_backfill CSVs."""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import openpyxl

from scrapers.core.callsign import is_korean_callsign, normalize_callsign

OLD_RECORDS_DIR = Path("old-records")
BACKFILL_DIR = Path("manual_inputs/annual_backfill")

BAND_KEYS = {"160M", "80M", "40M", "30M", "20M", "17M", "15M", "12M", "10M", "6M"}
ENG_DATE_RE = re.compile(r"(\d{4})-([A-Za-z]{3})-(\d{1,2})")
KOR_DATE_RE = re.compile(r"(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일")
MAX_DXCC_RE = re.compile(r"현존\s*DXCC\s*=\s*(\d{3})")


def _to_int(v: Any) -> Optional[int]:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(v)
    s = str(v).strip()
    if s.isdigit():
        return int(s)
    return None


def _clean_call(v: Any) -> Optional[str]:
    if v is None:
        return None
    s = str(v).strip().upper()
    if not s or s in ("CALLSIGN", "없음", "-", "*"):
        return None
    norm = normalize_callsign(s)
    if not norm or not is_korean_callsign(norm):
        return None
    return norm


def _extract_date_and_cutoff(ws_rows: list[tuple[Any, ...]]) -> tuple[Optional[str], int]:
    pub_date: Optional[str] = None
    max_dxcc = 340
    for row in ws_rows[:10]:
        for cell in row:
            if cell is None:
                continue
            s = str(cell).strip()
            if not pub_date:
                m_eng = ENG_DATE_RE.search(s)
                if m_eng:
                    try:
                        pub_date = datetime.strptime(
                            f"{m_eng.group(1)}-{m_eng.group(2)}-{m_eng.group(3)}", "%Y-%b-%d"
                        ).strftime("%Y-%m-%d")
                    except ValueError:
                        pass
                m_kor = KOR_DATE_RE.search(s)
                if m_kor:
                    pub_date = f"{int(m_kor.group(1)):04d}-{int(m_kor.group(2)):02d}-{int(m_kor.group(3)):02d}"
            m_dx = MAX_DXCC_RE.search(s)
            if m_dx:
                max_dxcc = int(m_dx.group(1))
    return pub_date, max_dxcc - 9


def _add_record(
    store: dict[str, dict[str, tuple[Optional[int], Optional[int]]]],
    cat_key: str,
    call: str,
    cur: Optional[int],
    tot: Optional[int],
    rank_metric: str,
    warnings: list[str],
) -> None:
    cat_map = store.setdefault(cat_key, {})
    if call not in cat_map:
        cat_map[call] = (cur, tot)
        return
    old_cur, old_tot = cat_map[call]
    new_score = (cur if rank_metric == "current" else tot) or -1
    old_score = (old_cur if rank_metric == "current" else old_tot) or -1
    warnings.append(f"중복 호출부호 병합 [{cat_key}] {call}: ({old_cur},{old_tot}) vs ({cur},{tot})")
    if new_score > old_score:
        cat_map[call] = (cur, tot)


def parse_format_a(
    wb: openpyxl.Workbook,
    year: int,
    warnings: list[str],
) -> tuple[dict[str, dict[str, tuple[Optional[int], Optional[int]]]], str, list[str]]:
    """Parse 2010-2022 Format A Excel workbook."""
    store: dict[str, dict[str, tuple[Optional[int], Optional[int]]]] = {}
    excluded: list[str] = []

    mode_rows = list(wb["Mode별"].iter_rows(values_only=True))
    pub_date, hr_cutoff = _extract_date_and_cutoff(mode_rows)
    if not pub_date:
        pub_date = f"{year}-12-31"

    # 1. Mode별
    hdr_row_idx = None
    col_map: dict[str, int] = {}
    for r_i, row in enumerate(mode_rows[:12]):
        row_map: dict[str, int] = {}
        for c_i, v in enumerate(row):
            if v is None:
                continue
            s = str(v).strip().upper()
            if s == "MIXED":
                row_map["mixed"] = c_i
            elif s == "PHONE":
                row_map["phone"] = c_i
            elif s == "CW":
                row_map["cw"] = c_i
            elif s in ("DIGITAL", "RTTY"):
                row_map["rtty"] = c_i
        if "mixed" in row_map and "phone" in row_map:
            hdr_row_idx = r_i
            col_map = row_map
            break

    if hdr_row_idx is not None:
        for row in mode_rows[hdr_row_idx + 1 :]:
            for cat_key, c_i in col_map.items():
                raw_call = row[c_i] if c_i < len(row) else None
                if raw_call is None or str(raw_call).strip() == "":
                    continue
                call = _clean_call(raw_call)
                if not call:
                    s_raw = str(raw_call).strip()
                    if s_raw not in ("없음", "*"):
                        excluded.append(f"{year}/{cat_key}: {s_raw}")
                    continue
                tot = _to_int(row[c_i + 1]) if c_i + 1 < len(row) else None
                if tot is not None:
                    _add_record(store, cat_key, call, None, tot, "total", warnings)

                if cat_key in ("mixed", "phone", "cw"):
                    cur = _to_int(row[c_i + 2]) if c_i + 2 < len(row) else None
                    if cur is not None and cur >= hr_cutoff and tot is not None and cur <= tot:
                        _add_record(store, f"{cat_key}_hr", call, cur, tot, "current", warnings)

    # 2. Band별 (dynamic cell scan so 160m/6m stacked vertically or horizontally both work)
    band_rows = list(wb["Band별"].iter_rows(values_only=True))
    band_headers: list[tuple[int, int, str]] = []
    for r_i, row in enumerate(band_rows):
        for c_i, v in enumerate(row):
            if v is None:
                continue
            s = str(v).strip().upper()
            if s in BAND_KEYS:
                band_headers.append((r_i, c_i, s.lower()))

    band_header_positions = {(r_i, c_i) for r_i, c_i, _ in band_headers}
    for start_r, c_i, b_key in band_headers:
        for r_i in range(start_r + 1, len(band_rows)):
            if (r_i, c_i) in band_header_positions:
                break
            row = band_rows[r_i]
            raw_call = row[c_i] if c_i < len(row) else None
            tot = _to_int(row[c_i + 1]) if c_i + 1 < len(row) else None
            if raw_call is None and tot is None:
                break
            if raw_call is None or tot is None:
                continue
            call = _clean_call(raw_call)
            if not call:
                excluded.append(f"{year}/{b_key}: {raw_call}")
                continue
            _add_record(store, b_key, call, None, tot, "total", warnings)

    # 3. 챌린지
    chal_rows = list(wb["챌린지"].iter_rows(values_only=True))
    chal_hdr_r = None
    chal_c = 1
    for r_i, row in enumerate(chal_rows[:10]):
        for c_i, v in enumerate(row):
            if v is not None and str(v).strip().upper() == "CHALLENGE":
                chal_hdr_r = r_i
                chal_c = c_i
                break
        if chal_hdr_r is not None:
            break

    if chal_hdr_r is not None:
        for row in chal_rows[chal_hdr_r + 1 :]:
            raw_call = row[chal_c] if chal_c < len(row) else None
            cur = _to_int(row[chal_c + 1]) if chal_c + 1 < len(row) else None
            if raw_call is None or cur is None:
                continue
            call = _clean_call(raw_call)
            if not call:
                excluded.append(f"{year}/challenge: {raw_call}")
                continue
            _add_record(store, "challenge", call, cur, None, "current", warnings)

    return store, pub_date, excluded


def parse_format_b(
    wb: openpyxl.Workbook,
    year: int,
    warnings: list[str],
) -> tuple[
    dict[str, dict[str, tuple[Optional[int], Optional[int]]]],
    dict[str, dict[str, tuple[Optional[int], Optional[int]]]],
    str,
    list[str],
]:
    """Parse 2023/2025 Format B Excel workbook. Returns (dxcc_store, vucc_store, pub_date, excluded)."""
    dxcc_store: dict[str, dict[str, tuple[Optional[int], Optional[int]]]] = {}
    vucc_store: dict[str, dict[str, tuple[Optional[int], Optional[int]]]] = {}
    excluded: list[str] = []

    mode_rows = list(wb["MODE"].iter_rows(values_only=True))
    pub_date, _ = _extract_date_and_cutoff(mode_rows)
    if not pub_date:
        pub_date = f"{year}-12-31"

    # 1. HR&CHALL
    hr_rows = list(wb["HR&CHALL"].iter_rows(values_only=True))
    hr_blocks: list[tuple[int, str]] = []
    for c_i, v in enumerate(hr_rows[1]):
        if v is None:
            continue
        s = str(v).strip().upper()
        if "HONOR" in s and ("MIX" in s):
            hr_blocks.append((c_i, "mixed_hr"))
        elif "HONOR" in s and ("PHONE" in s or "PONE" in s):
            hr_blocks.append((c_i, "phone_hr"))
        elif "HONOR" in s and "CW" in s:
            hr_blocks.append((c_i, "cw_hr"))
        elif "CHALLENGE" in s:
            hr_blocks.append((c_i, "challenge"))

    for idx, (c_start, cat_key) in enumerate(hr_blocks):
        c_end = hr_blocks[idx + 1][0] if idx + 1 < len(hr_blocks) else len(hr_rows[2]) + 5
        # Find Callsign column in row 2 (0-based)
        call_col = None
        for c_i in range(c_start, min(c_end, len(hr_rows[2]))):
            hv = hr_rows[2][c_i]
            if hv is not None and "CALLSIGN" in str(hv).strip().upper():
                call_col = c_i
                break
        if call_col is None:
            continue

        for row in hr_rows[3:]:
            if call_col >= len(row):
                continue
            raw_call = row[call_col]
            if raw_call is None or str(raw_call).strip() == "":
                continue
            call = _clean_call(raw_call)
            if not call:
                excluded.append(f"{year}/{cat_key}: {raw_call}")
                continue
            if cat_key == "challenge":
                # In 5-col challenge block: [No, prev_yr, curr_yr, UP, Callsign]
                cur = _to_int(row[call_col - 2]) if call_col - 2 >= 0 else None
                if cur is not None:
                    _add_record(dxcc_store, "challenge", call, cur, None, "current", warnings)
            else:
                # In 4-col HR block: [No, Entity(cur), DELETE(tot), Callsign]
                cur = _to_int(row[call_col - 2]) if call_col - 2 >= 0 else None
                tot = _to_int(row[call_col - 1]) if call_col - 1 >= 0 else None
                if cur is not None and tot is not None:
                    _add_record(dxcc_store, cat_key, call, cur, tot, "current", warnings)

    # 2. MODE (multi-column horizontal blocks per category; No == 1 on R4 starts next category)
    mode_cat_starts: list[tuple[int, str]] = []
    for c_i, v in enumerate(mode_rows[1]):
        if v is None:
            continue
        s = str(v).strip().upper()
        if "MIX" in s:
            mode_cat_starts.append((c_i, "mixed"))
        elif "PHONE" in s or "PONE" in s:
            mode_cat_starts.append((c_i, "phone"))
        elif "CW" in s:
            mode_cat_starts.append((c_i, "cw"))
        elif "DIG" in s or "RTTY" in s:
            mode_cat_starts.append((c_i, "rtty"))

    mode_sub_hdr = mode_rows[2]
    mode_first_data = mode_rows[3] if len(mode_rows) > 3 else ()
    cat_cursor = -1
    for c_i, hv in enumerate(mode_sub_hdr):
        if hv is None or "CALLSIGN" not in str(hv).strip().upper():
            continue
        no_col = c_i - 2
        ent_col = c_i - 1
        if no_col >= 0 and no_col < len(mode_first_data) and _to_int(mode_first_data[no_col]) == 1:
            cat_cursor += 1
        if cat_cursor < 0 or cat_cursor >= len(mode_cat_starts):
            continue
        cat_key = mode_cat_starts[cat_cursor][1]
        for row in mode_rows[3:]:
            if c_i >= len(row) or row[c_i] is None:
                continue
            call = _clean_call(row[c_i])
            if not call:
                excluded.append(f"{year}/{cat_key}: {row[c_i]}")
                continue
            tot = _to_int(row[ent_col])
            if tot is not None:
                _add_record(dxcc_store, cat_key, call, None, tot, "total", warnings)

    # 3. BAND (+ 2025 VUCC)
    band_rows = list(wb["BAND"].iter_rows(values_only=True))
    band_hdr_row = band_rows[2]  # R3
    band_sub_row = band_rows[3]  # R4

    band_starts: list[tuple[int, str]] = []
    for c_i, v in enumerate(band_hdr_row):
        if v is None:
            continue
        s = str(v).strip().upper()
        if s in BAND_KEYS:
            band_starts.append((c_i, s.lower()))
        elif "VUCC" in s:
            band_starts.append((c_i, "vucc_50m"))

    for c_i, hv in enumerate(band_sub_row):
        if hv is None or "CALLSIGN" not in str(hv).strip().upper():
            continue
        ent_col = c_i - 1
        # Map this [No, Entity, Callsign] triplet to nearest band_start <= ent_col + 1
        matching = [bs for bs in band_starts if bs[0] <= c_i]
        if not matching:
            continue
        cat_key = matching[-1][1]

        for row in band_rows[4:]:
            if c_i >= len(row) or row[c_i] is None:
                continue
            call = _clean_call(row[c_i])
            if not call:
                excluded.append(f"{year}/{cat_key}: {row[c_i]}")
                continue
            val = _to_int(row[ent_col])
            if val is None:
                continue
            if cat_key == "vucc_50m":
                _add_record(vucc_store, "vucc_50m", call, val, None, "current", warnings)
            else:
                _add_record(dxcc_store, cat_key, call, None, val, "total", warnings)

    return dxcc_store, vucc_store, pub_date, excluded


def write_backfill_files(
    award_id: str,
    year: int,
    store: dict[str, dict[str, tuple[Optional[int], Optional[int]]]],
    pub_date: str,
    source_filename: str,
) -> Path:
    out_dir = BACKFILL_DIR / award_id
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / f"{year}.csv"
    meta_path = out_dir / f"{year}.meta.json"

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([
        "category_key",
        "callsign",
        "current_count",
        "total_count",
        "source_global_rank",
        "source_published_at",
        "evidence",
    ])

    world_counts: dict[str, int] = {}
    for cat_key, stations in store.items():
        if not stations:
            continue
        world_counts[cat_key] = len(stations)
        # Sort deterministically by score desc, callsign asc
        sorted_items = sorted(
            stations.items(),
            key=lambda kv: (-((kv[1][0] if kv[1][0] is not None else kv[1][1]) or 0), kv[0]),
        )
        for call, (cur, tot) in sorted_items:
            writer.writerow([
                cat_key,
                call,
                "" if cur is None else cur,
                "" if tot is None else tot,
                "",
                pub_date,
                f"{source_filename} ({pub_date})",
            ])

    csv_path.write_text(buf.getvalue(), encoding="utf-8-sig", newline="")
    meta = {
        "world": world_counts,
        "reason": f"{year}년 연말 기준선 초기 백필 ({source_filename})",
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return csv_path


def main() -> None:
    files = sorted(OLD_RECORDS_DIR.glob("*.xlsx"))
    all_warnings: list[str] = []
    all_excluded: list[str] = []

    for f in files:
        year = int(f.name[:4])
        wb = openpyxl.load_workbook(f, data_only=True, read_only=True)
        try:
            if "Mode별" in wb.sheetnames:
                dxcc_store, pub_date, excluded = parse_format_a(wb, year, all_warnings)
                vucc_store: dict = {}
            else:
                dxcc_store, vucc_store, pub_date, excluded = parse_format_b(wb, year, all_warnings)
        finally:
            wb.close()

        all_excluded.extend(excluded)
        dxcc_csv = write_backfill_files("dxcc", year, dxcc_store, pub_date, f.name)
        total_dxcc = sum(len(v) for v in dxcc_store.values())
        print(f"[DXCC {year}] pub={pub_date} cats={len(dxcc_store)} rows={total_dxcc} -> {dxcc_csv.as_posix()}")

        if vucc_store:
            vucc_csv = write_backfill_files("vucc", year, vucc_store, pub_date, f.name)
            total_vucc = sum(len(v) for v in vucc_store.values())
            print(f"[VUCC {year}] pub={pub_date} cats={len(vucc_store)} rows={total_vucc} -> {vucc_csv.as_posix()}")

    if all_warnings:
        print(f"\nWarnings ({len(all_warnings)}):")
        for w in all_warnings[:20]:
            print(" ", w)
    if all_excluded:
        print(f"\nExcluded non-KR callsigns ({len(all_excluded)}):")
        for ex in sorted(set(all_excluded)):
            print(" ", ex)


if __name__ == "__main__":
    main()
