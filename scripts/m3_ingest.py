from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import shutil
import stat
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

import rasterio
import shapefile
from openpyxl import load_workbook
from pyproj import CRS, Transformer
from shapely.geometry import LineString, Point, Polygon, shape as make_geometry
from shapely.ops import orient
from shapely.strtree import STRtree

from wpgis.m3_intake import (
    acceptance_blockers,
    compare_population_values,
    normalize_facility_record,
    normalize_population_record,
    find_header_sheet,
    summarize_numeric_gaps,
)


CANDIDATE_LABEL = "REAL_CANDIDATE_PENDING_M3_0"
CRS_ANALYSIS = "EPSG:4547"
CRS_WEB = "EPSG:4326"


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _clean(value: Any) -> Any:
    if value is None:
        return ""
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return ""
    return value


def _header_key(value: Any) -> str:
    return "".join(str(value or "").split())


def _find_column(headers: list[Any], wanted: str) -> int:
    target = _header_key(wanted)
    for index, header in enumerate(headers):
        if _header_key(header) == target:
            return index
    raise ValueError(f"Workbook column is missing: {wanted}")


def _find_sheet_with_column(workbook, wanted: str):
    headers = [
        (sheet.title, next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ()))
        for sheet in workbook.worksheets
    ]
    return workbook[find_header_sheet(headers, wanted)]


def _read_shapefile(path: Path):
    cpg = path.with_suffix(".cpg")
    encoding = "utf-8"
    cpg_value = cpg.read_bytes().decode("ascii", errors="replace").strip() if cpg.exists() else ""
    cpg_key = cpg_value.lower().replace("-", "").replace("_", "")
    if cpg_key in {"gbk", "936", "gb2312", "cp936"} or (not cpg.exists() and "gbk" in path.name.lower()):
        encoding = "gbk"
    reader = shapefile.Reader(str(path), encoding=encoding)
    fields = [field[0] for field in reader.fields[1:]]
    return reader, fields, encoding, cpg_value


def _write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fields is None:
        fields = list(rows[0]) if rows else []
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(value, ensure_ascii=False, default=str) if isinstance(value, (dict, list)) else _clean(value) for key, value in row.items()})


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def _feature(feature_id: str, geometry: dict[str, Any], properties: dict[str, Any]) -> dict[str, Any]:
    props = {key: _clean(value) for key, value in properties.items()}
    props["data_label"] = CANDIDATE_LABEL
    return {"type": "Feature", "id": feature_id, "geometry": geometry, "properties": props}


def _save_feature_collection(path: Path, features: list[dict[str, Any]]) -> None:
    _write_json(path, {"type": "FeatureCollection", "features": features})


def _source_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _validate_archive_copies(archive_dir: Path) -> list[dict[str, Any]]:
    packages = []
    for path in sorted(archive_dir.glob("*.zip")):
        with zipfile.ZipFile(path) as archive:
            bad_member = archive.testzip()
            if bad_member is not None:
                raise ValueError(f"ZIP CRC check failed: {path.name}: {bad_member}")
            packages.append({"archive": path.name, "sha256": _source_hash(path), "crc": "ok", "entries": len(archive.infolist())})
    return packages


def _validate_nested_archives(extracted_dir: Path) -> list[dict[str, Any]]:
    results = []
    for path in sorted(extracted_dir.rglob("*.zip")):
        with zipfile.ZipFile(path) as archive:
            bad_member = archive.testzip()
            if bad_member is not None:
                raise ValueError(f"Nested ZIP CRC check failed: {path.name}: {bad_member}")
            results.append({"archive": str(path.relative_to(extracted_dir)), "crc": "ok", "entries": len(archive.infolist())})
    return results


def _audit_shapefiles(root: Path) -> list[dict[str, Any]]:
    findings = []
    for path in sorted(root.rglob("*.shp")):
        required = [path.with_suffix(suffix) for suffix in (".shx", ".dbf", ".prj")]
        reader, fields, encoding, cpg = _read_shapefile(path)
        prj = path.with_suffix(".prj")
        crs = CRS.from_wkt(prj.read_text(encoding="utf-8", errors="replace")) if prj.exists() else None
        findings.append({
            "path": str(path.relative_to(root)),
            "record_count": len(reader),
            "shape_type": reader.shapeTypeName,
            "fields": fields,
            "cpg": cpg or None,
            "encoding_read": encoding,
            "crs": crs.to_string() if crs else None,
            "crs_authority": crs.to_authority() if crs else None,
            "missing_sidecars": [sidecar.suffix for sidecar in required if not sidecar.exists()],
        })
    return findings


def _ring_polygon(reader: shapefile.Reader) -> Polygon:
    if len(reader) != 1:
        raise ValueError("Candidate boundary should contain exactly one feature for review")
    shape = reader.shape(0)
    starts = list(shape.parts) + [len(shape.points)]
    rings = [shape.points[starts[i]:starts[i + 1]] for i in range(len(starts) - 1)]
    if len(rings) != 1:
        raise ValueError("Candidate boundary has multiple rings; ring grouping needs GIS review")
    polygon = Polygon(rings[0])
    return orient(polygon, sign=1.0)


def _transform_coords(coords: list[tuple[float, float]], transformer: Transformer) -> list[list[float]]:
    xs, ys = zip(*coords)
    tx, ty = transformer.transform(xs, ys)
    return [[float(x), float(y)] for x, y in zip(tx, ty)]


def _convert_roads(path: Path, output: Path, transformer: Transformer, source_layer: str) -> tuple[int, dict[str, int]]:
    reader, fields, _, _ = _read_shapefile(path)
    features = []
    direction_counts: Counter[tuple[str, bool, bool]] = Counter()
    for record_number, (record, shp) in enumerate(zip(reader.records(), reader.shapes()), start=1):
        values = dict(zip(fields, record))
        points = list(shp.points)
        starts = list(shp.parts) + [len(points)]
        parts = [points[starts[index]:starts[index + 1]] for index in range(len(starts) - 1)]
        transformed = [_transform_coords([(float(x), float(y)) for x, y in part], transformer) for part in parts]
        if len(transformed) == 1:
            geometry = {"type": "LineString", "coordinates": transformed[0]}
        else:
            geometry = {"type": "MultiLineString", "coordinates": transformed}
        props = {field: _clean(value) for field, value in values.items()}
        props["source_layer"] = source_layer
        features.append(_feature(str(values.get("OSM_ID", record_number)) + ":" + str(record_number), geometry, props))
        if source_layer == "motor_vehicle":
            forward = float(values["F0T0IMP"])
            reverse = float(values["T0F0IMP"])
            direction_counts[(str(values["ONEWAY"]), forward == -1, reverse == -1)] += 1
    _save_feature_collection(output, features)
    return len(features), {str(key): value for key, value in direction_counts.items()}


def ingest(incoming: Path, project_root: Path, output_dir: Path | None = None) -> dict[str, Any]:
    incoming = incoming.resolve()
    project_root = project_root.resolve()
    output_dir = (output_dir or project_root / "data" / "processed" / "pending_m3_0").resolve()
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"Refusing to overwrite non-empty candidate directory: {output_dir}")
    if output_dir.exists() and not output_dir.resolve().is_relative_to(project_root / "data" / "processed"):
        raise ValueError("Candidate output must remain under data/processed")

    extracted = incoming / "extracted"
    source_zips = _validate_archive_copies(incoming / "source_archives")
    nested_zips = _validate_nested_archives(extracted)
    pop_shp = next(extracted.rglob("*人口需求点*.shp"))
    pop_tif = next(extracted.rglob("*child_0_14*.tif"))
    facility_wgs_shp = next(p for p in extracted.rglob("*.shp") if p.name.endswith("WGS84.shp"))
    facility_gcj_shp = next(p for p in extracted.rglob("*.shp") if "GCJ02" in p.name)
    facility_geojson = next(extracted.rglob("*.geojson"))
    drive_shp = next(extracted.rglob("roads_drive_split_gbk.shp"))
    cycle_shp = next(extracted.rglob("roads_cycle_split_gbk.shp"))
    candidate_boundary_shp = next(extracted.rglob("wuchang_boundary.shp"))
    candidate_zone_shp = next(extracted.rglob("research_zone.shp"))
    master_xlsx = next(extracted.rglob("01_*.xlsx"))
    service_xlsx = next(extracted.rglob("02_*.xlsx"))

    output_dir.mkdir(parents=True, exist_ok=True)
    layers_dir = output_dir / "layers"
    layers_dir.mkdir()

    # Population: projected coordinates are the analysis source; transform to WGS84 for WebGIS.
    pop_reader, pop_fields, pop_encoding, pop_cpg = _read_shapefile(pop_shp)
    pi = {name: index for index, name in enumerate(pop_fields)}
    if not {"pid", "x_gk", "y_gk", "pop_00", "pop_01", "pop_05", "pop_10", "pop_0_14"}.issubset(pi):
        raise ValueError("Population point Shapefile does not satisfy the expected M3 fields")
    pop_to_web = Transformer.from_crs(CRS_ANALYSIS, CRS_WEB, always_xy=True)
    pop_records = list(pop_reader.records())
    population_rows = []
    population_features = []
    raster_values = []
    point_values = []
    age_group_deltas = []
    point_xy = []
    with rasterio.open(pop_tif) as raster:
        if raster.crs is None or raster.crs.to_epsg() != 4547:
            raise ValueError("Population GeoTIFF is not EPSG:4547")
        for record in pop_records:
            source = dict(zip(pop_fields, record))
            x, y = float(source["x_gk"]), float(source["y_gk"])
            raster_sample = float(list(raster.sample([(x, y)]))[0][0])
            if math.isclose(raster_sample, float(raster.nodata or -99999), abs_tol=1e-6):
                raise ValueError(f"Population point {source['pid']} samples NoData")
            lon, lat = pop_to_web.transform(x, y)
            row = normalize_population_record(source, lon=lon, lat=lat, x_4547=x, y_4547=y, raster_pop_0_14=raster_sample)
            row["coordinate_source"] = "population Shapefile x_gk/y_gk transformed from EPSG:4547"
            row["data_label"] = CANDIDATE_LABEL
            population_rows.append(row)
            point_values.append(float(source["pop_0_14"]))
            raster_values.append(raster_sample)
            age_sum = sum(float(source[key]) for key in ("pop_00", "pop_01", "pop_05", "pop_10"))
            age_group_deltas.append(age_sum - float(source["pop_0_14"]))
            point_xy.append((x, y))
            props = {key: value for key, value in row.items() if key != "source_fields"}
            props.update({"source_fields": source, "attachment_gap_m": None})
            population_features.append(_feature(row["grid_id"], {"type": "Point", "coordinates": [lon, lat]}, props))
        valid_raster = raster.read(1, masked=True).compressed()
        raster_sum = float(valid_raster.sum())
        valid_raster_cells = int(len(valid_raster))
    population_values_check = compare_population_values(point_values, raster_values, tolerance=0.0051)
    pid_values = [str(row["grid_id"]) for row in population_rows]
    population_validation = {
        "record_count": len(population_rows),
        "unique_grid_id_count": len(set(pid_values)),
        "blank_or_duplicate_grid_id_count": len(pid_values) - len(set(pid_values)) + sum(not value for value in pid_values),
        "valid_raster_cells": valid_raster_cells,
        "raster_sum": raster_sum,
        "population_point_table_sum_rounded_2dp": sum(point_values),
        "raster_point_sample_comparison": population_values_check,
        "age_groups": {key: round(sum(float(row[key]) for row in pop_records), 2) for key in ("pop_00", "pop_01", "pop_05", "pop_10", "pop_0_14")},
        "max_abs_row_age_group_sum_delta": max((abs(value) for value in age_group_deltas), default=0.0),
        "row_age_group_deltas_over_0_01": sum(abs(value) > 0.010001 for value in age_group_deltas),
        "source_shapefile_crs": "EPSG:4547",
        "web_geojson_crs": "EPSG:4326",
        "shapefile_encoding": pop_encoding,
        "source_cpg": pop_cpg,
    }
    if population_validation["blank_or_duplicate_grid_id_count"]:
        raise ValueError("Population IDs are blank or duplicated")
    if not population_values_check["consistent"]:
        raise ValueError("Population points do not match raster values within two-decimal source tolerance")

    # Hospital coordinates: use the supplied WGS84 layer only; keep GCJ-02 inputs out of the web layer.
    wgs_reader, wgs_fields, wgs_encoding, wgs_cpg = _read_shapefile(facility_wgs_shp)
    gcj_reader, gcj_fields, gcj_encoding, gcj_cpg = _read_shapefile(facility_gcj_shp)
    wgs_index = {name: index for index, name in enumerate(wgs_fields)}
    gcj_index = {name: index for index, name in enumerate(gcj_fields)}
    wgs_records = list(wgs_reader.records())
    wgs_shapes = wgs_reader.shapes()
    gcj_records = list(gcj_reader.records())
    gcj_shapes = gcj_reader.shapes()
    gcj_ids = {str(record[gcj_index["MID"]]): shape.points[0] for record, shape in zip(gcj_records, gcj_shapes)}
    wgs_ids = {str(record[wgs_index["MID"]]).strip() for record in wgs_records}
    if wgs_ids != set(gcj_ids):
        raise ValueError("WGS84 and GCJ-02 facility layers do not have identical MID sets")
    source_geojson = json.loads(facility_geojson.read_text(encoding="utf-8-sig"))
    source_features = source_geojson.get("features", [])
    source_geojson_by_id = {str(feature.get("properties", {}).get("MID", "")).strip(): feature for feature in source_features}
    if source_geojson.get("type") != "FeatureCollection" or set(source_geojson_by_id) != wgs_ids or len(source_geojson_by_id) != len(source_features):
        raise ValueError("Supplier WGS84 GeoJSON is not a unique 1:1 MID match to the WGS84 Shapefile")
    wgs_xy_by_id = {str(record[wgs_index["MID"]]).strip(): shape.points[0] for record, shape in zip(wgs_records, wgs_shapes)}
    geojson_delta = [
        math.hypot(float(source_geojson_by_id[mid]["geometry"]["coordinates"][0]) - xy[0], float(source_geojson_by_id[mid]["geometry"]["coordinates"][1]) - xy[1])
        for mid, xy in wgs_xy_by_id.items()
    ]
    if max(geojson_delta, default=0.0) > 1e-9:
        raise ValueError("Supplier WGS84 GeoJSON point coordinates disagree with the WGS84 Shapefile")

    master_book = load_workbook(master_xlsx, data_only=True, read_only=True)
    master_sheet = _find_sheet_with_column(master_book, "机构ID")
    master_rows = list(master_sheet.values)
    master_headers = list(master_rows[0])
    master_map = {_header_key(value): index for index, value in enumerate(master_headers)}
    master_by_id = {str(row[master_map[_header_key("机构ID")]]).strip(): dict(zip(master_headers, row)) for row in master_rows[1:] if row[master_map[_header_key("机构ID")]] is not None}

    service_book = load_workbook(service_xlsx, data_only=True, read_only=True)
    service_sheet = _find_sheet_with_column(service_book, "机构ID")
    service_rows = list(service_sheet.values)
    service_headers = list(service_rows[0])
    service_map = {_header_key(value): index for index, value in enumerate(service_headers)}
    service_by_id = {str(row[service_map[_header_key("机构ID")]]).strip(): dict(zip(service_headers, row)) for row in service_rows[1:] if row[service_map[_header_key("机构ID")]] is not None}
    clean_by_id = {key: value for key, value in master_by_id.items()}

    schedule_keys = {
        "weekday_14": "工作日14:00普通儿科门诊",
        "weekday_21": "工作日21:00普通儿科门诊",
        "emergency_14": "14:00急诊可及",
        "emergency_21": "21:00急诊可及",
        "weekday_hours": "工作日门诊时段",
        "open_days_14": "14:00开放日",
        "open_days_21": "21:00开放日",
        "decision_14": "14:00判定说明",
        "decision_21": "21:00判定说明",
        "clinic_nature": "门诊性质",
    }
    standard_facilities = []
    facility_source_summary = {"GCJ_shape_crs": "EPSG:4490 (metadata only; not a valid declaration for GCJ-02)", "WGS84_shape_crs": "EPSG:4326", "GeoJSON_member": "CRS84"}
    facility_to_analysis = Transformer.from_crs(CRS_WEB, CRS_ANALYSIS, always_xy=True)
    coord_gaps = []
    for record, shape in zip(wgs_records, wgs_shapes):
        mid = str(record[wgs_index["MID"]]).strip()
        source_shp = dict(zip(wgs_fields, record))
        x_web, y_web = map(float, shape.points[0])
        x_4547, y_4547 = facility_to_analysis.transform(x_web, y_web)
        master = clean_by_id.get(mid, {})
        service = service_by_id.get(mid, {})
        service_values = {key: service.get(next((header for header in service_headers if _header_key(header) == _header_key(source_header)), "")) for key, source_header in schedule_keys.items()}
        master_age_status = master.get("年龄标注状态", source_shp.get("AGE_STAT", ""))
        source = {
            **source_shp,
            "LON": x_web,
            "LAT": y_web,
            "AGE_MIN": master.get("收治年龄下限", source_shp.get("AGE_MIN", "")),
            "AGE_MAX": master.get("收治年龄上限", ""),
            "AGE_STAT": master_age_status,
            "weekday_14": service_values["weekday_14"],
            "weekday_21": service_values["weekday_21"],
            "emergency_14": service_values["emergency_14"],
            "emergency_21": service_values["emergency_21"],
            "source_service_fields": service_values,
            "source_master_fields": master,
            "coordinate_source": "supplier-provided WGS84 Shapefile/GeoJSON; independent transform provenance pending",
            "source_archive": "武昌区及其周边_医疗机构数据.zip",
            "source_layer": facility_wgs_shp.name,
        }
        normalized = normalize_facility_record(source)
        normalized.update({
            "x_4547": x_4547,
            "y_4547": y_4547,
            "source_coordinate_crs": CRS_WEB,
            "analysis_crs": CRS_ANALYSIS,
            "source_tier": source_shp.get("TIER", ""),
            "bank": source_shp.get("BANK", ""),
            "emergency14": normalized["emergency14"],
            "emergency21": normalized["emergency21"],
            "eligible_extension": "",
            "source_OPEN14": source_shp.get("OPEN14", ""),
            "source_OPEN21": source_shp.get("OPEN21", ""),
            "weekday_hours_raw": service_values["weekday_hours"],
            "open_days_14_raw": service_values["open_days_14"],
            "open_days_21_raw": service_values["open_days_21"],
            "decision_14_raw": service_values["decision_14"],
            "decision_21_raw": service_values["decision_21"],
            "clinic_nature_raw": service_values["clinic_nature"],
            "source_WGS84_layer": str(facility_wgs_shp.relative_to(extracted)),
            "data_label": CANDIDATE_LABEL,
        })
        standard_facilities.append(normalized)
        gcj_point = gcj_ids.get(mid)
        coord_gaps.append({"facility_id": mid, "gcj02_lon": gcj_point[0] if gcj_point else "", "gcj02_lat": gcj_point[1] if gcj_point else "", "wgs84_lon": x_web, "wgs84_lat": y_web, "coordinate_pair_distance_approx_m": math.hypot((x_web - gcj_point[0]) * 96000, (y_web - gcj_point[1]) * 111000) if gcj_point else ""})
    facility_ids = [str(row["facility_id"]) for row in standard_facilities]
    if len(facility_ids) != len(set(facility_ids)) or set(facility_ids) != set(service_by_id):
        raise ValueError("Hospital and service workbook IDs do not match uniquely")
    status_counts = {
        "out14": dict(Counter(str(row["out14"]) for row in standard_facilities)),
        "out21": dict(Counter(str(row["out21"]) for row in standard_facilities)),
        "emergency14": dict(Counter(str(row["emergency14"]) for row in standard_facilities)),
        "emergency21": dict(Counter(str(row["emergency21"]) for row in standard_facilities)),
        "age_eligibility_status": dict(Counter(str(row["age_eligibility_status"]) for row in standard_facilities)),
    }

    # Candidate boundaries and road geometries are all transformed from EPSG:4547 to WGS84.
    analysis_to_web = Transformer.from_crs(CRS_ANALYSIS, CRS_WEB, always_xy=True)
    boundary_reader, boundary_fields, _, _ = _read_shapefile(candidate_boundary_shp)
    boundary_polygon = _ring_polygon(boundary_reader)
    zone_reader, zone_fields, _, _ = _read_shapefile(candidate_zone_shp)
    zone_polygon = _ring_polygon(zone_reader)
    boundary_ring = _transform_coords(list(boundary_polygon.exterior.coords), analysis_to_web)
    zone_ring = _transform_coords(list(zone_polygon.exterior.coords), analysis_to_web)
    _save_feature_collection(layers_dir / "wuchang_boundary_candidate.geojson", [_feature("candidate-wuchang-boundary", {"type": "Polygon", "coordinates": [boundary_ring]}, {"NAME": "武昌区候选边界", "boundary_status": "unconfirmed", "source": str(candidate_boundary_shp.relative_to(extracted)), "area_km2_source": boundary_reader.record(0)[[x[0] for x in boundary_reader.fields[1:]].index("AREA_KM2")]})])
    _save_feature_collection(layers_dir / "research_zone_candidate.geojson", [_feature("candidate-research-zone", {"type": "Polygon", "coordinates": [zone_ring]}, {"NAME": "武昌区及周边5km候选范围", "boundary_status": "unconfirmed", "source": str(candidate_zone_shp.relative_to(extracted))})])

    drive_reader, drive_fields, drive_encoding, drive_cpg = _read_shapefile(drive_shp)
    drive_records = list(drive_reader.records())
    road_geometries = [make_geometry(shape.__geo_interface__) for shape in drive_reader.shapes()]
    road_tree = STRtree(road_geometries)
    facility_points = []
    for row in standard_facilities:
        point = Point(float(row["x_4547"]), float(row["y_4547"]))
        facility_points.append((row, point, float(point.distance(road_geometries[int(road_tree.nearest(point))]))))
    population_points = []
    for row in population_rows:
        point = Point(float(row["x_4547"]), float(row["y_4547"]))
        population_points.append((row, point, float(point.distance(road_geometries[int(road_tree.nearest(point))]))))

    facility_review_rows = []
    road_attachment_rows = []
    for row, point, gap in facility_points:
        in_boundary = bool(boundary_polygon.covers(point))
        in_zone = bool(zone_polygon.covers(point))
        issue_tags = []
        district = str(row["district"])
        if district == "武昌区" and not in_boundary:
            issue_tags.append("district_label_outside_candidate_boundary")
        if district != "武昌区" and in_boundary:
            issue_tags.append("non_wuchang_district_inside_candidate_boundary")
        if not in_zone:
            issue_tags.append("outside_candidate_5km_zone")
        if gap > 100:
            issue_tags.append("motor_road_attachment_gap_over_100m")
        if row["out14"] == "" or row["out21"] == "":
            issue_tags.append("scenario_status_unknown_or_partial")
        if str(row["age_eligibility_status"]) != "已标注":
            issue_tags.append("pediatric_age_eligibility_pending")
        if str(row.get("source_fields", {}).get("NEEDCHK", "")) == "是":
            issue_tags.append("source_requires_manual_recheck")
        review = {
            "facility_id": row["facility_id"],
            "name": row["name"],
            "district_source": row["district"],
            "source_tier": row["source_tier"],
            "bank": row["bank"],
            "inside_candidate_wuchang_boundary": in_boundary,
            "inside_candidate_5km_zone": in_zone,
            "planar_motor_road_attachment_gap_m": round(gap, 3),
            "not_a_route_distance": True,
            "out14": row["out14"],
            "out21": row["out21"],
            "emergency14": row["emergency14"],
            "emergency21": row["emergency21"],
            "age_eligibility_status": row["age_eligibility_status"],
            "review_flags": ";".join(issue_tags),
        }
        facility_review_rows.append(review)
        road_attachment_rows.append({"entity_type": "facility", "entity_id": row["facility_id"], "analysis_crs": CRS_ANALYSIS, "nearest_motor_road_attachment_gap_m": round(gap, 3), "measure_type": "planar point-to-polyline gap", "not_a_network_route_distance": True, "outside_candidate_5km_zone": not in_zone})
    for row, point, gap in population_points:
        road_attachment_rows.append({"entity_type": "population_grid", "entity_id": row["grid_id"], "analysis_crs": CRS_ANALYSIS, "nearest_motor_road_attachment_gap_m": round(gap, 3), "measure_type": "planar point-to-polyline gap", "not_a_network_route_distance": True, "outside_candidate_5km_zone": not bool(zone_polygon.covers(point))})

    facility_geojson_features = []
    for row in standard_facilities:
        props = {key: value for key, value in row.items() if key != "source_fields"}
        props["source_fields"] = row["source_fields"]
        facility_geojson_features.append(_feature(row["facility_id"], {"type": "Point", "coordinates": [float(row["lon"]), float(row["lat"])]}, props))
    _save_feature_collection(layers_dir / "facilities.geojson", facility_geojson_features)
    _save_feature_collection(layers_dir / "population.geojson", population_features)

    drive_count, direction_counts = _convert_roads(drive_shp, layers_dir / "roads_motor_vehicle.geojson", analysis_to_web, "motor_vehicle")
    cycle_count, _ = _convert_roads(cycle_shp, layers_dir / "roads_cycle.geojson", analysis_to_web, "cycle")

    facility_fields = [key for key in standard_facilities[0] if key != "source_fields"] + ["source_fields_json"]
    for row in standard_facilities:
        row["source_fields_json"] = row.pop("source_fields")
    population_fields = [key for key in population_rows[0] if key != "source_fields"] + ["source_fields_json"]
    for row in population_rows:
        row["source_fields_json"] = row.pop("source_fields")
    _write_csv(output_dir / "hospitals.csv", standard_facilities, facility_fields)
    _write_csv(output_dir / "population_points.csv", population_rows, population_fields)

    # Preserve the delivery team's issue log as an ID-mapped review table; nothing is removed.
    master_issue_sheet = next(sheet for sheet in master_book.worksheets if sheet.max_row == 136 and sheet.max_column == 8)
    issue_rows = list(master_issue_sheet.values)
    issue_headers = list(issue_rows[0])
    issue_map = {_header_key(value): index for index, value in enumerate(issue_headers)}
    issue_output = []
    for values in issue_rows[1:]:
        original = dict(zip(issue_headers, values))
        if all(value is None for value in values):
            continue
        row = {
            "facility_id": str(values[issue_map[_header_key("机构ID")]] or "").strip(),
            "issue_category": values[issue_map[_header_key("问题类别")]],
            "severity": values[issue_map[_header_key("严重程度")]],
            "district_source": values[issue_map[_header_key("区划")]],
            "tier_source": values[issue_map[_header_key("圈层")]],
            "description": values[issue_map[_header_key("问题描述")]],
            "recommended_action": values[issue_map[_header_key("建议处理")]],
            "source_fields_json": original,
        }
        issue_output.append(row)
    _write_csv(incoming / "reports" / "hospital_source_quality_issues.csv", issue_output)
    _write_csv(incoming / "reports" / "facility_review.csv", facility_review_rows)
    _write_csv(incoming / "reports" / "road_attachment_gaps.csv", road_attachment_rows)

    boundary_mismatches = [row for row in facility_review_rows if "district_label_outside_candidate_boundary" in row["review_flags"] or "non_wuchang_district_inside_candidate_boundary" in row["review_flags"]]
    outside_zone = [row for row in facility_review_rows if not row["inside_candidate_5km_zone"]]
    high_attachment_gaps = [row for row in facility_review_rows if float(row["planar_motor_road_attachment_gap_m"]) > 100]
    recheck_count = sum("source_requires_manual_recheck" in row["review_flags"] for row in facility_review_rows)
    facility_gap_summary = summarize_numeric_gaps([gap for _, _, gap in facility_points])
    population_gap_summary = summarize_numeric_gaps([gap for _, _, gap in population_points])
    road_status = {
        "motor_vehicle_features": drive_count,
        "cycle_features": cycle_count,
        "analysis_crs": CRS_ANALYSIS,
        "source_encoding_motor_vehicle": drive_encoding,
        "source_cpg_motor_vehicle": drive_cpg,
        "weight_fields": [field for field in ("ONEWAY", "F0T0IMP", "T0F0IMP", "LEN_M", "IN_STUDY") if field in drive_fields],
        "oneway_direction_cross_tab": direction_counts,
        "negative_weight_values_other_than_minus_one": sum(float(record[drive_fields.index(field)]) < 0 and float(record[drive_fields.index(field)]) != -1 for record in drive_records for field in ("F0T0IMP", "T0F0IMP")),
        "note": "Geometric point-to-road gaps are diagnostics only. No route distance or distance_matrix.csv was created.",
    }

    # Search only incoming deliveries and formal real-data directories; the M1 test matrix is excluded.
    matrix_files = [path for path in incoming.rglob("distance_matrix.csv") if "test" not in {part.lower() for part in path.parts}]
    accepted_dir = project_root / "data" / "processed" / "accepted_v1"
    accepted_matrix = accepted_dir / "distance_matrix.csv"
    matrix_present = accepted_matrix.exists() or bool(matrix_files)
    blockers = acceptance_blockers(
        distance_matrix_present=matrix_present,
        matrix_complete=False,
        mapgis_route_provenance=False,
        study_area_confirmed=False,
        coordinates_verified=False,
        pediatric_age_resolved=False,
        group_approved=False,
    )
    source_archive_names = [path.name for path in (incoming / "source_archives").glob("*.zip")]
    metadata = {
        "data_label": CANDIDATE_LABEL,
        "acceptance_status": "pending",
        "source": source_archive_names,
        "source_version": "incoming_m3_0_2026-11-24",
        "prepared_at": datetime.now(timezone.utc).isoformat(),
        "research_area": "待组内确认；当前边界文件仅为候选区界",
        "crs_geographic": CRS_WEB,
        "projection_analysis": CRS_ANALYSIS,
        "district_verified": False,
        "distance_method": "待MapGIS网络分析并提交完整distance_matrix.csv；未计算路网距离",
        "distance_unit": "m",
        "distance_matrix": None,
        "geojson_layers": {
            "facilities": "layers/facilities.geojson",
            "population": "layers/population.geojson",
            "roads": "layers/roads_motor_vehicle.geojson",
            "roads_cycle": "layers/roads_cycle.geojson",
            "wuchang_boundary_candidate": "layers/wuchang_boundary_candidate.geojson",
            "research_zone_candidate": "layers/research_zone_candidate.geojson",
        },
        "coordinate_notes": "医院网页坐标仅使用组员提供的WGS84标注图层；GCJ-02点集EPSG:4490标注不作为有效投影定义。GCJ-02到WGS84的独立转换方法与控制点验证仍待组员确认。",
        "acceptance_blockers": blockers,
        "notes": "此目录是M3.0候选数据，不是accepted_v1。年龄、区界、来源坐标转换和完整路网距离均未完成组内验收。",
    }
    _write_json(output_dir / "metadata.json", metadata)

    hospital_status_count = {
        key: dict(Counter(str(row[key]) for row in standard_facilities))
        for key in ("out14", "out21", "emergency14", "emergency21", "age_eligibility_status")
    }
    report = {
        "stage": "M3.0",
        "status": "candidate_import_complete_acceptance_pending",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_archives": source_zips,
        "nested_archives": nested_zips,
        "shapefile_audit": _audit_shapefiles(extracted),
        "population": population_validation,
        "hospital": {
            "feature_count": len(standard_facilities),
            "unique_facility_id_count": len(set(facility_ids)),
            "service_workbook_rows": len(service_by_id),
            "hospital_quality_issue_rows": len(issue_output),
            "hospital_quality_issue_unique_ids": len({row["facility_id"] for row in issue_output}),
            "hospital_quality_issue_counts": dict(Counter(str(row["issue_category"]) for row in issue_output)),
            "normalized_status_counts": hospital_status_count,
            "GCJ02_layer_declared_crs": "EPSG:4490 (invalid declaration for GCJ-02; not used for WGS output)",
            "WGS84_layer_crs": "EPSG:4326",
            "GeoJSON_source_crs": "OGC:CRS84",
            "WGS84_GeoJSON_vs_Shapefile_max_coordinate_delta_deg": max(geojson_delta, default=0.0),
            "geographic coordinate pair separation_m": {
                "min": min(float(row["coordinate_pair_distance_approx_m"]) for row in coord_gaps),
                "median": sorted(float(row["coordinate_pair_distance_approx_m"]) for row in coord_gaps)[len(coord_gaps) // 2],
                "max": max(float(row["coordinate_pair_distance_approx_m"]) for row in coord_gaps),
            },
            "source_location_recheck_yes_count": recheck_count,
            "candidate_boundary_inside_count": sum(bool(row["inside_candidate_wuchang_boundary"]) for row in facility_review_rows),
            "candidate_boundary_mismatch_count": len(boundary_mismatches),
            "candidate_boundary_mismatch_ids": [row["facility_id"] for row in boundary_mismatches],
            "outside_candidate_5km_zone_count": len(outside_zone),
            "outside_candidate_5km_zone_ids": [row["facility_id"] for row in outside_zone],
            "planar_road_attachment_gap_over_100m_count": len(high_attachment_gaps),
            "planar_road_attachment_gap_over_100m_ids": [row["facility_id"] for row in high_attachment_gaps],
            "planar_motor_road_attachment_gap_summary_m": facility_gap_summary,
            "population_planar_motor_road_attachment_gap_summary_m": population_gap_summary,
            "note": "The source label distinction is retained. Ordinary pediatric outpatient flags and emergency availability are separate; unknown, partial, critical, and not-applicable states remain blank in binary contract fields.",
        },
        "roads": road_status,
        "candidate_output_dir": str(output_dir.relative_to(project_root)),
        "candidate_output_rows": {"hospitals.csv": len(standard_facilities), "population_points.csv": len(population_rows), "distance_matrix.csv": 0},
        "distance_matrix": {"present": matrix_present, "files_found_in_incoming": [str(path.relative_to(project_root)) for path in matrix_files], "accepted_v1_matrix_exists": accepted_matrix.exists(), "status": "missing" if not matrix_present else "present_but_unvalidated"},
        "acceptance_blockers": blockers,
        "acceptance_status": "pending",
        "formal_data_mode_must_remain_pending": True,
        "access_distance_semantics": "Point-to-line planar gap in EPSG:4547 is only a network-attachment diagnostic; it is not a route distance and is not used in coverage/MCLP.",
    }
    _write_json(incoming / "reports" / "m3_0_data_acceptance_report.json", report)
    _write_json(incoming / "reports" / "population_validation.json", population_validation)
    _write_json(incoming / "intake_inspection.json", {"source_archives": source_zips, "nested_archives": nested_zips, "shapefiles": report["shapefile_audit"], "population": population_validation, "hospital": report["hospital"], "roads": road_status})
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Import the M3.0 GIS deliveries into a pending candidate directory.")
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--incoming", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    root = args.project_root.resolve()
    incoming = (args.incoming or root / "data" / "incoming").resolve()
    try:
        report = ingest(incoming, root, args.output)
    except Exception as exc:
        parser.exit(2, f"M3.0 intake failed: {exc}\n")
    print(json.dumps({"acceptance_status": report["acceptance_status"], "candidate_output": report["candidate_output_dir"], "hospitals": report["hospital"]["feature_count"], "population_points": report["population"]["record_count"], "distance_matrix": report["distance_matrix"], "blockers": report["acceptance_blockers"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
