"""Conservative normalization helpers for the M3 real-data intake stage."""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping, Sequence
from typing import Any


_OPEN_VALUES = {"是", "1", "true", "open", "开放", "开放"}
_CLOSED_VALUES = {"否", "0", "false", "closed", "关闭"}
_UNKNOWN_VALUES = {"", "临界", "部分", "不适用", "未知", "待核实", "未标注", "none", "nan"}


def find_header_sheet(sheets: Sequence[tuple[str, Sequence[Any]]], wanted: str) -> str:
    target = "".join(str(wanted or "").split())
    for title, headers in sheets:
        if target in {"".join(str(value or "").split()) for value in headers}:
            return title
    raise ValueError(f"Workbook has no sheet with column: {wanted}")


def _opaque_id(value: Any, field_name: str) -> str:
    if value is None:
        raise ValueError(f"{field_name} is required")
    if isinstance(value, float) and math.isfinite(value) and value.is_integer():
        value = int(value)
    normalized = str(value).strip()
    if not normalized:
        raise ValueError(f"{field_name} is required")
    return normalized


def normalize_open_status(value: Any) -> str:
    """Map explicit binary source values to the CSV contract; leave ambiguity blank."""
    if value is None:
        return ""
    normalized = str(value).strip().casefold()
    if normalized in _OPEN_VALUES:
        return "1"
    if normalized in _CLOSED_VALUES:
        return "0"
    if normalized in _UNKNOWN_VALUES:
        return ""
    raise ValueError(f"Unrecognized opening status: {value!r}")


def _reviewed_age_value(value: Any, age_status: Any) -> str:
    if str(age_status or "").strip() != "已标注" or value is None or value == "":
        return ""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    return str(int(number)) if number.is_integer() else str(number)


def normalize_facility_record(source: Mapping[str, Any]) -> dict[str, Any]:
    """Map MID and source schedule fields while retaining every input field."""
    mid = _opaque_id(source.get("MID"), "MID")
    age_status = source.get("AGE_STAT", source.get("age_status", ""))
    lon = source.get("LON", source.get("lon"))
    lat = source.get("LAT", source.get("lat"))
    return {
        "facility_id": mid,
        "name": str(source.get("NAME", source.get("name", "")) or "").strip(),
        "district": str(source.get("DIST", source.get("district", "")) or "").strip(),
        "lon": lon if lon is not None else "",
        "lat": lat if lat is not None else "",
        "out14": normalize_open_status(source.get("weekday_14", source.get("OPEN14"))),
        "out21": normalize_open_status(source.get("weekday_21", source.get("OPEN21"))),
        "emergency14": normalize_open_status(source.get("emergency_14", source.get("EM14"))),
        "emergency21": normalize_open_status(source.get("emergency_21", source.get("EM21"))),
        "age_min": _reviewed_age_value(source.get("AGE_MIN", source.get("age_min")), age_status),
        "age_max": _reviewed_age_value(source.get("AGE_MAX", source.get("age_max")), age_status),
        "age_eligibility_status": age_status,
        "source_MID": mid,
        "source_fields": dict(source),
    }


def normalize_population_record(
    source: Mapping[str, Any],
    *,
    lon: float,
    lat: float,
    x_4547: float,
    y_4547: float,
    raster_pop_0_14: float,
) -> dict[str, Any]:
    pid = _opaque_id(source.get("pid"), "pid")
    return {
        "grid_id": pid,
        "lon": float(lon),
        "lat": float(lat),
        "x_4547": float(x_4547),
        "y_4547": float(y_4547),
        "pop_00": source.get("pop_00", ""),
        "pop_01": source.get("pop_01", ""),
        "pop_05": source.get("pop_05", ""),
        "pop_10": source.get("pop_10", ""),
        "pop_0_14": float(raster_pop_0_14),
        "pop_0_14_source": source.get("pop_0_14", ""),
        "district": source.get("district", ""),
        "source_pid": pid,
        "source_fields": dict(source),
    }


def compare_population_values(
    point_values: Sequence[float],
    raster_values: Sequence[float],
    *,
    tolerance: float = 0.0051,
) -> dict[str, Any]:
    if len(point_values) != len(raster_values):
        raise ValueError("Population point and raster value counts differ")
    deltas = [float(point) - float(raster) for point, raster in zip(point_values, raster_values)]
    mismatches = [index for index, delta in enumerate(deltas) if abs(delta) > tolerance]
    return {
        "consistent": not mismatches,
        "cell_count": len(deltas),
        "mismatch_count": len(mismatches),
        "mismatch_indices": mismatches,
        "max_abs_delta": max((abs(value) for value in deltas), default=0.0),
        "sum_delta": sum(deltas),
        "tolerance": tolerance,
    }


def summarize_numeric_gaps(values: Sequence[float]) -> dict[str, Any]:
    """Summarize geometric attachment gaps; these values are never route distances."""
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return {"count": 0, "min_m": None, "median_m": None, "p95_m": None, "max_m": None, "over_100m_count": 0}
    rank = 0.95 * (len(ordered) - 1)
    lower = math.floor(rank)
    upper = math.ceil(rank)
    p95 = ordered[lower] + (ordered[upper] - ordered[lower]) * (rank - lower)
    return {
        "count": len(ordered),
        "min_m": round(ordered[0], 3),
        "median_m": round(statistics.median(ordered), 3),
        "p95_m": round(p95, 3),
        "max_m": round(ordered[-1], 3),
        "over_100m_count": sum(value > 100 for value in ordered),
    }


def acceptance_blockers(
    *,
    distance_matrix_present: bool,
    matrix_complete: bool,
    mapgis_route_provenance: bool,
    study_area_confirmed: bool,
    coordinates_verified: bool,
    pediatric_age_resolved: bool,
    group_approved: bool,
) -> list[str]:
    checks = (
        (distance_matrix_present, "distance_matrix_missing"),
        (matrix_complete, "matrix_incomplete"),
        (mapgis_route_provenance, "mapgis_route_provenance_missing"),
        (study_area_confirmed, "study_area_unconfirmed"),
        (coordinates_verified, "coordinates_unverified"),
        (pediatric_age_resolved, "pediatric_age_eligibility_unresolved"),
        (group_approved, "group_approval_missing"),
    )
    return [name for passed, name in checks if not passed]
