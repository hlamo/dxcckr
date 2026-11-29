"""Configuration loader and JSON Schema validator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema

from scrapers.core.models import (
    AwardConfig,
    AwardsMasterConfig,
    CategoryConfig,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "awards.json"
SCHEMAS_DIR = PROJECT_ROOT / "schemas"


def load_schema(schema_name: str, schemas_dir: Path = SCHEMAS_DIR) -> dict[str, Any]:
    """Load a JSON schema from the schemas directory."""
    schema_path = schemas_dir / f"{schema_name}.schema.json"
    with open(schema_path, "r", encoding="utf-8") as f:
        return json.load(f)


def validate_against_schema(
    data: dict[str, Any],
    schema_name: str,
    schemas_dir: Path = SCHEMAS_DIR,
) -> None:
    """Validate a dictionary against the named JSON Schema."""
    schema = load_schema(schema_name, schemas_dir=schemas_dir)
    jsonschema.validate(instance=data, schema=schema)


def load_awards_config(
    config_path: Path | str = DEFAULT_CONFIG_PATH,
    schemas_dir: Path = SCHEMAS_DIR,
) -> AwardsMasterConfig:
    """Load and validate config/awards.json, returning typed AwardsMasterConfig."""
    path = Path(config_path)
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    validate_against_schema(raw, "awards_config", schemas_dir=schemas_dir)

    awards: list[AwardConfig] = []
    for a in raw["awards"]:
        categories = [
            CategoryConfig(
                key=c["key"],
                label=c["label"],
                source_kind=c["source_kind"],
                rank_metric=c["rank_metric"],
                has_current=c["has_current"],
                has_total=c["has_total"],
                current_range=c["current_range"],
                total_range=c["total_range"],
                min_world_count=c["min_world_count"],
                group=c.get("group"),
            )
            for c in a["categories"]
        ]
        awards.append(
            AwardConfig(
                award_id=a["award_id"],
                label=a["label"],
                type=a["type"],
                adapter=a["adapter"],
                enabled=a["enabled"],
                rank_basis=a["rank_basis"],
                baseline_policy=a["baseline_policy"],
                stale_after_days=a["stale_after_days"],
                kr_policy=a["kr_policy"],
                categories=categories,
            )
        )

    return AwardsMasterConfig(
        schema_version=raw["schema_version"],
        timezone=raw["timezone"],
        repo_url=raw["repo_url"],
        awards=awards,
    )
