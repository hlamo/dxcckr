"""Administrator CLI: export / validate / freeze / backfill / timeline."""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from scrapers.core.baseline import KST, backfill_annual_baseline, freeze_annual_baseline
from scrapers.core.callsign import AliasResolver
from scrapers.core.config import load_awards_config
from scrapers.core.override import load_optouts_csv
from scrapers.core.timeline import build_timeline, save_timeline
from scrapers.core.validator import (
    ValidationResult,
    validate_aliases_csv,
    validate_backfill_csv,
    validate_manual_records_csv,
    validate_overrides_csv,
)


def export_records_csv(award_id: str, base_dir: Path = Path("."), output: Optional[Path] = None) -> Path:
    """Export manual_inputs/awards/{award_id}/records.csv in exact round-trip schema."""
    src_csv = base_dir / "manual_inputs" / "awards" / award_id / "records.csv"
    out_path = output or (base_dir / "tmp" / f"{award_id}_records_export.csv")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if src_csv.exists():
        content = src_csv.read_text(encoding="utf-8-sig")
        out_path.write_text(content, encoding="utf-8-sig", newline="")
        return out_path

    # Fallback from latest.json if manual records.csv does not exist
    latest_path = base_dir / "public" / "data" / award_id / "latest.json"
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["category_key", "callsign", "current_count", "total_count", "source_global_rank", "notes"])
    if latest_path.exists():
        raw = json.loads(latest_path.read_text(encoding="utf-8"))
        for cat in raw.get("categories", []):
            for rec in cat.get("records", []):
                writer.writerow([
                    cat["key"],
                    rec["callsign"],
                    "" if rec.get("current_count") is None else rec["current_count"],
                    "" if rec.get("total_count") is None else rec["total_count"],
                    "" if rec.get("source_global_rank") is None else rec["source_global_rank"],
                    rec.get("notes") or "",
                ])
    out_path.write_text(buf.getvalue(), encoding="utf-8-sig", newline="")
    return out_path


def export_overrides_template(award_id: str, base_dir: Path = Path("."), output: Optional[Path] = None) -> Path:
    """Export current KR records as an overrides CSV template with blank action."""
    latest_path = base_dir / "public" / "data" / award_id / "latest.json"
    out_path = output or (base_dir / "tmp" / f"{award_id}_overrides_template.csv")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([
        "category_key", "callsign", "action", "current_count", "total_count",
        "source_global_rank", "applies_to_source_date", "expires_at",
        "notes", "updated_by", "updated_at",
    ])
    if latest_path.exists():
        raw = json.loads(latest_path.read_text(encoding="utf-8"))
        for cat in raw.get("categories", []):
            pub_date = (cat.get("source") or {}).get("source_published_at") or ""
            for rec in cat.get("records", []):
                writer.writerow([
                    cat["key"],
                    rec["callsign"],
                    "",
                    "" if rec.get("current_count") is None else rec["current_count"],
                    "" if rec.get("total_count") is None else rec["total_count"],
                    "" if rec.get("source_global_rank") is None else rec["source_global_rank"],
                    pub_date,
                    "",
                    "",
                    "",
                    "",
                ])
    out_path.write_text(buf.getvalue(), encoding="utf-8-sig", newline="")
    return out_path


def export_view_csv(award_id: str, base_dir: Path = Path("."), output: Optional[Path] = None) -> Path:
    """Export read-only view CSV ({award_id}_{YYYYMMDD}_view.csv) with yearly history."""
    today_str = datetime.now(KST).strftime("%Y%m%d")
    out_path = output or (base_dir / "tmp" / f"{award_id}_{today_str}_view.csv")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    tl_path = base_dir / "public" / "data" / award_id / "timeline.json"
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")

    if not tl_path.exists():
        writer.writerow(["notice", "데이터가 없습니다 (조회용 CSV - 업로드 불가)"])
        out_path.write_text(buf.getvalue(), encoding="utf-8-sig", newline="")
        return out_path

    tl = json.loads(tl_path.read_text(encoding="utf-8"))
    years = [str(y) for y in tl.get("years", [])]
    header = ["category_key", "callsign", "latest_kr_rank", "latest_cur", "latest_tot"]
    for y in years:
        header.extend([f"{y}_cur", f"{y}_tot", f"{y}_kr"])
    writer.writerow(header)

    for cat_key, stations in tl.get("categories", {}).items():
        for call, data in stations.items():
            lat = data.get("latest") or {}
            row = [
                cat_key,
                call,
                lat.get("kr", ""),
                "" if lat.get("cur") is None else lat.get("cur"),
                "" if lat.get("tot") is None else lat.get("tot"),
            ]
            for y in years:
                yd = data.get(y) or {}
                row.extend([
                    "" if yd.get("cur") is None else yd.get("cur"),
                    "" if yd.get("tot") is None else yd.get("tot"),
                    yd.get("kr", ""),
                ])
            writer.writerow(row)

    out_path.write_text(buf.getvalue(), encoding="utf-8-sig", newline="")
    return out_path


def validate_path(csv_path: Path, base_dir: Path = Path(".")) -> ValidationResult:
    """Validate a specific manual_inputs CSV file by inferring award and type from path."""
    cfg = load_awards_config(base_dir / "config" / "awards.json")
    award_map = {a.award_id: a for a in cfg.awards}
    parts = csv_path.as_posix().split("/")

    if csv_path.name == "callsign_aliases.csv":
        return validate_aliases_csv(csv_path)

    if "overrides" in parts:
        aid = csv_path.stem
        if aid not in award_map:
            return ValidationResult(blocking_errors=[f"[B1] 알 수 없는 어워드 '{aid}'"])
        return validate_overrides_csv(csv_path, award_map[aid])

    if "awards" in parts:
        idx = parts.index("awards")
        aid = parts[idx + 1] if idx + 1 < len(parts) else ""
        if aid not in award_map:
            return ValidationResult(blocking_errors=[f"[B1] 알 수 없는 어워드 '{aid}'"])
        return validate_manual_records_csv(csv_path, award_map[aid])

    if "annual_backfill" in parts:
        idx = parts.index("annual_backfill")
        aid = parts[idx + 1] if idx + 1 < len(parts) else ""
        if aid not in award_map:
            return ValidationResult(blocking_errors=[f"[B1] 알 수 없는 어워드 '{aid}'"])
        return validate_backfill_csv(csv_path, award_map[aid])

    return ValidationResult(blocking_errors=[f"[B1] 알 수 없는 경로 형식입니다: {csv_path.as_posix()}"])


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="AwardRankWeb Administrator CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_exp = sub.add_parser("export")
    p_exp.add_argument("--award", required=True)
    p_exp.add_argument("--format", required=True, choices=["records", "overrides-template", "view"])
    p_exp.add_argument("--output", type=Path)

    p_val = sub.add_parser("validate")
    p_val.add_argument("--award")
    p_val.add_argument("--path", type=Path)
    p_val.add_argument("--force", action="store_true")

    p_frz = sub.add_parser("freeze")
    p_frz.add_argument("--award", required=True)
    p_frz.add_argument("--year", type=int, required=True)
    p_frz.add_argument("--dry-run", action="store_true")

    p_bf = sub.add_parser("backfill")
    p_bf.add_argument("--award", required=True)
    p_bf.add_argument("--year", type=int, required=True)
    p_bf.add_argument("--world", nargs="*", default=[], help="cat=count pairs")
    p_bf.add_argument("--reason", default="")
    p_bf.add_argument("--dry-run", action="store_true")

    p_tl = sub.add_parser("timeline")
    p_tl.add_argument("--award", required=True)

    args = parser.parse_args(argv)
    base_dir = Path(".")
    cfg = load_awards_config()
    award_map = {a.award_id: a for a in cfg.awards}

    if args.cmd == "export":
        if args.format == "records":
            out = export_records_csv(args.award, base_dir, args.output)
        elif args.format == "overrides-template":
            out = export_overrides_template(args.award, base_dir, args.output)
        else:
            out = export_view_csv(args.award, base_dir, args.output)
        print(f"Exported: {out.as_posix()}")
        return 0

    if args.cmd == "validate":
        if args.path:
            res = validate_path(args.path, base_dir)
        elif args.award:
            award_cfg = award_map[args.award]
            if award_cfg.type == "manual":
                res = validate_manual_records_csv(base_dir / "manual_inputs" / "awards" / args.award / "records.csv", award_cfg)
            else:
                res = validate_overrides_csv(base_dir / "manual_inputs" / "overrides" / f"{args.award}.csv", award_cfg)
        else:
            print("Specify --award or --path")
            return 1
        for w in res.warnings:
            print(w)
        for e in res.blocking_errors:
            print(e)
        return 0 if res.passed else 1

    if args.cmd == "freeze":
        targets = cfg.awards if args.award == "all" else [award_map[args.award]]
        for a in targets:
            b, status = freeze_annual_baseline(
                a,
                args.year,
                base_dir / "data_store" / a.award_id / "history",
                base_dir / "data_store" / a.award_id / "annual",
                dry_run=args.dry_run,
            )
            print(f"[{a.award_id}] freeze {args.year}: {status}")
        return 0

    if args.cmd == "backfill":
        a = award_map[args.award]
        world_ov = {}
        for item in args.world:
            k, v = item.split("=", 1)
            world_ov[k] = int(v)
        csv_p = base_dir / "manual_inputs" / "annual_backfill" / a.award_id / f"{args.year}.csv"
        b = backfill_annual_baseline(
            a,
            args.year,
            csv_p,
            base_dir / "data_store" / a.award_id / "annual",
            world_overrides=world_ov or None,
            reason=args.reason or None,
            dry_run=args.dry_run,
        )
        print(f"[{a.award_id}] backfill {args.year}: hash={b.content_hash}")
        return 0

    if args.cmd == "timeline":
        targets = cfg.awards if args.award == "all" else [award_map[args.award]]
        alias_resolver = AliasResolver.from_csv(base_dir / "manual_inputs" / "callsign_aliases.csv")
        optouts = load_optouts_csv(base_dir / "manual_inputs" / "optout.csv")
        for a in targets:
            tl = build_timeline(
                a,
                base_dir / "data_store" / a.award_id / "annual",
                base_dir / "public" / "data" / a.award_id / "latest.json",
                alias_resolver,
                optouts,
            )
            h = save_timeline(tl, base_dir / "public" / "data" / a.award_id / "timeline.json")
            print(f"[{a.award_id}] timeline rebuilt: {h}")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
