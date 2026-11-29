"""Round-trip test: export records -> validate -> rebuild pipeline -> identical content_hash."""

import json
import shutil
from datetime import datetime, timezone

from scrapers.admin_cli import export_records_csv
from scrapers.core.config import load_awards_config
from scrapers.core.validator import validate_manual_records_csv
from scrapers.run import run_award_pipeline


def test_kdn_manual_csv_roundtrip_identical_content_hash(tmp_path):
    # Set up isolated workspace copy for KDN
    (tmp_path / "config").mkdir()
    shutil.copy("config/awards.json", tmp_path / "config" / "awards.json")
    (tmp_path / "manual_inputs" / "awards" / "kdn").mkdir(parents=True)
    shutil.copy("manual_inputs/awards/kdn/meta.json", tmp_path / "manual_inputs" / "awards" / "kdn" / "meta.json")
    shutil.copy("manual_inputs/awards/kdn/records.csv", tmp_path / "manual_inputs" / "awards" / "kdn" / "records.csv")

    cfg = load_awards_config(tmp_path / "config" / "awards.json")
    kdn_cfg = next(a for a in cfg.awards if a.award_id == "kdn")
    now1 = datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc)

    # Build 1
    ok1, _, msgs1 = run_award_pipeline(cfg, kdn_cfg, base_dir=tmp_path, now_utc=now1)
    assert ok1, msgs1
    latest_path = tmp_path / "public" / "data" / "kdn" / "latest.json"
    hash1 = json.loads(latest_path.read_text(encoding="utf-8"))["content_hash"]

    # Export records -> validate -> overwrite records.csv -> Build 2
    exported = export_records_csv("kdn", base_dir=tmp_path, output=tmp_path / "exported.csv")
    val_res = validate_manual_records_csv(exported, kdn_cfg)
    assert val_res.passed

    shutil.copy(exported, tmp_path / "manual_inputs" / "awards" / "kdn" / "records.csv")
    now2 = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)
    ok2, _, msgs2 = run_award_pipeline(cfg, kdn_cfg, base_dir=tmp_path, now_utc=now2)
    assert ok2, msgs2
    hash2 = json.loads(latest_path.read_text(encoding="utf-8"))["content_hash"]

    assert hash1 == hash2
