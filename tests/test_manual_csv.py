"""Tests for ManualCsvAdapter (KDN sample, CP949 rejection, _view rejection, has_total check)."""

import json
import pytest

from scrapers.adapters.base import FetchedSource
from scrapers.adapters.manual_csv import ManualCsvAdapter, ManualCsvError
from scrapers.core.callsign import CsvEncodingError
from scrapers.core.config import load_awards_config


def test_manual_csv_kdn_sample():
    cfg = load_awards_config()
    kdn_cfg = next(a for a in cfg.awards if a.award_id == "kdn")
    adapter = ManualCsvAdapter(kdn_cfg)

    sources = adapter.discover()
    assert len(sources) == 1
    fetched = adapter.fetch(sources, tmp_dir=None)  # type: ignore[arg-type]
    entries, warnings = adapter.parse_global(fetched[0], kdn_cfg.categories[0])
    assert not warnings
    assert len(entries) == 1
    assert entries[0].callsign == "HL0AAA"
    assert entries[0].current_count == 226
    assert entries[0].data_origin == "manual_award"


def test_manual_csv_rejects_cp949_and_view_csv(tmp_path):
    cfg = load_awards_config()
    kdn_cfg = next(a for a in cfg.awards if a.award_id == "kdn")
    adapter = ManualCsvAdapter(kdn_cfg, manual_inputs_dir=tmp_path)

    cp949_path = tmp_path / "cp949.csv"
    cp949_path.write_bytes("category_key,callsign,current_count,total_count,source_global_rank,notes\nkdn_all,HL0AAA,200,,,한글메모\n".encode("cp949"))
    with pytest.raises(CsvEncodingError, match="CP949"):
        adapter.parse_global(
            FetchedSource("kdn_all", "", "2026-11-20", "sha256:0", local_path=cp949_path),
            kdn_cfg.categories[0],
        )

    view_path = tmp_path / "kdn_kdn_all_20261129_view.csv"
    view_path.write_text("category_key,callsign\n", encoding="utf-8-sig")
    with pytest.raises(ManualCsvError, match="_view"):
        adapter.parse_global(
            FetchedSource("kdn_all", "", "2026-11-20", "sha256:0", local_path=view_path),
            kdn_cfg.categories[0],
        )


def test_manual_csv_rejects_disallowed_total_count(tmp_path):
    cfg = load_awards_config()
    kdn_cfg = next(a for a in cfg.awards if a.award_id == "kdn")
    adapter = ManualCsvAdapter(kdn_cfg, manual_inputs_dir=tmp_path)

    bad_path = tmp_path / "records.csv"
    bad_path.write_text(
        "category_key,callsign,current_count,total_count,source_global_rank,notes\n"
        "kdn_all,HL0AAA,200,250,,\n",
        encoding="utf-8-sig",
    )
    with pytest.raises(ManualCsvError, match="total_count"):
        adapter.parse_global(
            FetchedSource("kdn_all", "", "2026-11-20", "sha256:0", local_path=bad_path),
            kdn_cfg.categories[0],
        )
