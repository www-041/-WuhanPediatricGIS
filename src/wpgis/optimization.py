from dataclasses import dataclass

import pandas as pd
import pulp

from .coverage import calculate_coverage
from .domain import Dataset
from .validation import validate_dataset


@dataclass
class OptimizationResult:
    selected_facility_ids: list[str]
    by_grid: pd.DataFrame
    scenario_k: int
    candidate_count: int
    baseline_population: float
    optimized_population: float
    newly_covered_population: float
    baseline_rate: float | None
    optimized_rate: float | None
    solver_status: str
    solver_message: str
    scenario_time: str
    day_type: str
    service_type: str
    threshold_m: float
    is_synthetic: bool
    data_label: str
    notes: list[str]

    def summary(self) -> dict:
        return {
            "k": self.scenario_k,
            "candidate_count": self.candidate_count,
            "selected_facility_ids": self.selected_facility_ids,
            "baseline_time": self.scenario_time,
            "day_type": self.day_type,
            "service_type": self.service_type,
            "threshold_m": self.threshold_m,
            "baseline_population": self.baseline_population,
            "optimized_population": self.optimized_population,
            "newly_covered_population": self.newly_covered_population,
            "baseline_rate": self.baseline_rate,
            "optimized_rate": self.optimized_rate,
            "solver_status": self.solver_status,
            "solver_message": self.solver_message,
            "is_synthetic": self.is_synthetic,
            "data_label": self.data_label,
            "notes": self.notes,
        }


def solve_mclp(dataset: Dataset, threshold_m: float, k: int, day_type: str = "weekday", service_type: str = "outpatient_pediatrics", baseline_time: str = "21:00") -> OptimizationResult:
    if k < 0:
        raise ValueError("K must be nonnegative")
    if baseline_time != "21:00":
        raise ValueError("The current planning model uses the documented 21:00 baseline")
    validation = validate_dataset(dataset)
    if validation.errors:
        raise ValueError(f"Dataset has {validation.error_count} validation error(s); run validate for details")
    if not validation.is_complete:
        raise ValueError("MCLP requires complete route and opening-state inputs; validation found incomplete or unknown relations")
    baseline = calculate_coverage(dataset, baseline_time, day_type, service_type, threshold_m)
    if not baseline.is_complete:
        raise ValueError("MCLP requires a complete baseline coverage matrix")

    hospitals = dataset.hospitals.copy()
    if not dataset.is_synthetic and ("eligible_extension" not in hospitals or not hospitals.eligible_extension.isin(["0", "1"]).all()):
        raise ValueError("Formal optimization requires reviewed eligible_extension values (0 or 1)")
    if "eligible_extension" in hospitals and hospitals.eligible_extension.astype(str).str.strip().ne("").any():
        candidates = hospitals[hospitals.eligible_extension.astype(str).str.strip() == "1"].copy()
    else:
        candidates = hospitals[(hospitals.out14.astype(str).str.strip() == "1") & (hospitals.out21.astype(str).str.strip() == "0")].copy()
    candidates = candidates[candidates.out21.astype(str).str.strip() != "1"]
    candidates = candidates.sort_values("facility_id", kind="stable")
    ids = candidates.facility_id.astype(str).tolist()
    if k > len(ids):
        raise ValueError(f"K={k} exceeds candidate count={len(ids)}")

    population = dataset.population.copy().sort_values("grid_id", kind="stable")
    grids = population.grid_id.astype(str).tolist()
    pop = {str(row.grid_id): float(row.pop_0_14) for row in population.itertuples(index=False)}
    baseline_flags = baseline.by_grid.set_index("grid_id").covered.to_dict()
    baseline_flags = {grid: bool(baseline_flags[grid]) for grid in grids}
    matrix = dataset.distances.copy()
    if "route_status" not in matrix:
        matrix["route_status"] = "reachable"
    matrix["distance_value"] = pd.to_numeric(matrix.distance_m, errors="coerce")
    route = {(str(row.grid_id), str(row.facility_id)): (str(row.route_status).lower(), row.distance_value) for row in matrix.itertuples(index=False)}
    accessible = {(grid, facility): route[(grid, facility)][0] == "reachable" and float(route[(grid, facility)][1]) <= threshold_m for grid in grids for facility in ids}

    model = pulp.LpProblem("pediatric_mclp", pulp.LpMaximize)
    x = {facility: pulp.LpVariable(f"x_{index}", cat="Binary") for index, facility in enumerate(ids)}
    y = {grid: pulp.LpVariable(f"y_{index}", cat="Binary") for index, grid in enumerate(grids)}
    model += pulp.lpSum(pop[grid] * y[grid] for grid in grids)
    model += pulp.lpSum(x.values()) <= k
    for grid in grids:
        model += y[grid] <= int(baseline_flags[grid]) + pulp.lpSum(int(accessible[(grid, facility)]) * x[facility] for facility in ids)
        model += y[grid] >= int(baseline_flags[grid])
    status_code = model.solve(pulp.PULP_CBC_CMD(msg=False))
    status = pulp.LpStatus.get(status_code, "Unknown")
    if status != "Optimal":
        raise RuntimeError(f"MCLP solver did not find an optimal solution: {status}")
    selected = [facility for facility in ids if pulp.value(x[facility]) and pulp.value(x[facility]) > 0.5]
    selected.sort()
    grid_rows = []
    for grid in grids:
        optimized = bool(baseline_flags[grid] or any(accessible[(grid, facility)] for facility in selected))
        grid_rows.append({"grid_id": grid, "pop_0_14": pop[grid], "baseline_covered": baseline_flags[grid], "optimized_covered": optimized, "gained_coverage": optimized and not baseline_flags[grid]})
    by_grid = pd.DataFrame(grid_rows)
    base_pop = float(by_grid.loc[by_grid.baseline_covered, "pop_0_14"].sum())
    optimized_pop = float(by_grid.loc[by_grid.optimized_covered, "pop_0_14"].sum())
    gain = float(by_grid.loc[by_grid.gained_coverage, "pop_0_14"].sum())
    total = float(by_grid.pop_0_14.sum())
    notes = ["Selected sites are scenario-based potential extension candidates; selection is not evidence of consent or operational capacity."]
    notes.append("The solver returns one optimal solution; equivalent facility sets may exist unless separately tested.")
    if "eligible_extension" not in hospitals or not hospitals.eligible_extension.astype(str).str.strip().ne("").any():
        notes.append("Candidate pool uses the provisional rule: weekday 14:00 open and 21:00 closed.")
    if not ids:
        notes.append("Candidate pool is empty; baseline coverage is returned.")
    if k == 0:
        notes.append("K=0; no candidate facilities are selected.")
    return OptimizationResult(selected, by_grid, k, len(ids), base_pop, optimized_pop, gain, base_pop / total * 100 if total else None, optimized_pop / total * 100 if total else None, status, "PuLP CBC optimal solution", baseline_time, day_type, service_type, threshold_m, dataset.is_synthetic, dataset.data_label, notes)
