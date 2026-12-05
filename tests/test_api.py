from fastapi.testclient import TestClient

from backend.wpgis_api.main import Settings, create_app


def make_client(data_dir, tmp_path):
    settings = Settings(
        project_root=tmp_path,
        synthetic_data_dir=data_dir,
        real_data_dir=tmp_path / "real-data-not-present",
        api_port=8001,
    )
    return TestClient(create_app(settings))


def test_health_and_meta(copy_fixture, tmp_path):
    client = make_client(copy_fixture, tmp_path)
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    meta = client.get("/api/meta").json()
    assert meta["default_mode"] == "real_validated"
    assert meta["real_data_state"] == "pending"
    assert meta["synthetic_demo_available"] is True


def test_environment_settings_resolve_paths_from_project_root():
    from pathlib import Path

    settings = Settings.from_environment()
    project_root = Path(__file__).resolve().parents[1]
    assert settings.project_root == project_root
    assert settings.synthetic_data_dir == project_root / "data" / "test"


def test_real_data_starts_pending_without_leaking_synthetic_metrics(copy_fixture, tmp_path):
    client = make_client(copy_fixture, tmp_path)
    status = client.get("/api/data/status").json()
    assert status["mode"] == "real_validated"
    assert status["state"] == "pending"
    assert status["data_label"] != "SYNTHETIC_TEST_ONLY"
    response = client.post("/api/coverage/calculate", json={"time": "21:00", "threshold_m": 3000})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "REAL_DATA_NOT_ACCEPTED"


def test_synthetic_mode_is_explicit_and_labeled(copy_fixture, tmp_path):
    client = make_client(copy_fixture, tmp_path)
    status = client.get("/api/data/status?mode=synthetic_demo").json()
    assert status["state"] == "ready"
    assert status["data_label"] == "SYNTHETIC_TEST_ONLY"
    assert status["is_synthetic"] is True


def test_scenarios_endpoint(copy_fixture, tmp_path):
    result = make_client(copy_fixture, tmp_path).get("/api/scenarios").json()
    assert result["supported_times"] == ["14:00", "21:00"]
    assert "outpatient_pediatrics" in result["service_types"]
    assert result["baseline_time"] == "21:00"


def test_facility_query_filters_by_name_and_time(copy_fixture, tmp_path):
    client = make_client(copy_fixture, tmp_path)
    response = client.get("/api/facilities", params={"mode": "synthetic_demo", "q": "Facility 2", "time": "21:00"})
    assert response.status_code == 200
    result = response.json()
    assert result["count"] == 0
    at14 = client.get("/api/facilities", params={"mode": "synthetic_demo", "q": "Facility 2", "time": "14:00"}).json()
    assert at14["count"] == 1
    assert at14["items"][0]["facility_id"] == "H002"
    assert at14["items"][0]["currently_available"] is True


def test_facility_detail_and_missing_id(copy_fixture, tmp_path):
    client = make_client(copy_fixture, tmp_path)
    result = client.get("/api/facilities/H001?mode=synthetic_demo").json()
    assert result["facility_id"] == "H001"
    assert result["data_label"] == "SYNTHETIC_TEST_ONLY"
    assert isinstance(result["lon"], (int, float)) and isinstance(result["lat"], (int, float))
    missing = client.get("/api/facilities/NOPE?mode=synthetic_demo")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "FACILITY_NOT_FOUND"


def test_facility_and_population_geojson(copy_fixture, tmp_path):
    client = make_client(copy_fixture, tmp_path)
    facilities = client.get("/api/layers/facilities?mode=synthetic_demo").json()
    population = client.get("/api/layers/population?mode=synthetic_demo").json()
    assert facilities["type"] == population["type"] == "FeatureCollection"
    assert len(facilities["features"]) == 3
    assert len(population["features"]) == 5
    assert facilities["data_label"] == population["data_label"] == "SYNTHETIC_TEST_ONLY"
    assert facilities["features"][0]["geometry"]["type"] == "Point"
    first = facilities["features"][0]
    assert [first["properties"]["lon"], first["properties"]["lat"]] == first["geometry"]["coordinates"]


def test_synthetic_line_and_polygon_geojson_layers(copy_fixture, tmp_path):
    client = make_client(copy_fixture, tmp_path)
    roads = client.get("/api/layers/roads?mode=synthetic_demo").json()
    study_area = client.get("/api/layers/study_area?mode=synthetic_demo").json()
    assert roads["features"][0]["geometry"]["type"] == "LineString"
    assert study_area["features"][0]["geometry"]["type"] == "Polygon"
    assert "synthetic" in roads["features"][0]["properties"]["note"].lower()


def test_coverage_api_calls_core_for_t04_scenarios(copy_fixture, tmp_path):
    client = make_client(copy_fixture, tmp_path)
    at14 = client.post("/api/coverage/calculate", json={"mode": "synthetic_demo", "time": "14:00", "threshold_m": 3000}).json()
    at21 = client.post("/api/coverage/calculate", json={"mode": "synthetic_demo", "time": "21:00", "threshold_m": 3000}).json()
    assert at14["summary"]["covered_population"] == 300
    assert at14["summary"]["coverage_rate"] == 100
    assert at21["summary"]["covered_population"] == 180
    assert at21["summary"]["uncovered_population"] == 120
    assert at21["summary"]["coverage_rate"] == 60
    assert at21["data_label"] == "SYNTHETIC_TEST_ONLY"
    assert at21["by_grid"][-1]["grid_id"] == "G005"


def test_coverage_layer_reflects_status(copy_fixture, tmp_path):
    layer = make_client(copy_fixture, tmp_path).get("/api/layers/coverage", params={"mode": "synthetic_demo", "time": "21:00", "threshold_m": 3000}).json()
    assert len(layer["features"]) == 5
    assert layer["features"][0]["properties"]["coverage_status"] in {"covered", "uncovered", "unknown"}
    assert layer["data_label"] == "SYNTHETIC_TEST_ONLY"


def test_optimization_api_calls_core_for_k1_and_k2(copy_fixture, tmp_path):
    client = make_client(copy_fixture, tmp_path)
    k1 = client.post("/api/optimization/solve", json={"mode": "synthetic_demo", "k": 1, "threshold_m": 3000}).json()
    k2 = client.post("/api/optimization/solve", json={"mode": "synthetic_demo", "k": 2, "threshold_m": 3000}).json()
    assert k1["summary"]["selected_facility_ids"] == ["H002"]
    assert k1["summary"]["optimized_population"] == 280
    assert k2["summary"]["selected_facility_ids"] == ["H002", "H003"]
    assert k2["summary"]["optimized_population"] == 300
    assert k2["data_label"] == "SYNTHETIC_TEST_ONLY"
    assert k2["by_grid"][3]["gained_coverage"] is True


def test_k_zero_and_candidate_boundary(copy_fixture, tmp_path):
    client = make_client(copy_fixture, tmp_path)
    k0 = client.post("/api/optimization/solve", json={"mode": "synthetic_demo", "k": 0, "threshold_m": 3000}).json()
    assert k0["summary"]["optimized_population"] == 180
    too_many = client.post("/api/optimization/solve", json={"mode": "synthetic_demo", "k": 3, "threshold_m": 3000})
    assert too_many.status_code == 422
    assert "candidate" in too_many.json()["error"]["message"].lower()


def test_request_validation_errors_are_chinese_and_structured(copy_fixture, tmp_path):
    client = make_client(copy_fixture, tmp_path)
    negative = client.post("/api/coverage/calculate", json={"mode": "synthetic_demo", "time": "21:00", "threshold_m": -1})
    assert negative.status_code == 422
    assert negative.json()["error"]["code"] == "INVALID_REQUEST"
    assert negative.json()["error"]["message_zh"]
    unsupported = client.post("/api/coverage/calculate", json={"mode": "synthetic_demo", "time": "23:00", "threshold_m": 3000})
    assert unsupported.status_code == 422
    negative_k = client.post("/api/optimization/solve", json={"mode": "synthetic_demo", "k": -1, "threshold_m": 3000})
    assert negative_k.status_code == 422
    fractional_k = client.post("/api/optimization/solve", json={"mode": "synthetic_demo", "k": 1.5, "threshold_m": 3000})
    assert fractional_k.status_code == 422


def test_wrong_service_and_wrong_optimization_time_rejected(copy_fixture, tmp_path):
    client = make_client(copy_fixture, tmp_path)
    service = client.post("/api/coverage/calculate", json={"mode": "synthetic_demo", "time": "21:00", "service": "emergency", "threshold_m": 3000})
    assert service.status_code == 422
    time = client.post("/api/optimization/solve", json={"mode": "synthetic_demo", "time": "14:00", "k": 1, "threshold_m": 3000})
    assert time.status_code == 422


def test_invalid_mode_and_unknown_route_are_handled(copy_fixture, tmp_path):
    client = make_client(copy_fixture, tmp_path)
    invalid = client.get("/api/facilities?mode=demo")
    assert invalid.status_code == 422
    missing = client.get("/api/not-an-endpoint")
    assert missing.status_code == 404


def test_real_mode_requires_accepted_complete_provenance(copy_fixture, tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    for path in copy_fixture.iterdir():
        if path.is_file():
            (real / path.name).write_bytes(path.read_bytes())
    client = TestClient(create_app(Settings(tmp_path, copy_fixture, real, 8001)))
    status = client.get("/api/data/status").json()
    assert status["state"] == "pending"
    response = client.get("/api/facilities")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "REAL_DATA_NOT_ACCEPTED"


def test_incomplete_network_fixture_is_not_ready_for_analysis(copy_fixture, tmp_path):
    import pandas as pd

    matrix_path = copy_fixture / "distance_matrix.csv"
    matrix = pd.read_csv(matrix_path, dtype=str).iloc[1:]
    matrix.to_csv(matrix_path, index=False)
    client = make_client(copy_fixture, tmp_path)
    status = client.get("/api/data/status?mode=synthetic_demo").json()
    assert status["state"] == "invalid"
    result = client.post("/api/coverage/calculate", json={"mode": "synthetic_demo", "time": "21:00", "threshold_m": 3000})
    assert result.status_code == 503
    assert result.json()["error"]["code"] == "SYNTHETIC_DATA_UNAVAILABLE"


def test_validation_snapshot_is_invalidated_when_matrix_changes(copy_fixture, tmp_path):
    client = make_client(copy_fixture, tmp_path)
    url = "/api/data/status?mode=synthetic_demo"
    assert client.get(url).json()["state"] == "ready"

    path = copy_fixture / "distance_matrix.csv"
    original = path.read_bytes()
    path.write_bytes(b"\n".join(original.splitlines()[:-1]) + b"\n")
    assert client.get(url).json()["state"] == "invalid"
    response = client.post("/api/coverage/calculate", json={
        "mode": "synthetic_demo", "time": "14:00", "threshold_m": 3000,
    })
    assert response.status_code == 503

    path.write_bytes(original)
    assert client.get(url).json()["state"] == "ready"


def test_geojson_layer_path_cannot_escape_real_dataset(copy_fixture, tmp_path):
    import json

    real = tmp_path / "real"
    real.mkdir()
    for path in copy_fixture.iterdir():
        if path.is_file():
            (real / path.name).write_bytes(path.read_bytes())
    metadata_path = real / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata.update(data_label="REAL_VALIDATED", acceptance_status="accepted", geojson_layers={"roads": "../../outside.geojson"})
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    client = TestClient(create_app(Settings(tmp_path, copy_fixture, real, 8001)))
    from backend.wpgis_api.services.datasets import DatasetService, DatasetUnavailable
    import pytest

    with pytest.raises(DatasetUnavailable) as error:
        DatasetService._safe_path(real, "../../outside.geojson")
    assert error.value.code == "INVALID_LAYER_PATH"
    response = client.get("/api/layers/roads")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "REAL_DATA_NOT_ACCEPTED"


def test_malformed_geojson_is_reported_without_server_trace(copy_fixture, tmp_path):
    (copy_fixture / "layers" / "roads.geojson").write_text("{bad json", encoding="utf-8")
    response = make_client(copy_fixture, tmp_path).get("/api/layers/roads?mode=synthetic_demo")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_GEOJSON"

def test_comparison_download_and_optimized_layer_agree(copy_fixture, tmp_path):
    import csv
    import io

    client = make_client(copy_fixture, tmp_path)
    query = {"mode": "synthetic_demo", "thresholds_m": [3000, 3000, 5000], "k_values": [1, 2, 3, 5]}
    comparison = client.post("/api/analysis/compare", json=query).json()
    assert len(comparison["scenarios"]) == 14
    for scenario in comparison["scenarios"]:
        if scenario["analysis"] == "coverage":
            summary = scenario["summary"]
            assert summary["total_population"] == sum(summary[key] for key in
                ("covered_population", "uncovered_population", "unknown_population"))
        elif scenario["status"] == "infeasible":
            assert scenario["k"] > scenario["candidate_count"]
        else:
            layer = client.post("/api/layers/optimization", json={
                "mode": "synthetic_demo", "threshold_m": scenario["threshold_m"], "k": scenario["k"]}).json()
            assert layer["selected_facility_ids"] == scenario["summary"]["selected_facility_ids"]
            assert sum(f["properties"]["pop_0_14"] for f in layer["features"]
                       if f["properties"]["gained_coverage"]) == scenario["summary"]["newly_covered_population"]
    response = client.post("/api/analysis/download", json=query)
    rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert len(rows) == 14
    assert all(row["dataset_version"] and row["data_label"] == "SYNTHETIC_TEST_ONLY" for row in rows)
    assert client.post("/api/analysis/download?format=json", json=query).json() == comparison


def test_formal_matrix_limit_and_candidate_gate(copy_fixture, tmp_path):
    import json
    import pandas as pd

    settings = Settings(tmp_path, copy_fixture, copy_fixture, 8001)
    client = TestClient(create_app(settings))
    metadata = {"data_label": "REAL_VALIDATED", "source_version": "unit-test", "acceptance_status": "accepted"}
    (copy_fixture / "metadata.json").write_text(json.dumps(metadata))
    assert client.get("/api/data/status").json()["state"] == "pending"
    network = dict(distance_unit="m", analysis_crs="EPSG:4547", network_method="test", network_version="test",
                   network_source="test", sample_routes_reference="test", max_supported_distance_m=9500,
                   study_area_confirmed=True, facility_set_confirmed=True, network_direction_confirmed=True,
                   network_access_confirmed=True, group_approved=True, approval_reference="test")
    (copy_fixture / "network_metadata.json").write_text(json.dumps(network))
    assert client.get("/api/data/status").json()["state"] == "ready"
    assert client.post("/api/coverage/calculate", json={"threshold_m": 9500}).status_code == 200
    assert client.post("/api/coverage/calculate", json={"threshold_m": 9501}).status_code == 422
    facilities = copy_fixture / "hospitals.csv"
    pd.read_csv(facilities).drop(columns="eligible_extension").to_csv(facilities, index=False)
    assert client.post("/api/optimization/solve", json={"k": 1}).status_code == 422

def test_grid_polygons_join_by_id_and_reject_duplicates(copy_fixture, tmp_path):
    import json

    path = copy_fixture / "metadata.json"
    metadata = json.loads(path.read_text())
    metadata["geojson_layers"] = {"population_grid": "grid.geojson"}
    path.write_text(json.dumps(metadata))
    ring = [[0, 0], [1, 0], [0, 1], [0, 0]]
    features = [{"type": "Feature", "properties": {"grid_id": f"G00{i}"},
                 "geometry": {"type": "Polygon", "coordinates": [ring]}} for i in range(5, 0, -1)]
    layer = {"type": "FeatureCollection", "features": features}
    file = copy_fixture / "grid.geojson"
    file.write_text(json.dumps(layer))
    client = make_client(copy_fixture, tmp_path)
    query = {"mode": "synthetic_demo", "k": 1}
    result = client.post("/api/layers/optimization", json=query).json()
    assert result["geometry_source"] == "population_grid"
    assert len(result["features"]) == 5
    features[-1] = features[0]
    file.write_text(json.dumps(layer))
    assert client.post("/api/layers/optimization", json=query).status_code == 422
