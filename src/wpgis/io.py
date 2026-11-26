import json
from pathlib import Path

import pandas as pd

from .domain import Dataset


TABLE_FILES = {
    "hospitals": "hospitals.csv",
    "population": "population_points.csv",
    "distances": "distance_matrix.csv",
}


def read_csv(path: str | Path) -> pd.DataFrame:
    """Read CSV fields as text so IDs and blanks are preserved exactly."""
    return pd.read_csv(Path(path), encoding="utf-8-sig", dtype=str, keep_default_na=False)


def load_dataset(data_dir: str | Path) -> Dataset:
    directory = Path(data_dir)
    tables = {key: read_csv(directory / filename) for key, filename in TABLE_FILES.items()}
    schedule_path = directory / "hospital_schedule.csv"
    schedule = read_csv(schedule_path) if schedule_path.exists() else pd.DataFrame()
    metadata_path = directory / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8")) if metadata_path.exists() else {}
    network_path = directory / "network_metadata.json"
    if metadata.get("data_label") == "REAL_VALIDATED":
        metadata["network_metadata"] = json.loads(network_path.read_text(encoding="utf-8-sig")) if network_path.exists() else {}
        if not isinstance(metadata["network_metadata"], dict):
            raise ValueError("network_metadata.json must contain an object")
    return Dataset(**tables, schedule=schedule, metadata=metadata, data_dir=directory)
