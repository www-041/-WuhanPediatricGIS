from dataclasses import dataclass

import pandas as pd

from .domain import Dataset
from .validation import validate_dataset


@dataclass
class CoverageResult:
    by_grid: pd.DataFrame
    by_district: list[dict]
    scenario_time: str
    day_type: str
    service_type: str
    threshold_m: float
    total_population: float
    covered_population: float
    uncovered_population: float
    unknown_population: float
    coverage_rate: float | None
    is_complete: bool
    data_label: str
    warnings: list[str]
    research_area: str = "pending_confirmation"
    distance_method: str = "MapGIS/verified road-network distance input; never straight-line distance"

    def summary(self) -> dict:
        return {
            "research_area": self.research_area,
            "scenario_time": self.scenario_time,
            "day_type": self.day_type,
            "service_type": self.service_type,
            "threshold_m": self.threshold_m,
            "distance_method": self.distance_method,
            "total_population": self.total_population,
            "covered_population": self.covered_population,
            "uncovered_population": self.uncovered_population,
            "unknown_population": self.unknown_population,
            "coverage_rate": self.coverage_rate,
            "is_complete": self.is_complete,
            "data_label": self.data_label,
            "is_synthetic": self.data_label == "SYNTHETIC_TEST_ONLY",
            "warnings": self.warnings,
        }


def calculate_coverage(dataset: Dataset, scenario_time: str, day_type: str, service_type: str, threshold_m: float) -> CoverageResult:
    if scenario_time not in {"14:00", "21:00"}:
        raise ValueError("First-stage coverage supports only verified out14/out21 snapshots (14:00 or 21:00)")
    if service_type != "outpatient_pediatrics":
        raise ValueError("First-stage hospital fields describe outpatient_pediatrics only")
    if day_type != "weekday":
        raise ValueError("First-stage out14/out21 fields describe weekday service only")
    if threshold_m < 0:
        raise ValueError("threshold_m must be nonnegative")
    if dataset.data_label == "REAL_VALIDATED":
        maximum = dataset.metadata.get("network_metadata", {}).get("max_supported_distance_m")
        if maximum is None or threshold_m > float(maximum):
            raise ValueError(f"Requested distance exceeds verified network range ({maximum} m)")
    report = validate_dataset(dataset)
    if report.errors:
        raise ValueError(f"Dataset has {report.error_count} validation error(s); run validate for details")

    open_field = "out14" if scenario_time == "14:00" else "out21"
    hospitals = dataset.hospitals.copy()
    hospitals["_opening"] = hospitals.get(open_field, "").astype(str).str.strip()
    open_rows = hospitals[hospitals._opening == "1"]
    unknown_open = set(hospitals.loc[hospitals._opening == "", "facility_id"].astype(str))
    matrix = dataset.distances.copy()
    if "route_status" not in matrix:
        matrix["route_status"] = matrix.distance_m.map(lambda x: "reachable" if str(x).strip() else "unknown")
    matrix["route_status"] = matrix.route_status.astype(str).str.lower()
    matrix["distance_value"] = pd.to_numeric(matrix.distance_m, errors="coerce")
    route_lookup = {(str(row.grid_id), str(row.facility_id)): (row.route_status, row.distance_value) for row in matrix.itertuples(index=False)}
    rows = []
    for grid in dataset.population.itertuples(index=False):
        gid, population = str(grid.grid_id), float(grid.pop_0_14)
        known_routes, unknown_route = [], False
        for facility_id in open_rows.facility_id.astype(str):
            status, distance = route_lookup.get((gid, facility_id), ("unknown", None))
            if status == "reachable" and pd.notna(distance):
                known_routes.append((facility_id, float(distance)))
            elif status == "unknown":
                unknown_route = True
        covered_routes = [(fid, distance) for fid, distance in known_routes if distance <= threshold_m]
        nearest = min(known_routes, key=lambda item: (item[1], item[0])) if known_routes else (None, None)
        if covered_routes:
            status, covered = "covered", True
            nearest_cover = min(covered_routes, key=lambda item: (item[1], item[0]))
        elif unknown_route or unknown_open:
            status, covered, nearest_cover = "unknown", None, (None, None)
        else:
            status, covered, nearest_cover = "uncovered", False, (None, None)
        rows.append({
            "grid_id": gid,
            "pop_0_14": population,
            "coverage_status": status,
            "covered": covered,
            "covered_population": population if covered is True else 0.0,
            "nearest_open_facility_id": nearest[0],
            "nearest_network_distance_m": nearest[1],
            "nearest_known_facility_id": nearest[0],
            "nearest_known_network_distance_m": nearest[1],
            "covering_facility_count": len(covered_routes),
            "scenario_time": scenario_time,
            "threshold_m": float(threshold_m),
            "district": str(getattr(grid, "district", "")),
        })
    by_grid = pd.DataFrame(rows)
    total = float(by_grid.pop_0_14.sum())
    covered_population = float(by_grid.loc[by_grid.coverage_status == "covered", "pop_0_14"].sum())
    uncovered_population = float(by_grid.loc[by_grid.coverage_status == "uncovered", "pop_0_14"].sum())
    unknown_population = float(by_grid.loc[by_grid.coverage_status == "unknown", "pop_0_14"].sum())
    rate = covered_population / total * 100 if total else None
    complete = report.is_complete and unknown_population == 0
    warnings = [issue.message for issue in report.warnings]
    if unknown_population:
        warnings.append(f"Coverage status is unknown for {unknown_population:g} population because of unknown service or route relations")
    districts = []
    district_trusted = dataset.metadata.get("district_verified") is True
    if district_trusted and by_grid.district.astype(str).str.strip().ne("").all():
        districts = [
            {"district": str(name), "total_population": float(group.pop_0_14.sum()), "covered_population": float(group.loc[group.coverage_status == "covered", "pop_0_14"].sum())}
            for name, group in by_grid.groupby("district", sort=True)
        ]
    return CoverageResult(by_grid, districts, scenario_time, day_type, service_type, float(threshold_m), total, covered_population, uncovered_population, unknown_population, rate, complete, dataset.data_label, warnings, dataset.metadata.get('research_area', 'pending_confirmation'), dataset.metadata.get('distance_method', 'Unspecified input distance method'))
