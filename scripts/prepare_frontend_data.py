"""Build local WebGIS layers and review-only scenarios from normalized team deliveries."""

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import shutil
import sys

from pyproj import CRS, Transformer
from shapely import transform
from shapely.geometry import Point, shape, mapping
from shapely.ops import unary_union
import rasterio


LABEL = "REAL_REFERENCE_ONLY"
SOURCE_ROLES = {
    "hospitals", "supply_metadata", "hospital_geojson", "population_points",
    "population_raster", "study_area", "research_zone", "motor_roads",
}


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load_sources(config_path):
    config = load_json(config_path)
    version = config["dataset_version"]
    if not isinstance(version, str) or not version.strip():
        raise ValueError("A delivery dataset_version is required.")
    records = config["files"]
    if not SOURCE_ROLES <= records.keys() or set(records) - SOURCE_ROLES - {"od_receipt", "population_grid"}:
        raise ValueError(f"Source roles differ: {sorted(SOURCE_ROLES ^ (records.keys() - {'od_receipt', 'population_grid'}))}")
    paths, checks = {}, {}
    for role, record in records.items():
        path = (config_path.parent / record["file"]).resolve()
        if not path.is_file() or sha256(path) != record["sha256"]:
            raise ValueError(f"Missing or changed source for {role}")
        paths[role] = path
        checks[role] = record["sha256"]
    for suffix in (".shx", ".dbf", ".prj"):
        path = paths["motor_roads"].with_suffix(suffix)
        expected = records["motor_roads"]["sidecars"][suffix]
        if not path.is_file() or sha256(path) != expected:
            raise ValueError(f"Missing or changed motor road sidecar {suffix}")
        checks[f"motor_roads{suffix}"] = expected
    return version, paths, checks, config.get("population_dataset_version", version)


def summary(hospitals):
    return {
        "out14": sum(row["out14"] == "1" for row in hospitals.values()),
        "out21": sum(row["out21"] == "1" for row in hospitals.values()),
        "extension_candidates": sum(row["eligible_extension"] == "1" for row in hospitals.values()),
    }


def boundary_parts(collection, version):
    if collection.get("dataset_version") != version or collection.get("crs") is not None:
        raise ValueError("Boundary source version or display CRS differs from the delivery.")
    to_analysis = Transformer.from_crs(4326, 4547, always_xy=True).transform
    parts = []
    for feature in collection["features"]:
        projected = transform(shape(feature["geometry"]), to_analysis, interleaved=False)
        if projected.geom_type not in {"Polygon", "MultiPolygon"} or not projected.is_valid or projected.is_empty:
            raise ValueError("Boundary must contain valid projected polygons.")
        parts.extend(projected.geoms if projected.geom_type == "MultiPolygon" else [projected])
    if len(parts) != 2:
        raise ValueError("The B01 boundary and surrounding zone must each preserve two parts.")
    return sorted(parts, key=lambda part: part.area, reverse=True)



def bind_delivered_od(receipt_path, hospitals, population, hashes):
    receipt = load_json(receipt_path)
    root = receipt_path.parent.resolve()
    if receipt.get("data_label") != LABEL or receipt.get("acceptance_status") != "pending":
        raise ValueError("Expected a pending road delivery audit manifest.")
    road = receipt["source_road_hashes"]
    for suffix in (".shp", ".shx", ".dbf", ".prj"):
        key = "motor_roads" if suffix == ".shp" else "motor_roads" + suffix
        if road[suffix] != hashes[key]:
            raise ValueError(f"Selected network differs from the OD delivery: {suffix}")

    def artifact(role):
        record = receipt["files"][role]
        path = (root / record["file"]).resolve()
        if not path.is_relative_to(root) or sha256(path) != record["sha256"]:
            raise ValueError(f"Missing or changed road delivery artifact: {role}")
        return path

    project = Transformer.from_crs(4326, 4547, always_xy=True).transform
    for role, key, records in (("hospitals", "facility_id", hospitals),
                               ("population_points", "grid_id", population)):
        published = rows(artifact(role))
        delivered = {r[key]: r for r in published}
        if len(delivered) != len(published) or set(delivered) != {r[key] for r in records}:
            raise ValueError(f"Different IDs in {role} and delivered OD points.")
        for row in records:
            other = delivered[row[key]]
            if role == "hospitals":
                if any(row[flag] != other[flag] for flag in ("out14", "out21", "eligible_extension")):
                    raise ValueError(f"Supply status differs from delivered OD hospital: {row[key]}")
                x, y = project(float(row["lon"]), float(row["lat"]))
                tolerance = .1
            else:
                if not math.isclose(float(row["pop_0_14"]), float(other["pop_0_14"]), abs_tol=1e-6, rel_tol=0):
                    raise ValueError(f"Population differs from delivered OD point: {row[key]}")
                x, y = float(row["x_4547"]), float(row["y_4547"])
                tolerance = .001
            if not math.hypot(x - float(other["x_4547"]), y - float(other["y_4547"])) <= tolerance:
                raise ValueError(f"Coordinate differs from delivered OD point: {row[key]}")
    if receipt["statistics"]["invalid_direction_records"] or receipt["statistics"]["invalid_length_weight_records"]:
        raise ValueError("Road delivery direction or length weights failed audit.")
    matrix, metadata = artifact("distance_matrix"), artifact("network_metadata")
    return {"matrix": str(matrix), "metadata": str(metadata), "matrix_sha256": sha256(matrix),
            "metadata_sha256": sha256(metadata),
            "large_access_gap_count": sum(receipt["statistics"]["snap_above_100m"].values())}


def prepare(project, stage, sources, *, build_review=False):
    sys.path[:0] = [str(project / "analysis/spatial_analysis/scripts"), str(project / "src")]
    from build_real_scenarios import build

    processed = stage / "data/processed"
    version, inputs, hashes, population_version = load_sources(sources)
    supply = load_json(inputs["supply_metadata"])
    area = load_json(inputs["study_area"])
    zone = load_json(inputs["research_zone"])
    boundary_version = area["dataset_version"]
    recorded_boundary = supply.get("boundary", {}).get("file")
    if not recorded_boundary or supply.get("boundary", {}).get("source") == "未提供，圈层沿用源表字段":
        raise ValueError("Supply delivery needs a populated B01 boundary record.")
    # Check the original boundary referenced by the supply build where available.
    # When moving the delivery between computers, use the recorded content hash.
    local_boundary = Path(recorded_boundary)
    recorded_hash = supply.get("boundary", {}).get("sha256")
    if recorded_hash is None and local_boundary.is_file():
        recorded_hash = sha256(local_boundary)
    if recorded_hash != hashes["study_area"]:
        raise ValueError("Supply data does not prove the same B01 boundary. Rebuild supply or include its boundary SHA-256.")
    zone_record = supply.get("boundary", {})
    zone_hash = zone_record.get("research_zone_sha256")
    original_zone = Path(zone_record.get("research_zone") or "")
    if zone_hash is None and original_zone.is_file():
        zone_hash = sha256(original_zone)
    if zone_hash != hashes["research_zone"]:
        raise ValueError("Supply data does not prove the same B01 research zone.")
    area_parts = boundary_parts(area, boundary_version)
    zone_parts = boundary_parts(zone, boundary_version)
    zone_area = unary_union(zone_parts)
    if any(not zone_area.covers(part) for part in area_parts):
        raise ValueError("The research zone does not contain both B01 parts.")
    source = processed / "web_source"
    reference = processed / "reference_v1"
    scenario = processed / "real_scenario_v1"
    if any(path.exists() for path in (source, reference, scenario)):
        raise FileExistsError("Use a fresh stage to preserve existing deliveries.")

    hospital_table = inputs["hospitals"]
    population_table = inputs["population_points"]
    hospital_rows = rows(hospital_table)
    hospitals = {row["facility_id"]: row for row in hospital_rows}
    if len(hospitals) != len(hospital_rows) or "" in hospitals:
        raise ValueError("Hospital table has duplicate or blank IDs.")
    if any(row[key] not in {"0", "1", ""} for row in hospital_rows for key in ("out14", "out21", "eligible_extension")):
        raise ValueError("Hospital table has invalid service or eligibility values.")
    facilities_source = inputs["hospital_geojson"]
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
    raster_path = inputs["population_raster"]
    population_rows = rows(population_table)
    ids = {row["grid_id"] for row in population_rows}
    if len(ids) != len(population_rows) or "" in ids:
        raise ValueError("Population table has duplicate or blank IDs.")
    official = {}
    if build_review and "population_grid" not in inputs:
        raise ValueError("Review calculation requires the supplied same-version population grid polygons.")
    if "population_grid" in inputs:
        layer = load_json(inputs["population_grid"])
        if layer.get("type") != "FeatureCollection" or layer.get("crs") is not None or layer.get("dataset_version") != population_version:
            raise ValueError("Expected WGS84 population polygons with the same delivery version.")
        official = {f["properties"]["grid_id"]: f for f in layer["features"]}
        if len(official) != len(layer["features"]) or set(official) != ids:
            raise ValueError("Population polygons and OD point IDs differ.")
    point_scope = [0, 0]
    pixel_scope = [0, 0]
    with rasterio.open(raster_path) as raster:
        if raster.crs is None or raster.crs.to_epsg() != 4547:
            raise ValueError("Expected EPSG:4547 population raster.")
        transformer = Transformer.from_crs(raster.crs, 4326, always_xy=True)
        to_raster = Transformer.from_crs(4326, raster.crs, always_xy=True).transform
        values = raster.read(1, masked=True)
        cells = set()
        for row in population_rows:
            point = Point(float(row["x_4547"]), float(row["y_4547"]))
            expected_lon, expected_lat = transformer.transform(point.x, point.y)
            if max(abs(expected_lon - float(row["lon"])), abs(expected_lat - float(row["lat"]))) > 1e-6:
                raise ValueError(f"Population WGS84 coordinates differ: {row['grid_id']}")
            y, x = raster.index(point.x, point.y)
            if not (0 <= y < raster.height and 0 <= x < raster.width):
                raise ValueError(f"Population point lies outside raster: {row['grid_id']}")
            for index, part in enumerate(area_parts):
                point_scope[index] += int(part.covers(point))
            if (y, x) in cells or not math.isclose(float(values[y, x]), float(row["pop_0_14"]), abs_tol=1e-6, rel_tol=0):
                raise ValueError(f"Population point does not match a unique raster cell: {row['grid_id']}")
            cells.add((y, x))
            corners = [(x, y), (x, y + 1), (x + 1, y + 1), (x + 1, y), (x, y)]
            projected_ring = [raster.transform @ corner for corner in corners]
            pixel = shape({"type": "Polygon", "coordinates": [projected_ring]})
            for index, part in enumerate(area_parts):
                pixel_scope[index] += int(part.intersects(pixel))
            ring = [transformer.transform(*corner) for corner in projected_ring]
            geometry = {"type": "Polygon", "coordinates": [ring]}
            if official:
                feature = official[row["grid_id"]]
                source_geometry = shape(feature["geometry"])
                polygon = transform(source_geometry, to_raster, interleaved=False)
                if polygon.geom_type not in {"Polygon", "MultiPolygon"} or not polygon.is_valid or polygon.is_empty:
                    raise ValueError(f"Invalid population grid polygon: {row['grid_id']}")
                # Permit an official clipped footprint, but require the source cell and demand point.
                if not pixel.buffer(.02).covers(polygon) or not polygon.buffer(.02).covers(point) or not math.isclose(
                    float(feature["properties"]["pop_0_14"]), float(row["pop_0_14"]), abs_tol=1e-6, rel_tol=0
                ):
                    raise ValueError(f"Population polygon differs from raster or OD point: {row['grid_id']}")
                geometry = mapping(source_geometry)
            population.append({
                "type": "Feature", "geometry": geometry,
                "properties": {"grid_id": row["grid_id"], "pop_0_14": float(row["pop_0_14"]),
                               "geometry_status": "source_population_grid" if official else "raster_pixel_reference", "data_label": LABEL},
            })
        if len(cells) != values.count():
            raise ValueError("Population points do not represent all valid raster cells.")

    import shapefile

    road = inputs["motor_roads"]
    if CRS.from_wkt(road.with_suffix(".prj").read_text(encoding="utf-8-sig")).to_epsg() != 4547:
        raise ValueError("Expected EPSG:4547 motor road source.")
    to_display = Transformer.from_crs(4547, 4326, always_xy=True).transform
    roads, road_scope = [], [0, 0]
    with shapefile.Reader(str(road), encoding="gbk") as reader:
        for index, item in enumerate(reader.iterShapeRecords(), 1):
            geometry = shape(item.shape.__geo_interface__)
            if geometry.geom_type not in {"LineString", "MultiLineString"} or geometry.is_empty or not geometry.is_valid:
                raise ValueError(f"Invalid motor-road segment {index}")
            for part_index, part in enumerate(zone_parts):
                road_scope[part_index] += int(part.intersects(geometry))
            road_attrs = item.record.as_dict()
            roads.append({"type": "Feature", "geometry": mapping(transform(geometry, to_display, interleaved=False)),
                          "properties": {"road_id": f"R{index:05d}", "name": road_attrs.get("NAME", ""),
                                         "road_class": road_attrs.get("FCLASS", ""), "data_label": LABEL}})
    bounds = area["features"]
    for boundary in (bounds, zone["features"]):
        for feature in boundary:
            feature["properties"].update(data_label=LABEL, dataset_version=version)
    scope = {"population_points_inside_boundary_parts": point_scope,
             "population_pixels_touching_boundary_parts": pixel_scope,
             "road_segments_touching_research_zone_parts": road_scope,
             "population_points_outside_boundary": len(population_rows) - sum(point_scope)}
    if build_review and "od_receipt" not in inputs:
        raise ValueError("Review calculation requires a delivered OD audit manifest in od_receipt.")
    delivered_od = bind_delivered_od(inputs["od_receipt"], hospital_rows, population_rows, hashes) if build_review else None
    if build_review and (not all(point_scope) or not all(road_scope) or scope["population_points_outside_boundary"]):
        raise ValueError(f"Review calculation requires matching demand and network scope across B01 parts: {scope}")
    reference.mkdir(parents=True)
    files = {}
    for name, features in {"facilities": facilities, "population": population, "roads": roads,
                           "study_area": bounds, "research_zone": zone["features"]}.items():
        path = reference / f"{name}.geojson"
        write_json(path, {"type": "FeatureCollection", "data_label": LABEL, "is_synthetic": False,
                          "dataset_version": version, "analysis_ready": False, "features": features})
        files[name] = {"file": path.name, "count": len(features), "bytes": path.stat().st_size, "sha256": sha256(path)}
    manifest = {"schema_version": 1, "state": "ready", "data_label": LABEL, "is_synthetic": False,
                "dataset_version": version, "analysis_ready": False, "acceptance_status": "pending",
                "display_crs": "EPSG:4326", "analysis_crs": "EPSG:4547", "files": files,
                "counts": {name: value["count"] for name, value in files.items()},
                "source_hashes": hashes, "boundary_version": boundary_version, "population_dataset_version": population_version,
                "facility_statistics": summary(hospitals), "boundary_scope": scope,
                "population_total": sum(f["properties"]["pop_0_14"] for f in population),
                "message_zh": "团队参考图层已接入，正式计算须通过路网距离及研究范围验收。"}
    write_json(reference / "manifest.json", manifest)

    print(json.dumps({"counts": manifest["counts"], "boundary_scope": scope}, ensure_ascii=False), flush=True)
    if not build_review:
        return manifest
    for folder in ("tables", "checks", "network"):
        (source / folder).mkdir(parents=True)
    to_analysis = Transformer.from_crs(4326, 4547, always_xy=True).transform
    for row in hospital_rows:
        row["x_4547"], row["y_4547"] = to_analysis(float(row["lon"]), float(row["lat"]))
    with (source / "tables/hospitals.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(hospital_rows[0]))
        writer.writeheader()
        writer.writerows(hospital_rows)
    shutil.copy2(population_table, source / "tables/population_points.csv")
    for suffix in (".shp", ".shx", ".dbf", ".prj"):
        shutil.copy2(road.with_suffix(suffix), source / "network" / f"motor_roads_candidate_4547{suffix}")
    paths = [*inputs.values(), *(road.with_suffix(suffix) for suffix in (".shx", ".dbf", ".prj")),
             *sorted((source / "tables").iterdir()), *sorted((source / "network").iterdir())]
    write_json(source / "checks/source_manifest.json", [{"source": str(path), "sha256": sha256(path)} for path in paths])
    configuration = source / "source_config.json"
    write_json(configuration, {"d01_root": str(source), "dataset_version": version, "delivered_od": delivered_od})
    build(project, configuration, reference, scenario)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--stage", required=True, type=Path)
    parser.add_argument("--sources", required=True, type=Path, help="Verified source manifest")
    parser.add_argument("--build-review", action="store_true", help="Explicitly generate review-only network scenarios")
    args = parser.parse_args()
    prepare(args.project.resolve(), args.stage.resolve(), args.sources.resolve(), build_review=args.build_review)
