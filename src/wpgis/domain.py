from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd


@dataclass
class Dataset:
    hospitals: pd.DataFrame
    population: pd.DataFrame
    distances: pd.DataFrame
    schedule: pd.DataFrame = field(default_factory=pd.DataFrame)
    metadata: dict[str, Any] = field(default_factory=dict)
    data_dir: Path | None = None

    @property
    def data_label(self) -> str:
        return str(self.metadata.get("data_label", "UNVERIFIED_DATA"))

    @property
    def is_synthetic(self) -> bool:
        return self.data_label == "SYNTHETIC_TEST_ONLY"


@dataclass
class ValidationIssue:
    code: str
    message: str
    file: str = ""
    row: int | None = None
    record_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "file": self.file, "row": self.row, "record_id": self.record_id}


@dataclass
class ValidationReport:
    errors: list[ValidationIssue]
    warnings: list[ValidationIssue]
    row_counts: dict[str, int]
    data_label: str
    is_complete: bool

    @property
    def error_count(self) -> int:
        return len(self.errors)

    @property
    def warning_count(self) -> int:
        return len(self.warnings)

    def to_dict(self) -> dict[str, Any]:
        return {
            "data_label": self.data_label,
            "is_synthetic": self.data_label == "SYNTHETIC_TEST_ONLY",
            "is_complete": self.is_complete,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "row_counts": self.row_counts,
            "errors": [issue.to_dict() for issue in self.errors],
            "warnings": [issue.to_dict() for issue in self.warnings],
        }
