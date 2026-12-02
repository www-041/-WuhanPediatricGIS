"""Build local WebGIS layers and review-only scenarios from normalized team deliveries."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import sys

from pyproj import Transformer
import rasterio


LABEL = "REAL_REFERENCE_ONLY"
VERSION = "reference-20261202"


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(project, stage):
    sys.path[:0] = [str(project / "analysis/spatial_analysis/scripts"), str(project / "src")]
    from build_real_scenarios import build

    processed = stage / "data/processed"
    candidate = processed / "pending_m3_0"
    incoming = stage / "data/incoming/extracted"
    source = processed / "web_source"
    reference = processed / "reference_v1"
    scenario = processed / "real_scenario_v1"
    if any(path.exists() for path in (source, reference, scenario)):
        raise FileExistsError("Use a fresh stage to preserve existing deliveries.")

    hospital_table = candidate / "hospitals.csv"
    population_table = candidate / "population_points.csv"
    hospitals = {row["facility_id"]: row for row in rows(hospital_table)}
    facilities_source = next(incoming.rglob("*WGS84.geojson"))
    facilities = load_json(facilities_source)["features"]
    if len(facilities) != len(hospitals) or {f["properties"]["MID"] for f in facilities} != set(hospitals):
        raise ValueError("Hospital table and WGS84 layer IDs do not match.")
    for feature in facilities:
        original = feature["properties"]
        row = hospitals[original["MID"]]
        lon, lat = feature["geometry"]["coordinates"]
        if max(abs(lon - float(row["lon"])), abs(lat - float(row["lat"]))) > 1e-7:
            raise ValueError(f"Hospital coordinates differ for {row['facility_id']}")
        feature["properties"] = {
            "facility_id": row["facility_id"], "name": row["name"], "district": row["district"],
            "address": original.get("ADDR") or "", "lon": lon, "lat": lat,
            "out14": row["out14"] or None, "out21": row["out21"] or None,
            "service_type": "普通儿科门诊（来源记录）", "service_time": row.get("weekday_hours_raw", ""),
            "data_label": LABEL, "is_synthetic": False, "acceptance_status": "pending",
        }

    population = []
    raster_path = next(incoming.rglob("*child_0_14*.tif"))
    with rasterio.open(raster_path) as raster:
        transformer = Transformer.from_crs(raster.crs, 4326, always_xy=True)
        values = raster.read(1, masked=True)
        cells = set()
        for row in rows(population_table):
            y, x = raster.index(float(row["x_4547"]), float(row["y_4547"]))
            if (y, x) in cells or abs(float(values[y, x]) - float(row["pop_0_14"])) > 1e-6:
                raise ValueError(f"Population point does not match a unique raster cell: {row['grid_id']}")
            cells.add((y, x))
            corners = [(x, y), (x, y + 1), (x + 1, y + 1), (x + 1, y), (x, y)]
            ring = [transformer.transform(*(raster.transform * corner)) for corner in corners]
            population.append({
                "type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]},
                "properties": {"grid_id": row["grid_id"], "pop_0_14": float(row["pop_0_14"]),
                               "geometry_status": "raster_pixel_reference", "data_label": LABEL},
            })
        if len(cells) != values.count():
            raise ValueError("Population points do not represent all valid raster cells.")

    roads = load_json(candidate / "layers/roads_motor_vehicle.geojson")["features"]
    for feature in roads:
        raw = feature["properties"]
        feature["properties"] = {"road_id": feature["id"], "name": raw.get("NAME", ""),
                                 "road_class": raw.get("FCLASS", ""), "data_label": LABEL}
    bounds = load_json(candidate / "layers/wuchang_boundary_candidate.geojson")["features"]
    for feature in bounds:
        feature["properties"]["data_label"] = LABEL
    reference.mkdir()
    files = {}
    for name, features in {"facilities": facilities, "population": population, "roads": roads, "study_area": bounds}.items():
        path = reference / f"{name}.geojson"
        write_json(path, {"type": "FeatureCollection", "data_label": LABEL, "is_synthetic": False,
                          "dataset_version": VERSION, "analysis_ready": False, "features": features})
        files[name] = {"file": path.name, "count": len(features), "bytes": path.stat().st_size, "sha256": sha256(path)}
    manifest = {"schema_version": 1, "state": "ready", "data_label": LABEL, "is_synthetic": False,
                "dataset_version": VERSION, "analysis_ready": False, "acceptance_status": "pending",
                "display_crs": "EPSG:4326", "analysis_crs": "EPSG:4547", "files": files,
                "counts": {name: value["count"] for name, value in files.items()},
                "population_total": sum(f["properties"]["pop_0_14"] for f in population),
                "message_zh": "团队参考图层已接入，正式计算须通过路网距离及研究范围验收。"}
    write_json(reference / "manifest.json", manifest)

    road = next(incoming.rglob("roads_drive_split_gbk.shp"))
    for folder in ("tables", "checks", "network"):
        (source / folder).mkdir(parents=True)
    for table in (hospital_table, population_table):
        shutil.copy2(table, source / "tables")
    for suffix in (".shp", ".shx", ".dbf", ".prj"):
        shutil.copy2(road.with_suffix(suffix), source / "network" / f"motor_roads_candidate_4547{suffix}")
    paths = [hospital_table, population_table, facilities_source, raster_path,
             *(road.with_suffix(suffix) for suffix in (".shp", ".shx", ".dbf", ".prj"))]
    write_json(source / "checks/source_manifest.json", [{"source": str(path), "sha256": sha256(path)} for path in paths])
    configuration = source / "source_config.json"
    write_json(configuration, {"d01_root": str(source)})
    print(json.dumps(manifest["counts"], ensure_ascii=False), flush=True)
    build(project, configuration, reference, scenario)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--stage", required=True, type=Path)
    args = parser.parse_args()
    prepare(args.project.resolve(), args.stage.resolve())
