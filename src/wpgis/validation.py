import math
from itertools import product

import pandas as pd

from .domain import Dataset, ValidationIssue, ValidationReport


REQUIRED = {
    "hospitals.csv": ("facility_id", "name", "district", "lon", "lat", "out14", "out21"),
    "population_points.csv": ("grid_id", "lon", "lat", "pop_0_14"),
    "distance_matrix.csv": ("grid_id", "facility_id", "distance_m"),
}
SCHEDULE_REQUIRED = ("facility_id", "service_type", "day_type", "start_time", "end_time", "age_min", "age_max")
ROUTE_STATUS = {"reachable", "unreachable", "unknown"}
SERVICE_TYPES = {"outpatient_pediatrics"}
DAY_TYPES = {"weekday", "weekend", "holiday"}


def _num(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _issue(code, message, filename, row=None, record_id=None):
    return ValidationIssue(code=code, message=message, file=filename, row=row, record_id=record_id)


def validate_dataset(dataset: Dataset) -> ValidationReport:
    errors, warnings = [], []
    tables = {
        "hospitals.csv": dataset.hospitals,
        "population_points.csv": dataset.population,
        "distance_matrix.csv": dataset.distances,
    }
    for filename, frame in tables.items():
        missing = sorted(set(REQUIRED[filename]) - set(frame.columns))
        if missing:
            errors.append(_issue("MISSING_COLUMNS", f"Missing required columns: {', '.join(missing)}", filename))
    if dataset.hospitals.empty or dataset.population.empty:
        errors.append(_issue("EMPTY_TABLE", "Hospital and population tables must each contain at least one row", "hospitals.csv / population_points.csv"))

    for filename, frame, id_field in (
        ("hospitals.csv", dataset.hospitals, "facility_id"),
        ("population_points.csv", dataset.population, "grid_id"),
    ):
        if id_field not in frame:
            continue
        ids = frame[id_field].astype(str)
        blank = ids.str.strip().eq("")
        for index in frame.index[blank]:
            errors.append(_issue("EMPTY_ID", f"{id_field} is empty", filename, int(index) + 2))
        duplicates = ids[ids.duplicated(keep=False)]
        for index, value in duplicates.items():
            errors.append(_issue("DUPLICATE_ID", f"Duplicate {id_field}={value}", filename, int(index) + 2, value))

    for filename, frame in (("hospitals.csv", dataset.hospitals), ("population_points.csv", dataset.population)):
        for field in ("lon", "lat"):
            if field not in frame:
                continue
            for index, value in frame[field].items():
                number = _num(value)
                low, high = (-180, 180) if field == "lon" else (-90, 90)
                if number is None or not low <= number <= high:
                    id_field = "facility_id" if filename.startswith("hospitals") else "grid_id"
                    record_id = str(frame.loc[index, id_field]) if id_field in frame else None
                    errors.append(_issue("INVALID_COORDINATE", f"{field}={value!r} must be finite and in [{low}, {high}] (WGS84 degrees)", filename, int(index) + 2, record_id))

    for field in ("out14", "out21", "eligible_extension"):
        if field not in dataset.hospitals:
            if field == "eligible_extension":
                continue
            continue
        for index, raw in dataset.hospitals[field].items():
            value = str(raw).strip()
            record_id = str(dataset.hospitals.loc[index, "facility_id"]) if "facility_id" in dataset.hospitals else None
            if value == "" and field in {"out14", "out21"}:
                warnings.append(_issue("UNKNOWN_OPENING", f"{field} is unknown; it will not be treated as open", "hospitals.csv", int(index) + 2, record_id))
            elif value not in {"", "0", "1"}:
                errors.append(_issue("INVALID_BOOLEAN", f"{field}={value!r}; allowed values are 0, 1, or blank", "hospitals.csv", int(index) + 2, record_id))

    if "pop_0_14" in dataset.population:
        for index, raw in dataset.population["pop_0_14"].items():
            number = _num(raw)
            record_id = str(dataset.population.loc[index, "grid_id"]) if "grid_id" in dataset.population else None
            if number is None or number < 0:
                errors.append(_issue("INVALID_POPULATION", f"pop_0_14={raw!r} must be finite and nonnegative", "population_points.csv", int(index) + 2, record_id))

    distance = dataset.distances
    if "route_status" not in distance:
        warnings.append(_issue("MISSING_ROUTE_STATUS", "route_status column is missing; legacy distance_m interpretation is accepted but the matrix may be incomplete", "distance_matrix.csv"))
        if "distance_m" in distance:
            for index, raw in distance["distance_m"].items():
                if str(raw).strip() == "":
                    continue
                number = _num(raw)
                if number is None or number < 0:
                    errors.append(_issue("INVALID_DISTANCE", f"distance_m={raw!r} must be finite and nonnegative", "distance_matrix.csv", int(index) + 2))
    elif not distance.empty:
        for index, row in distance.iterrows():
            status = str(row.get("route_status", "")).strip().lower()
            raw = str(row.get("distance_m", "")).strip()
            number = _num(raw)
            pair = f"grid_id={row.get('grid_id')}, facility_id={row.get('facility_id')}"
            if status not in ROUTE_STATUS:
                errors.append(_issue("INVALID_ROUTE_STATUS", f"{pair}: route_status={status!r}; expected reachable/unreachable/unknown", "distance_matrix.csv", int(index) + 2))
            if status == "reachable" and (number is None or number < 0):
                errors.append(_issue("INVALID_DISTANCE", f"{pair}: reachable distance_m={raw!r} must be finite and nonnegative", "distance_matrix.csv", int(index) + 2))
            elif status in {"unreachable", "unknown"} and raw != "":
                errors.append(_issue("STATUS_DISTANCE_CONFLICT", f"{pair}: {status} route must not carry a numeric distance_m", "distance_matrix.csv", int(index) + 2))
            if status == "unknown":
                warnings.append(_issue("UNKNOWN_ROUTE", f"{pair}: route status is unknown", "distance_matrix.csv", int(index) + 2))
    elif "distance_m" in distance:
        for index, raw in distance["distance_m"].items():
            if str(raw).strip() == "":
                continue
            number = _num(raw)
            if number is None or number < 0:
                errors.append(_issue("INVALID_DISTANCE", f"distance_m={raw!r} must be finite and nonnegative", "distance_matrix.csv", int(index) + 2))

    if {"grid_id", "facility_id"}.issubset(distance.columns):
        duplicated = distance.duplicated(["grid_id", "facility_id"], keep=False)
        for index in distance.index[duplicated]:
            row = distance.loc[index]
            errors.append(_issue("DUPLICATE_PAIR", f"Duplicate grid_id={row.grid_id}, facility_id={row.facility_id}", "distance_matrix.csv", int(index) + 2))
        if "grid_id" in dataset.population and "facility_id" in dataset.hospitals:
            grid_ids = set(dataset.population.grid_id.astype(str))
            facility_ids = set(dataset.hospitals.facility_id.astype(str))
            for index, row in distance.iterrows():
                if str(row.grid_id) not in grid_ids:
                    errors.append(_issue("UNKNOWN_GRID", f"grid_id={row.grid_id!r} is absent from population_points.csv", "distance_matrix.csv", int(index) + 2, str(row.grid_id)))
                if str(row.facility_id) not in facility_ids:
                    errors.append(_issue("UNKNOWN_FACILITY", f"facility_id={row.facility_id!r} is absent from hospitals.csv", "distance_matrix.csv", int(index) + 2, str(row.facility_id)))
            expected = len(grid_ids) * len(facility_ids)
            actual_pairs = set(zip(distance.grid_id.astype(str), distance.facility_id.astype(str)))
            if len(actual_pairs) < expected:
                warnings.append(_issue("MATRIX_INCOMPLETE", f"Distance matrix has {len(actual_pairs)} pairs; expected {expected} grid/facility pairs. Missing pairs remain unknown, not unreachable.", "distance_matrix.csv"))
            if "route_status" in distance and distance.route_status.astype(str).str.lower().eq("unknown").any():
                pass

    schedule = dataset.schedule
    if not schedule.empty:
        missing = sorted(set(SCHEDULE_REQUIRED) - set(schedule.columns))
        if missing:
            errors.append(_issue("MISSING_COLUMNS", f"Missing required columns: {', '.join(missing)}", "hospital_schedule.csv"))
        else:
            known_facilities = set(dataset.hospitals.get("facility_id", pd.Series(dtype=str)).astype(str))
            for index, row in schedule.iterrows():
                record = f"facility_id={row.facility_id}"
                if str(row.facility_id) not in known_facilities:
                    errors.append(_issue("UNKNOWN_FACILITY", f"{record} is absent from hospitals.csv", "hospital_schedule.csv", int(index) + 2, str(row.facility_id)))
                if str(row.service_type) not in SERVICE_TYPES:
                    errors.append(_issue("INVALID_SERVICE_TYPE", f"service_type={row.service_type!r} is unsupported", "hospital_schedule.csv", int(index) + 2, str(row.facility_id)))
                if str(row.day_type) not in DAY_TYPES:
                    errors.append(_issue("INVALID_DAY_TYPE", f"day_type={row.day_type!r} is unsupported", "hospital_schedule.csv", int(index) + 2, str(row.facility_id)))
                for field in ("start_time", "end_time"):
                    value = str(row[field])
                    try:
                        hour, minute = map(int, value.split(":"))
                        valid = len(value) == 5 and 0 <= hour <= 23 and 0 <= minute <= 59
                    except Exception:
                        valid = False
                    if not valid:
                        errors.append(_issue("INVALID_TIME", f"{field}={value!r} must use HH:MM, 00:00–23:59", "hospital_schedule.csv", int(index) + 2, str(row.facility_id)))
                age_min, age_max = _num(row.age_min), _num(row.age_max)
                if age_min is None or age_max is None or age_min < 0 or age_max < age_min:
                    errors.append(_issue("INVALID_AGE_RANGE", f"{record}: age_min/age_max must be finite, nonnegative and ordered", "hospital_schedule.csv", int(index) + 2, str(row.facility_id)))

    if not dataset.hospitals.empty and "district" in dataset.hospitals and dataset.hospitals.district.astype(str).str.strip().eq("").any():
        warnings.append(_issue("MISSING_DISTRICT", "Some hospital district values are blank; district summaries may be unavailable", "hospitals.csv"))

    incomplete_codes = {"UNKNOWN_OPENING", "UNKNOWN_ROUTE", "MISSING_ROUTE_STATUS", "MATRIX_INCOMPLETE"}
    is_complete = not errors and not any(issue.code in incomplete_codes for issue in warnings)
    counts = {filename: len(frame) for filename, frame in tables.items()}
    if not schedule.empty:
        counts["hospital_schedule.csv"] = len(schedule)
    return ValidationReport(errors, warnings, counts, dataset.data_label, is_complete)
