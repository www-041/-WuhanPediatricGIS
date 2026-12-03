"""Audit a road OD delivery and prepare isolated browsing layers and validator inputs."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
import shutil
import statistics
from typing import Any

from pyproj import CRS, Transformer
import shapefile
from shapely import transform
from shapely.geometry import mapping, shape

try:
    from .validate_m3_1_matrix import validate_files
except ImportError:
    from validate_m3_1_matrix import validate_files


LABEL = "REAL_REFERENCE_ONLY"
LAYER_NAMES = {
    "population_points": "population_grid_20261202.shp",
    "facilities": "facilities_4547_v20261202.shp",
    "roads": "roads_merged_wuchang_feidi_gbk.shp",
    "access_points": "network_access_pts.shp",
    "access_lines": "network_access_ln.shp",
}


def find(root, filename):
    paths = list(root.rglob(filename))
    if len(paths) != 1:
        raise ValueError(f"Expected exactly one {filename}, got {len(paths)}")
    return paths[0]


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def json_file(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_rows(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def unique_records(rows, key):
    table = {row[key]: row for row in rows}
    if len(table) != len(rows) or any(not str(identifier).strip() for identifier in table):
        raise ValueError(f"Duplicate or blank {key}")
    return table


def direction_ok(code, forward, reverse):
    if not (math.isfinite(forward) and math.isfinite(reverse)):
        return False
    forward_ok, reverse_ok = forward >= 0, reverse >= 0
    return (
        (forward_ok or forward == -1) and (reverse_ok or reverse == -1)
        and {"B": (True, True), "F": (True, False), "T": (False, True)}.get(code) == (forward_ok, reverse_ok)
    )


def checked_geometry(shp):
    for suffix in (".dbf", ".shx", ".prj", ".cpg"):
        if not shp.with_suffix(suffix).is_file():
            raise ValueError(f"Missing sidecar {suffix} for {shp.name}")
    crs = CRS.from_wkt(shp.with_suffix(".prj").read_text(encoding="utf-8-sig"))
    if crs.to_epsg() != 4547:
        raise ValueError(f"Expected EPSG:4547 for {shp.name}")
    encoding = shp.with_suffix(".cpg").read_text(encoding="ascii").strip().lower()
    encoding = {"936": "gbk", "65001": "utf-8"}.get(encoding, encoding)
    with shapefile.Reader(str(shp), encoding=encoding) as reader:
        for item in reader.iterShapeRecords():
            geometry = shape(item.shape.__geo_interface__)
            if geometry.is_empty or not geometry.is_valid:
                raise ValueError(f"Invalid feature geometry in {shp.name}")
            yield geometry, item.record.as_dict()


def audit(bundle, output, legacy_population=None):
    metadata_path = find(bundle, "network_metadata.json")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8-sig"))
    version = metadata["network_version"]
    matrix = find(bundle, "distance_matrix.csv")
    paths = {role: find(bundle, name) for role, name in LAYER_NAMES.items()}
    hospital_csv = find(bundle, "facilities_4547_v20261202.csv")
    by_hospital = unique_records(csv_rows(hospital_csv), "MID")
    output.mkdir(parents=True, exist_ok=False)
    to_wgs = Transformer.from_crs(4547, 4326, always_xy=True).transform
    tables: dict[str, list[dict[str, Any]]] = {"population_points": [], "facilities": []}
    files, counts, road_directions, segments = {}, {}, Counter(), 0
    road_length, invalid_direction, bad_length = [], 0, 0

    def register(key, path, count=None):
        files[key] = {"file": path.relative_to(output).as_posix(), "bytes": path.stat().st_size,
                      "sha256": sha256(path)}
        if count is not None:
            files[key]["count"] = count

    (output / "layers").mkdir()
    for role, shp in paths.items():
        features = []
        for geometry, row in checked_geometry(shp):
            web = transform(geometry, to_wgs, interleaved=False)
            if role == "population_points":
                if geometry.geom_type != "Point" or math.hypot(geometry.x-row["X_GK"], geometry.y-row["Y_GK"]) > .001:
                    raise ValueError("Population point geometry and attributes differ")
                if not math.isfinite(row["POP_0_14"]) or row["POP_0_14"] < 0:
                    raise ValueError("Invalid population weight")
                props = {"grid_id": row["GRID_ID"], "pop_0_14": row["POP_0_14"],
                         "point_type": row["PT_TYPE"], "district": row["DISTRICT"]}
                tables[role].append({**props, "lon": web.x, "lat": web.y, "x_4547": geometry.x, "y_4547": geometry.y})
            elif role == "facilities":
                record = by_hospital[row["MID"]]
                if geometry.geom_type != "Point":
                    raise ValueError("Expected a hospital point")
                if math.hypot(geometry.x-float(record["X_4547"]), geometry.y-float(record["Y_4547"])) > .01:
                    raise ValueError(f"Hospital SHP/CSV projected point differs: {row['MID']}")
                if any(str(row[key]).strip() != record[key].strip() for key in ("OPEN14", "OPEN21", "ELIG", "AGE_STAT")):
                    raise ValueError(f"Hospital SHP/CSV attributes differ: {row['MID']}")
                props = {"facility_id": row["MID"], "name": row["NAME"], "district": row["DIST"],
                         "out14": record["OPEN14"], "out21": record["OPEN21"], "eligible_extension": record["ELIG"],
                         "age_status": record["AGE_STAT"]}
                if any(props[key] not in {"0", "1"} for key in ("out14", "out21", "eligible_extension")):
                    raise ValueError("Expected explicit binary service and eligibility flags")
                tables[role].append({**props, "lon": web.x, "lat": web.y, "x_4547": geometry.x, "y_4547": geometry.y})
            elif role == "roads":
                lines = geometry.geoms if geometry.geom_type == "MultiLineString" else [geometry]
                segments += sum(len(line.coords) - 1 for line in lines)
                road_length.append(geometry.length)
                code, forward, reverse = str(row["ONEWAY"]), float(row["F0T0IMP"]), float(row["T0F0IMP"])
                road_directions[code] += 1
                invalid_direction += not direction_ok(code, forward, reverse)
                bad_length += not all(math.isclose(weight, geometry.length, rel_tol=.0001, abs_tol=.2)
                                      for weight in (row["LEN_M"], forward, reverse) if weight >= 0)
                props = {"road_id": f"R{len(features)+1}", "oneway": code}
            else:
                props = {"entity_id": row["EID"], "entity_type": row["ETYPE"], "snap_dist_m": row["SNAP_D"]}
            features.append({"type": "Feature", "geometry": mapping(web),
                             "properties": {**props, "data_label": LABEL, "dataset_version": version}})
        path = output / "layers" / f"{role}.geojson"
        path.write_text(json.dumps({"type": "FeatureCollection", "features": features,
                                    "dataset_version": version, "data_label": LABEL},
                                   ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        counts[role] = len(features)
        layer_role = "population_points_layer" if role == "population_points" else role
        register(layer_role, path, len(features))

    grids = unique_records(tables["population_points"], "grid_id")
    facilities = unique_records(tables["facilities"], "facility_id")
    if set(facilities) != set(by_hospital):
        raise ValueError("Hospital SHP/CSV ID sets differ")
    population_path, facility_path = output / "population_points.csv", output / "hospitals.csv"
    write_rows(population_path, tables["population_points"])
    write_rows(facility_path, tables["facilities"])
    register("population_points", population_path)
    register("hospitals", facility_path)
    for role, source_file in (("distance_matrix", matrix), ("network_metadata", metadata_path)):
        local = output / source_file.name
        shutil.copy2(source_file, local)
        if sha256(source_file) != sha256(local):
            raise ValueError(f"{role} was changed during copy")
        register(role, local)

    validation = validate_files(matrix, population_path, facility_path, metadata_path)
    json_file(output / "validator.json", validation)
    od = csv_rows(matrix)
    distances = [float(r["distance_m"]) for r in od if r["route_status"] == "reachable"]
    blocked_destinations = sorted(facilities.keys() - {r["facility_id"] for r in od if r["route_status"] == "reachable"})
    snaps = csv_rows(find(bundle, "snap_diagnostics_v20261202.csv"))
    snap_ids = unique_records(snaps, "entity_id")
    if {r["entity_id"] for r in snaps if r["entity_type"] == "population"} != set(grids):
        raise ValueError("Population snap ID set differs from delivery")
    if {r["entity_id"] for r in snaps if r["entity_type"] == "facility"} != set(facilities):
        raise ValueError("Facility snap ID set differs from delivery")

    samples = csv_rows(find(bundle, "od_pairs_15.csv"))
    old_sample_match = None
    if legacy_population:
        legacy = unique_records(csv_rows(legacy_population), "grid_id")
        old_sample_match = sum(
            math.hypot(float(legacy[key]["x_4547"])-grids[key]["x_4547"],
                       float(legacy[key]["y_4547"])-grids[key]["y_4547"]) > .001
            for key in (r["起点"] for r in samples) if key in legacy and key in grids
        )
    for map_id, filename in (("07", "fig07_road_network.png"), ("08", "fig08_routes.png")):
        path = output / filename
        shutil.copy2(find(bundle, filename), path)
        with path.open("rb") as stream:
            if stream.read(8) != b"\x89PNG\r\n\x1a\n":
                raise ValueError(f"Invalid PNG signature for map {map_id}")
        register("map" + map_id, path)

    stats = {"population_total": math.fsum(r["pop_0_14"] for r in grids.values()),
             "population_point_types": dict(Counter(r["point_type"] for r in grids.values())),
             "out14": sum(r["out14"] == "1" for r in facilities.values()),
             "out21": sum(r["out21"] == "1" for r in facilities.values()),
             "extension_candidates": sum(r["eligible_extension"] == "1" for r in facilities.values()),
             "age_status": dict(Counter(r["age_status"] for r in facilities.values())),
             "road_segments": segments, "road_length_km": math.fsum(road_length) / 1000,
             "directions": dict(road_directions), "invalid_direction_records": invalid_direction,
             "invalid_length_weight_records": bad_length,
             "min_route_m": min(distances, default=None), "median_route_m": statistics.median(distances) if distances else None,
             "max_route_m": max(distances, default=None), "all_unreachable_destinations": blocked_destinations,
             "snap_rows": len(snap_ids), "snap_above_100m": dict(Counter(r["entity_type"] for r in snaps if float(r["snap_dist_m"]) > 100)),
             "route_sample_count": len(samples), "route_samples_with_changed_legacy_coordinates": old_sample_match}
    manifest = {"schema_version": 1, "dataset_version": version, "data_label": LABEL, "state": "partial",
                "acceptance_status": "pending", "analysis_ready": False, "analysis_crs": "EPSG:4547",
                "display_crs": "EPSG:4326", "files": files, "counts": counts, "statistics": stats,
                "population_total": stats["population_total"],
                "source_road_hashes": {suffix: sha256(paths["roads"].with_suffix(suffix))
                                       for suffix in (".shp", ".shx", ".dbf", ".prj")},
                "maps": [{"map_id": key, "figure_role": "map" + key, "acceptance_status": "review",
                          "title": title, "owner": "道路组", "source": "道路 OD 交付",
                          "notes": note, "layer_roles": ["roads", "access_points", "access_lines"],
                          "dataset_version": version, "data_label": LABEL}
                         for key, title, note in (
                             ("07", "机动车道路网络", "待与 B01 外扩区交叉验收"),
                             ("08", "路径示例", "旧抽检口径，待补新版弧段挂点路线和配套路径线"),
                         )]}
    json_file(output / "manifest.json", manifest)
    return {"counts": counts, **stats, "route_status_counts": validation["route_status_counts"],
            "missing_pairs": validation["missing_pair_count"], "duplicate_pairs": validation["duplicate_pair_count"],
            "matrix_blockers": validation["blockers"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--legacy-population", type=Path, help="Evidence comparison only; never used as matrix input")
    args = parser.parse_args()
    print(json.dumps(audit(args.bundle, args.out, args.legacy_population), ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
