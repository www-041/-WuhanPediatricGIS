from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

from wpgis.network_matrix import validate_distance_matrix


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def validate_files(matrix_path: Path, population_path: Path, facilities_path: Path, metadata_path: Path, *, max_distance_m: float | None = None, threshold_truncated: bool = False) -> dict[str, Any]:
    population = _read_csv(population_path)
    facilities = _read_csv(facilities_path)
    matrix = _read_csv(matrix_path)
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    return validate_distance_matrix(
        matrix,
        grid_ids={row["grid_id"] for row in population},
        facility_ids={row["facility_id"] for row in facilities},
        metadata=metadata,
        max_distance_m=max_distance_m,
        threshold_truncated=threshold_truncated,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a MapGIS distance matrix; this tool never activates formal data.")
    parser.add_argument("--matrix", type=Path, required=True)
    parser.add_argument("--population", type=Path, default=Path("data/processed/pending_m3_0/population_points.csv"))
    parser.add_argument("--facilities", type=Path, default=Path("data/processed/pending_m3_0/hospitals.csv"))
    parser.add_argument("--metadata", type=Path, required=True, help="GIS-produced network provenance and review metadata JSON")
    parser.add_argument("--max-distance-m", type=float)
    parser.add_argument("--threshold-truncated", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("outputs/m3_1_matrix_validation.json"))
    args = parser.parse_args()
    try:
        report = validate_files(args.matrix, args.population, args.facilities, args.metadata, max_distance_m=args.max_distance_m, threshold_truncated=args.threshold_truncated)
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        parser.error(str(exc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["acceptance_ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
