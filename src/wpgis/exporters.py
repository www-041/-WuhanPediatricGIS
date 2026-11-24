import json
from pathlib import Path

import pandas as pd


def prepare_output(directory: str | Path, overwrite: bool = False) -> Path:
    output = Path(directory)
    if output.exists() and any(output.iterdir()) and not overwrite:
        raise FileExistsError(f"Output directory already contains files: {output}; choose a new directory or pass --overwrite")
    output.mkdir(parents=True, exist_ok=True)
    return output


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def export_validation(report, output: Path) -> Path:
    path = output / "validation_report.json"
    write_json(path, report.to_dict())
    return path


def export_coverage(result, output: Path) -> list[Path]:
    frame = result.by_grid.copy()
    frame["data_label"] = result.data_label
    frame["is_synthetic"] = result.data_label == "SYNTHETIC_TEST_ONLY"
    by_grid_path = output / "coverage_by_grid.csv"
    frame.to_csv(by_grid_path, index=False, encoding="utf-8-sig")
    summary_path = output / "coverage_summary.json"
    write_json(summary_path, result.summary())
    if result.by_district:
        pd.DataFrame(result.by_district).to_csv(output / "coverage_by_district.csv", index=False, encoding="utf-8-sig")
    return [by_grid_path, summary_path]


def export_optimization(result, dataset, output: Path) -> list[Path]:
    hospitals = dataset.hospitals.set_index("facility_id", drop=False)
    selected = pd.DataFrame([
        {
            "facility_id": facility_id,
            "name": str(hospitals.loc[facility_id, "name"]),
            "selected": True,
            "scenario_k": result.scenario_k,
            "baseline_time": result.scenario_time,
            "threshold_m": result.threshold_m,
            "data_label": result.data_label,
        }
        for facility_id in result.selected_facility_ids
    ], columns=["facility_id", "name", "selected", "scenario_k", "baseline_time", "threshold_m", "data_label"])
    selected_path = output / "selected_hospitals.csv"
    selected.to_csv(selected_path, index=False, encoding="utf-8-sig")
    grid = result.by_grid.copy()
    grid["data_label"] = result.data_label
    grid["is_synthetic"] = result.is_synthetic
    grid_path = output / "optimized_coverage_by_grid.csv"
    grid.to_csv(grid_path, index=False, encoding="utf-8-sig")
    summary_path = output / "optimization_summary.json"
    write_json(summary_path, result.summary())
    return [selected_path, grid_path, summary_path]
