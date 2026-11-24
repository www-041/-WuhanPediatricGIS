import json

import pandas as pd
import pytest

from wpgis.io import load_dataset, read_csv
from wpgis.validation import validate_dataset


def test_utf8_bom_keeps_leading_zero_ids(tmp_path):
    path = tmp_path / "sample.csv"
    path.write_text("grid_id,pop_0_14\n0007,2\n", encoding="utf-8-sig")
    assert read_csv(path).iloc[0]["grid_id"] == "0007"


def test_valid_fixture_has_no_errors(dataset):
    report = validate_dataset(dataset)
    assert report.error_count == 0
    assert report.row_counts["population_points.csv"] == 5


@pytest.mark.parametrize(
    "filename,frame,fragment",
    [
        ("hospitals.csv", pd.DataFrame({"facility_id": ["H1"]}), "missing required columns"),
        (
            "hospitals.csv",
            pd.DataFrame({"facility_id": ["H1", "H1"], "name": ["a", "b"], "district": ["d", "d"], "lon": [0, 0], "lat": [0, 0], "out14": [1, 1], "out21": [0, 0], "eligible_extension": [1, 1]}),
            "duplicate",
        ),
        (
            "population_points.csv",
            pd.DataFrame({"grid_id": ["G1", "G1"], "lon": [0, 0], "lat": [0, 0], "pop_0_14": [1, 1], "district": ["d", "d"]}),
            "duplicate",
        ),
    ],
)
def test_schema_and_duplicate_ids_are_reported(copy_fixture, filename, frame, fragment):
    frame.to_csv(copy_fixture / filename, index=False)
    report = validate_dataset(load_dataset(copy_fixture))
    assert any(fragment in issue.message.lower() for issue in report.errors)
    assert filename in " ".join(issue.file for issue in report.errors)


def test_invalid_coordinates_and_opening_state_are_reported(copy_fixture):
    hospitals = pd.read_csv(copy_fixture / "hospitals.csv", dtype=str)
    hospitals.loc[0, "lon"] = "181"
    hospitals.loc[1, "out14"] = "maybe"
    hospitals.to_csv(copy_fixture / "hospitals.csv", index=False)
    report = validate_dataset(load_dataset(copy_fixture))
    text = " ".join(issue.message for issue in report.errors)
    assert "lon" in text and "out14" in text


@pytest.mark.parametrize("bad", ["-1", "NaN", "inf"])
def test_population_must_be_finite_and_nonnegative(copy_fixture, bad):
    population = pd.read_csv(copy_fixture / "population_points.csv", dtype=str)
    population.loc[0, "pop_0_14"] = bad
    population.to_csv(copy_fixture / "population_points.csv", index=False)
    report = validate_dataset(load_dataset(copy_fixture))
    assert any("pop_0_14" in issue.message for issue in report.errors)


@pytest.mark.parametrize("bad", ["-1", "inf"])
def test_distance_must_be_finite_and_nonnegative(copy_fixture, bad):
    matrix = pd.read_csv(copy_fixture / "distance_matrix.csv", dtype=str)
    matrix.loc[0, "distance_m"] = bad
    matrix.to_csv(copy_fixture / "distance_matrix.csv", index=False)
    report = validate_dataset(load_dataset(copy_fixture))
    assert any("distance_m" in issue.message for issue in report.errors)


def test_foreign_keys_and_duplicate_pairs_are_reported(copy_fixture):
    matrix = pd.read_csv(copy_fixture / "distance_matrix.csv", dtype=str)
    matrix.loc[0, "grid_id"] = "NO_GRID"
    matrix = pd.concat([matrix, matrix.iloc[[1]]], ignore_index=True)
    matrix.to_csv(copy_fixture / "distance_matrix.csv", index=False)
    report = validate_dataset(load_dataset(copy_fixture))
    text = " ".join(issue.message for issue in report.errors)
    assert "grid_id" in text and "duplicate" in text.lower()


def test_route_completeness_and_unknown_opening_are_warnings(copy_fixture):
    matrix = pd.read_csv(copy_fixture / "distance_matrix.csv", dtype=str).iloc[:-1]
    matrix.to_csv(copy_fixture / "distance_matrix.csv", index=False)
    hospitals = pd.read_csv(copy_fixture / "hospitals.csv", dtype=str)
    hospitals.loc[0, "out21"] = ""
    hospitals.to_csv(copy_fixture / "hospitals.csv", index=False)
    report = validate_dataset(load_dataset(copy_fixture))
    assert report.warning_count >= 2
    assert not report.is_complete


def test_missing_route_status_is_accepted_with_warning(copy_fixture):
    matrix = pd.read_csv(copy_fixture / "distance_matrix.csv", dtype=str).drop(columns="route_status")
    matrix.to_csv(copy_fixture / "distance_matrix.csv", index=False)
    report = validate_dataset(load_dataset(copy_fixture))
    assert any("route_status" in issue.message for issue in report.warnings)


def test_legacy_distance_values_are_still_checked(copy_fixture):
    matrix = pd.read_csv(copy_fixture / "distance_matrix.csv", dtype=str).drop(columns="route_status")
    matrix.loc[0, "distance_m"] = "inf"
    matrix.to_csv(copy_fixture / "distance_matrix.csv", index=False)
    report = validate_dataset(load_dataset(copy_fixture))
    assert any("distance_m" in issue.message for issue in report.errors)


def test_schedule_values_and_unknown_facility_are_checked(copy_fixture):
    schedule = pd.DataFrame({"facility_id": ["MISSING"], "service_type": ["bad"], "day_type": ["holiday"], "start_time": ["99:00"], "end_time": ["25:61"], "age_min": ["-1"], "age_max": ["200"], "remark": ["x"], "source": ["x"]})
    schedule.to_csv(copy_fixture / "hospital_schedule.csv", index=False)
    report = validate_dataset(load_dataset(copy_fixture))
    text = " ".join(issue.message for issue in report.errors)
    assert "facility_id" in text and "start_time" in text


def test_validation_report_is_structured(dataset):
    payload = validate_dataset(dataset).to_dict()
    assert payload["error_count"] == 0
    assert payload["data_label"] == "SYNTHETIC_TEST_ONLY"
    json.dumps(payload)
