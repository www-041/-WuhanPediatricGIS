"""Conservative validation for externally produced road-network distance matrices."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any


REQUIRED_COLUMNS = {"grid_id", "facility_id", "distance_m", "route_status"}
VALID_STATUSES = {"reachable", "unreachable", "unknown"}


def validate_distance_matrix(
    rows: Iterable[Mapping[str, Any]],
    *,
    grid_ids: set[str],
    facility_ids: set[str],
    metadata: Mapping[str, Any],
    max_distance_m: float | None = None,
    threshold_truncated: bool = False,
) -> dict[str, Any]:
    """Validate pair coverage and provenance without converting unknowns to unreachable.

    ``max_distance_m`` is used only to report distances above an analysis threshold.
    The threshold never rewrites statuses or removes rows. A truncated analysis cannot
    be accepted until the team confirms how over-threshold and failed routes differ.
    """
    clean_grids = {str(value).strip() for value in grid_ids}
    clean_facilities = {str(value).strip() for value in facility_ids}
    expected = {(grid, facility) for grid in clean_grids for facility in clean_facilities}
    materialized = list(rows)
    seen: Counter[tuple[str, str]] = Counter()
    unknown_grids: set[str] = set()
    unknown_facilities: set[str] = set()
    invalid_distances = 0
    invalid_statuses = 0
    status_counts: Counter[str] = Counter()
    above_threshold = 0
    above_supported_limit = 0
    missing_columns: set[str] = set()

    for row in materialized:
        missing_columns.update(REQUIRED_COLUMNS - set(row))
        grid = str(row.get("grid_id", "")).strip()
        facility = str(row.get("facility_id", "")).strip()
        if grid not in clean_grids:
            unknown_grids.add(grid or "<blank>")
        if facility not in clean_facilities:
            unknown_facilities.add(facility or "<blank>")
        pair = (grid, facility)
        seen[pair] += 1
        status = str(row.get("route_status", "")).strip().lower()
        if status not in VALID_STATUSES:
            invalid_statuses += 1
            status_counts["invalid"] += 1
            continue
        status_counts[status] += 1
        distance_raw = row.get("distance_m")
        distance_text = "" if distance_raw is None else str(distance_raw).strip()
        if status == "reachable":
            try:
                distance = float(distance_text)
                if not math.isfinite(distance) or distance < 0:
                    raise ValueError
            except (TypeError, ValueError):
                invalid_distances += 1
                continue
            if max_distance_m is not None and distance > max_distance_m:
                above_threshold += 1
            supported_limit = metadata.get("max_supported_distance_m")
            if supported_limit not in (None, ""):
                try:
                    limit = float(supported_limit)
                    if not math.isfinite(limit) or limit <= 0:
                        raise ValueError
                    if distance > limit:
                        above_supported_limit += 1
                except (TypeError, ValueError):
                    pass
        elif distance_text:
            invalid_distances += 1

    present_pairs = set(seen) & expected
    missing_pairs = expected - present_pairs
    duplicates = sum(count - 1 for pair, count in seen.items() if pair in expected and count > 1)
    unknown_route_count = status_counts["unknown"]
    blockers: list[str] = []
    if missing_columns:
        blockers.append("required_columns_missing")
    if missing_pairs:
        blockers.append("matrix_incomplete")
    if duplicates:
        blockers.append("duplicate_pairs_present")
    if unknown_grids or unknown_facilities:
        blockers.append("unknown_foreign_keys_present")
    if invalid_distances:
        blockers.append("invalid_distance_values")
    if invalid_statuses:
        blockers.append("invalid_route_status_values")
    if unknown_route_count:
        blockers.append("unknown_routes_present")
    if metadata.get("distance_unit") != "m":
        blockers.append("distance_unit_m_required")
    if not str(metadata.get("network_method", "")).strip():
        blockers.append("network_method_missing")
    if not str(metadata.get("network_source", "")).strip():
        blockers.append("network_source_missing")
    if not str(metadata.get("network_version", "")).strip():
        blockers.append("network_version_missing")
    if not str(metadata.get("sample_routes_reference", "")).strip():
        blockers.append("sample_routes_reference_missing")
    if metadata.get("analysis_crs") != "EPSG:4547":
        blockers.append("analysis_crs_4547_required")
    if metadata.get("max_supported_distance_m") in (None, ""):
        blockers.append("max_supported_distance_missing")
    else:
        try:
            maximum = float(metadata["max_supported_distance_m"])
            if not math.isfinite(maximum) or maximum <= 0:
                raise ValueError
        except (TypeError, ValueError):
            blockers.append("max_supported_distance_invalid")
    if above_supported_limit:
        blockers.append("distances_exceed_supported_limit")
    if threshold_truncated and metadata.get("threshold_semantics_confirmed") is not True:
        blockers.append("threshold_semantics_unconfirmed")
    for field, blocker in (
        ("study_area_confirmed", "study_area_unconfirmed"),
        ("facility_set_confirmed", "facility_set_unconfirmed"),
        ("network_direction_confirmed", "network_direction_unconfirmed"),
        ("network_access_confirmed", "network_access_unconfirmed"),
        ("group_approved", "group_approval_missing"),
    ):
        if metadata.get(field) is not True:
            blockers.append(blocker)
    if metadata.get("group_approved") is True and not str(metadata.get("approval_reference", "")).strip():
        blockers.append("group_approval_reference_missing")

    return {
        "row_count": len(materialized),
        "expected_pair_count": len(expected),
        "pair_count": len(present_pairs),
        "missing_pair_count": len(missing_pairs),
        "missing_pair_examples": [list(pair) for pair in sorted(missing_pairs)[:20]],
        "duplicate_pair_count": duplicates,
        "unknown_grid_ids": sorted(unknown_grids),
        "unknown_facility_ids": sorted(unknown_facilities),
        "invalid_distance_count": invalid_distances,
        "invalid_route_status_count": invalid_statuses,
        "route_status_counts": dict(status_counts),
        "unknown_route_count": unknown_route_count,
        "above_threshold_count": above_threshold,
        "above_supported_limit_count": above_supported_limit,
        "missing_columns": sorted(missing_columns),
        "matrix_facility_ids": sorted({facility for _, facility in seen if facility}),
        "expected_facility_ids": sorted(clean_facilities),
        "facility_set_matches": {facility for _, facility in seen} == clean_facilities,
        "distance_unit": metadata.get("distance_unit"),
        "network_method": metadata.get("network_method"),
        "network_version": metadata.get("network_version"),
        "max_supported_distance_m": metadata.get("max_supported_distance_m"),
        "threshold_truncated": threshold_truncated,
        "blockers": blockers,
        "acceptance_ready": not blockers,
    }
