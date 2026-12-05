"""Run accepted coverage and MCLP scenarios and export independently checked results."""
import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient
from backend.wpgis_api.main import create_app, Settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New output directory")
    output = parser.parse_args().out.resolve()
    output.mkdir(parents=True, exist_ok=False)
    settings = Settings.from_environment()
    with TestClient(create_app(settings)) as client:
        status = client.get("/api/data/status").json()
        (output / "data_status.json").write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        if status["state"] != "ready":
            raise RuntimeError("Formal dataset is not ready; inspect data_status.json")
        parameters = {"mode": "real_validated", "thresholds_m": [3000, 5000], "k_values": [0, 1, 3, 5]}
        response = client.post("/api/analysis/compare", json=parameters)
        response.raise_for_status()
        comparison = response.json()
        (output / "comparison.json").write_text(json.dumps(comparison, ensure_ascii=False, indent=2), encoding="utf-8")
        for detail in ("summary", "by_grid"):
            response = client.post("/api/analysis/download", params={"format": "csv", "detail": detail}, json=parameters)
            response.raise_for_status()
            (output / f"{detail}.csv").write_bytes(response.content)
        hospitals = pd.read_csv(settings.real_data_dir / "hospitals.csv", dtype=str)
        population = pd.read_csv(settings.real_data_dir / "population_points.csv", dtype={"grid_id": str})
        matrix = pd.read_csv(settings.real_data_dir / "distance_matrix.csv", dtype={"grid_id": str, "facility_id": str})
        weights = population.set_index("grid_id").pop_0_14
        verified = []
        for scenario in comparison["scenarios"]:
            assert scenario["status"] == "complete", scenario
            threshold = scenario["threshold_m"]
            open_ids = set(hospitals.loc[hospitals["out14" if scenario["time"] == "14:00" else "out21"] == "1", "facility_id"])
            selected = scenario["summary"].get("selected_facility_ids", [])
            assert set(selected) <= set(hospitals.loc[hospitals.eligible_extension == "1", "facility_id"])
            routes = matrix.loc[(matrix.route_status == "reachable") & (matrix.distance_m <= threshold)]
            baseline = set(routes.loc[routes.facility_id.isin(open_ids), "grid_id"])
            covered = set(routes.loc[routes.facility_id.isin(open_ids | set(selected)), "grid_id"])
            rows = scenario["by_grid"]
            assert len(rows) == len(weights) and len({r["grid_id"] for r in rows}) == len(weights)
            for row in rows:
                assert row.get("optimized_covered", row.get("covered")) == (row["grid_id"] in covered)
            expected = float(weights.loc[list(covered)].sum())
            summary = scenario["summary"]
            assert abs(expected - summary.get("optimized_population", summary.get("covered_population"))) < 1e-6
            if scenario["analysis"] == "optimization":
                assert len(selected) <= scenario["k"]
                assert abs(float(weights.loc[list(covered - baseline)].sum()) - summary["newly_covered_population"]) < 1e-6
                response = client.post("/api/layers/optimization", json={"mode": "real_validated", "threshold_m": threshold, "k": scenario["k"]})
                response.raise_for_status()
                layer = response.json()
                assert {f["properties"]["grid_id"] for f in layer["features"]} == set(weights.index)
                (output / f"optimization_{int(threshold)}_k{scenario['k']}.geojson").write_text(json.dumps(layer, ensure_ascii=False), encoding="utf-8")
            verified.append({"analysis": scenario["analysis"], "time": scenario["time"], "threshold_m": threshold, "k": scenario.get("k"), "covered_population": expected, "selected_facilities": hospitals.loc[hospitals.facility_id.isin(selected), ["facility_id", "name"]].to_dict("records")})
        hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in settings.real_data_dir.glob("*.csv")}
        report = {"dataset_version": comparison["dataset_version"], "population": float(weights.sum()), "grids": len(weights), "hospitals": len(hospitals), "matrix_rows": len(matrix), "input_sha256": hashes, "verified_scenarios": verified}
        (output / "verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
