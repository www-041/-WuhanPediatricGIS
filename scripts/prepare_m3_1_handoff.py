from __future__ import annotations

import argparse
import csv
import json
import shutil
from pathlib import Path
from typing import Any

import shapefile
from pyproj import CRS, Transformer


def _csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _write_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _write_point_layer(path: Path, rows: list[dict[str, str]], *, facility: bool) -> None:
    transformer = Transformer.from_crs("EPSG:4326", "EPSG:4547", always_xy=True)
    writer = shapefile.Writer(str(path), shapeType=shapefile.POINT, encoding="utf-8")
    writer.autoBalance = 1
    if facility:
        fields = [("FAC_ID", "C", 20), ("MID", "C", 20), ("NAME", "C", 120), ("OUT14", "C", 1), ("OUT21", "C", 1), ("AGE_STAT", "C", 32), ("DATA_LABEL", "C", 40)]
        for name, kind, size in fields:
            writer.field(name, kind, size=size)
        for row in rows:
            x, y = transformer.transform(float(row["lon"]), float(row["lat"]))
            writer.point(x, y)
            writer.record(row["facility_id"], row["source_MID"], row["name"], row["out14"], row["out21"], row["age_eligibility_status"], row["data_label"])
    else:
        for name, kind, size, decimal in [("GRID_ID", "C", 20, 0), ("PID", "C", 20, 0), ("POP_0_14", "N", 18, 6), ("DATA_LABEL", "C", 40, 0)]:
            writer.field(name, kind, size=size, decimal=decimal)
        for row in rows:
            x, y = float(row["x_4547"]), float(row["y_4547"])
            writer.point(x, y)
            writer.record(row["grid_id"], row["source_pid"], float(row["pop_0_14"]), row["data_label"])
    writer.close()
    path.with_suffix(".prj").write_text(CRS.from_epsg(4547).to_wkt(), encoding="utf-8")
    path.with_suffix(".cpg").write_text("UTF-8", encoding="ascii")


def _copy_shapefile_bundle(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    for suffix in (".shp", ".shx", ".dbf", ".prj", ".cpg"):
        source_part = source.with_suffix(suffix)
        if source_part.exists():
            shutil.copy2(source_part, destination.with_suffix(suffix))
    if not destination.with_suffix(".cpg").exists() and "gbk" in source.stem.lower():
        destination.with_suffix(".cpg").write_text("936", encoding="ascii")
    for suffix in (".shp", ".shx", ".dbf", ".prj"):
        if not destination.with_suffix(suffix).exists():
            raise FileNotFoundError(f"Missing required Shapefile companion: {source.with_suffix(suffix)}")


def prepare(project_root: Path, output: Path) -> dict[str, Any]:
    root = project_root.resolve()
    output = output.resolve()
    if not output.is_relative_to(root / "data" / "handoff"):
        raise ValueError("M3.1 handoff must remain under data/handoff")
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f"Refusing to overwrite existing handoff contents: {output}")
    output.mkdir(parents=True, exist_ok=True)
    candidate = root / "data" / "processed" / "pending_m3_0"
    incoming = root / "data" / "incoming" / "extracted"
    hospitals = _csv_rows(candidate / "hospitals.csv")
    population = _csv_rows(candidate / "population_points.csv")
    facilities_dir = output / "points"
    _write_point_layer(facilities_dir / "facilities_4547.shp", hospitals, facility=True)
    _write_point_layer(facilities_dir / "population_4547.shp", population, facility=False)

    roads_source = next(incoming.rglob("roads_drive_split_gbk.shp"))
    boundary_source = next(incoming.rglob("wuchang_boundary.shp"))
    zone_source = next(incoming.rglob("research_zone.shp"))
    _copy_shapefile_bundle(roads_source, output / "network" / "motor_roads_candidate_4547.shp")
    _copy_shapefile_bundle(boundary_source, output / "areas" / "wuchang_boundary_candidate_4547.shp")
    _copy_shapefile_bundle(zone_source, output / "areas" / "research_zone_5km_candidate_4547.shp")

    _write_csv(output / "crosswalks" / "facility_id_mid.csv", ["facility_id", "source_MID", "name", "source_layer", "source_fields_json", "data_label"], [
        {"facility_id": row["facility_id"], "source_MID": row["source_MID"], "name": row["name"], "source_layer": row["source_WGS84_layer"], "source_fields_json": row["source_fields_json"], "data_label": row["data_label"]} for row in hospitals
    ])
    _write_csv(output / "crosswalks" / "grid_id_pid.csv", ["grid_id", "source_pid", "district", "source_fields_json", "data_label"], [
        {"grid_id": row["grid_id"], "source_pid": row["source_pid"], "district": row["district"], "source_fields_json": row["source_fields_json"], "data_label": row["data_label"]} for row in population
    ])
    attachment = _csv_rows(root / "data" / "incoming" / "reports" / "road_attachment_gaps.csv")
    _write_csv(output / "review" / "road_attachment_exceptions.csv", list(attachment[0]), attachment)
    review = _csv_rows(root / "data" / "incoming" / "reports" / "facility_review.csv")
    pending = [row for row in review if row.get("out14") != "1" or row.get("age_eligibility_status") != "已标注" or row.get("review_flags")]
    _write_csv(output / "review" / "facility_eligibility_pending.csv", list(review[0]), pending)

    # Stable, reproducible sample: first five grid IDs x first three facility IDs.
    grids = sorted(row["grid_id"] for row in population)
    facility_ids = sorted(row["facility_id"] for row in hospitals)
    all_pairs = [{"grid_id": grid, "facility_id": facility} for grid in grids for facility in facility_ids]
    sample_pairs = [{"grid_id": grid, "facility_id": facility} for grid in grids[:5] for facility in facility_ids[:3]]
    task_fields = ["grid_id", "facility_id"]
    _write_csv(output / "tasks" / "od_pairs_all_candidate.csv", task_fields, all_pairs)
    _write_csv(output / "tasks" / "od_pairs_sample_5x3.csv", task_fields, sample_pairs)
    _write_csv(output / "network" / "direction_weight_confirmation_template.csv", ["field", "observed_encoding", "confirmed_meaning", "unit", "reviewer", "review_date", "notes"], [
        {"field": field, "observed_encoding": value, "confirmed_meaning": "", "unit": "", "reviewer": "", "review_date": "", "notes": "由GIS组核实并填写；当前未确认"}
        for field, value in [("ONEWAY", "B/F/T"), ("F0T0IMP", "-1或非负数"), ("T0F0IMP", "-1或非负数"), ("LEN_M", "道路长度字段"), ("IN_STUDY", "0/1标记")]
    ])
    metadata = {
        "stage": "M3.1A",
        "status": "handoff_prepared_pending_gis_review",
        "data_label": "REAL_CANDIDATE_PENDING_M3_1",
        "analysis_crs": "EPSG:4547",
        "facility_count": len(hospitals),
        "population_count": len(population),
        "all_candidate_od_pair_count": len(all_pairs),
        "sample_od_pair_count": len(sample_pairs),
        "boundary_authoritative": False,
        "distance_values_generated": False,
        "group_approved": False,
        "notes": "候选输入与任务清单。点位、机构资格、边界、方向权值、路网接入与网络分析均须GIS组/项目组确认。",
    }
    (output / "handoff_metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return metadata


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare the M3.1 MapGIS handoff package without calculating routes.")
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    root = args.project_root.resolve()
    output = args.output or root / "data" / "handoff" / "m3_1_network"
    result = prepare(root, output)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
