"""Read-only checks for the existing spatial manifest and its delivery extensions."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from pathlib import Path

from pyproj import CRS, Transformer
from shapely import transform
from shapely.geometry import Polygon, shape

LABELS = {"SYNTHETIC_TEST_ONLY", "REAL_REFERENCE_ONLY", "REAL_SOURCE_SCENARIO", "REAL_VALIDATED"}
LAYERS = {
    "facilities": ({"Point"}, "facility_id"),
    "population_points_layer": ({"Point"}, "grid_id"),
    "population": ({"Polygon", "MultiPolygon"}, "grid_id"),
    "roads": ({"LineString", "MultiLineString"}, None),
    "study_area": ({"Polygon", "MultiPolygon"}, None),
    "coverage": ({"Point", "Polygon", "MultiPolygon"}, "grid_id"),
    "optimization": ({"Point", "Polygon", "MultiPolygon"}, "grid_id"),
}
MAP_IDS = {f"{n:02d}" for n in range(1, 12)}
FORMAL_ROLES = {"hospitals", "population_points", "distance_matrix", "metadata", "network_metadata",
                "facilities", "population", "population_points_layer", "roads", "study_area", "population_raster"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def index_records(records, field):
    indexed = {}
    for row in records:
        key = row.get(field)
        if not isinstance(key, str) or not key.strip() or key in indexed:
            raise ValueError(f"Missing or duplicate {field}: {key!r}")
        indexed[key] = row
    return indexed


def csv_index(path, field):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return index_records(csv.DictReader(stream), field)


def close(left, right, tolerance=1e-6):
    return math.isclose(float(left), float(right), abs_tol=tolerance, rel_tol=0)


def audit_raster(path, polygons):
    """Check each original valid cell once, including its value and full footprint."""
    import numpy as np
    import rasterio

    with rasterio.open(path) as raster:
        if raster.crs is None or CRS.from_user_input(raster.crs).to_epsg() != 4547:
            raise ValueError("Population raster must be EPSG:4547")
        pixels = raster.read(1, masked=True)
        if pixels.count() != len(polygons):
            raise ValueError("Raster valid cell count differs from population polygons")
        to_analysis = Transformer.from_crs(4326, 4547, always_xy=True).transform
        seen = set()
        for key, feature in polygons.items():
            geometry = transform(shape(feature["geometry"]), to_analysis, interleaved=False)
            center = geometry.centroid
            row, col = raster.index(center.x, center.y)
            if not (0 <= row < raster.height and 0 <= col < raster.width):
                raise ValueError(f"{key}: polygon outside population raster")
            if (row, col) in seen or np.ma.is_masked(pixels[row, col]):
                raise ValueError(f"{key}: repeated or NoData raster cell")
            seen.add((row, col))
            cell = Polygon([raster.transform @ xy for xy in
                            [(col, row), (col + 1, row), (col + 1, row + 1), (col, row + 1)]])
            if geometry.symmetric_difference(cell).area > max(0.01, cell.area * 1e-6):
                raise ValueError(f"{key}: geometry differs from the source raster cell")
            if not close(pixels[row, col], feature["properties"]["pop_0_14"]):
                raise ValueError(f"{key}: population differs from the source raster cell")


def audit_manifest(manifest_path):
    root = manifest_path.resolve().parent
    manifest = read_json(manifest_path)
    errors, pending, paths, layers = [], [], {}, {}
    label, version = manifest.get("data_label"), manifest.get("dataset_version")
    formal = label == "REAL_VALIDATED"
    if manifest.get("schema_version") != 1 or label not in LABELS or not isinstance(version, str) or not version.strip():
        errors.append("Expected schema_version=1, a known data_label and a dataset_version")
    if manifest.get("display_crs") != "EPSG:4326":
        errors.append("Web GeoJSON requires display_crs=EPSG:4326")
    if formal and (manifest.get("analysis_crs") != "EPSG:4547" or manifest.get("acceptance_status") != "accepted"):
        errors.append("Formal delivery requires EPSG:4547 and an existing acceptance record")
    if not formal and (manifest.get("acceptance_status") == "accepted" or manifest.get("analysis_ready") is True):
        errors.append("Review and reference manifests cannot declare formal readiness")

    files = manifest.get("files", {})
    if not files:
        errors.append("Manifest does not register any files")
    for role, record in files.items():
        try:
            path = (root / record["file"]).resolve()
            if Path(record["file"]).is_absolute() or not path.is_relative_to(root) or not path.is_file():
                raise ValueError("Expected an existing relative file within the delivery directory")
            if path.stat().st_size != record["bytes"] or sha256(path) != record["sha256"]:
                raise ValueError("File size or SHA-256 differs from manifest")
            if role in LAYERS:
                layer = read_json(path)
                if (layer.get("type") != "FeatureCollection" or layer.get("crs") is not None
                        or layer.get("data_label") != label or layer.get("dataset_version") != version):
                    raise ValueError("GeoJSON label/version/CRS differs from delivery")
                types, id_field = LAYERS[role]
                features = layer["features"]
                if len(features) != record["count"]:
                    raise ValueError("Feature count differs from manifest")
                for feature in features:
                    props = feature["properties"]
                    if props.get("data_label", label) != label or props.get("dataset_version", version) != version:
                        raise ValueError("Feature label/version differs from delivery")
                    geometry = shape(feature["geometry"])
                    if geometry.is_empty or not geometry.is_valid or geometry.geom_type not in types or geometry.has_z:
                        raise ValueError("Invalid or unexpected layer geometry")
                    west, south, east, north = geometry.bounds
                    if not (-180 <= west <= east <= 180 and -90 <= south <= north <= 90):
                        raise ValueError("Coordinates outside WGS84 bounds")
                    if label != "SYNTHETIC_TEST_ONLY" and not (113 < west <= east < 116 and 29 < south <= north < 32):
                        raise ValueError("Coordinates outside Wuhan study window")
                indexed = index_records([f["properties"] for f in features], id_field) if id_field else {}
                layers[role] = (features, indexed)
            paths[role] = path
        except (AttributeError, KeyError, OSError, TypeError, ValueError) as error:
            errors.append(f"{role}: {error}")

    missing = sorted(FORMAL_ROLES - paths.keys())
    if missing:
        (errors if formal else pending).append(f"Formal inputs missing: {', '.join(missing)}")
    try:
        for table_role, field, layer_roles in (
            ("hospitals", "facility_id", ("facilities",)),
            ("population_points", "grid_id", ("population_points_layer", "population", "coverage", "optimization")),
        ):
            if table_role not in paths:
                continue
            table = csv_index(paths[table_role], field)
            for role in layer_roles:
                if role not in layers:
                    continue
                features, indexed = layers[role]
                if set(indexed) != set(table):
                    raise ValueError(f"{role}: {field} set differs from {table_role}")
                for feature in features:
                    props = feature["properties"]
                    row = table[props[field]]
                    if field == "grid_id" and not close(props["pop_0_14"], row["pop_0_14"]):
                        raise ValueError(f"{role}: population mismatch for {props[field]}")
                    if role in {"facilities", "population_points_layer"}:
                        lon, lat = feature["geometry"]["coordinates"]
                        if not close(lon, row["lon"], 1e-7) or not close(lat, row["lat"], 1e-7):
                            raise ValueError(f"{role}: coordinates differ for {props[field]}")
        if "population" in layers:
            features, indexed = layers["population"]
            populations = [float(props["pop_0_14"]) for props in indexed.values()]
            if any(not math.isfinite(value) or value < 0 for value in populations):
                raise ValueError("Invalid population value")
            if not close(math.fsum(populations), manifest["population_total"]):
                raise ValueError("Population total differs from manifest")
            if "population_raster" in paths:
                audit_raster(paths["population_raster"], {f["properties"]["grid_id"]: f for f in features})
        if "metadata" in paths:
            metadata = read_json(paths["metadata"])
            if metadata.get("data_label") != label or (metadata.get("source_version") or metadata.get("study_area_version")) != version:
                raise ValueError("Model metadata label/version differs from manifest")
        if formal and not missing:
            from backend.wpgis_api.services.datasets import DatasetService, Settings
            for role in ("hospitals", "population_points", "distance_matrix", "metadata", "network_metadata"):
                suffix = ".json" if role in {"metadata", "network_metadata"} else ".csv"
                if paths[role] != root / (role + suffix):
                    raise ValueError(f"Formal API expects {role + suffix} in the delivery root")
            for key, role in (("roads", "roads"), ("study_area", "study_area"), ("population_grid", "population")):
                configured = metadata.get("geojson_layers", {}).get(key)
                if not configured or (root / configured).resolve() != paths[role]:
                    raise ValueError(f"Formal API {key} layer differs from the verified manifest")
            status = DatasetService(Settings(root, root, root)).inspect("real_validated")
            if status["state"] != "ready":
                raise ValueError("Business API formal gate failed, including table and MapGIS matrix checks")
    except (KeyError, OSError, TypeError, ValueError) as error:
        errors.append(str(error))

    published = set()
    for entry in manifest.get("maps", []):
        try:
            map_id = entry["map_id"]
            if map_id not in MAP_IDS or map_id in published:
                raise ValueError("map_id must be unique and within 01–11")
            if entry.get("dataset_version") != version or entry.get("data_label") != label:
                raise ValueError("Map label/version differs from manifest")
            status = entry["acceptance_status"]
            if status not in {"pending", "review", "accepted"} or (status == "accepted" and not formal):
                raise ValueError("Invalid map acceptance status for this data label")
            if not all(str(entry.get(field) or "").strip() for field in ("title", "owner", "source", "notes")):
                raise ValueError("Map requires title, owner, source and notes")
            if entry.get("time") not in {None, "14:00", "21:00", "comparison"}:
                raise ValueError("Unsupported map time")
            threshold, k = entry.get("threshold_m"), entry.get("k")
            if threshold is not None and (type(threshold) not in {int, float} or not math.isfinite(threshold) or threshold <= 0):
                raise ValueError("Invalid map threshold")
            if k is not None and (type(k) is not int or k < 0):
                raise ValueError("Invalid map K")
            image = paths[entry["figure_role"]]
            with image.open("rb") as stream:
                signature = stream.read(8)
            if not (image.suffix.lower() == ".png" and signature == b"\x89PNG\r\n\x1a\n"
                    or image.suffix.lower() == ".pdf" and signature.startswith(b"%PDF-")):
                raise ValueError("Map figure must be a PNG or PDF")
            if not isinstance(entry["layer_roles"], list):
                raise ValueError("layer_roles must be an array")
            for role in entry["layer_roles"]:
                if role not in paths:
                    raise ValueError(f"Unverified map layer role {role}")
            published.add(map_id)
        except (AttributeError, KeyError, OSError, TypeError, ValueError) as error:
            errors.append(f"maps: {error}")
    return {"dataset_version": version, "data_label": label, "verified_file_count": len(paths),
            "checked_maps": sorted(published), "unregistered_maps": sorted(MAP_IDS - published),
            "errors": errors, "pending": pending, "formal_input_checks_passed": formal and not errors}


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    try:
        report = audit_manifest(args.manifest)
    except (AttributeError, OSError, TypeError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return int(bool(report["errors"]))


if __name__ == "__main__":
    raise SystemExit(main())
