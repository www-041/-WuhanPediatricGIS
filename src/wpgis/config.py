from pathlib import Path
from typing import Any

import yaml


DEFAULT_CONFIG = Path("config") / "default.yaml"


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    config_path = Path(path) if path else DEFAULT_CONFIG
    with config_path.open("r", encoding="utf-8-sig") as stream:
        values = yaml.safe_load(stream) or {}
    if not isinstance(values, dict):
        raise ValueError(f"Configuration must be a YAML mapping: {config_path}")
    threshold = values.get("network_distance_threshold_m")
    if threshold is not None and (not isinstance(threshold, (int, float)) or threshold < 0):
        raise ValueError("network_distance_threshold_m must be nonnegative")
    if values.get("research_area") in (None, ""):
        raise ValueError("research_area must be set or explicitly pending_confirmation")
    return values
