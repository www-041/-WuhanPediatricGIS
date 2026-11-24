from wpgis.coverage import calculate_coverage
from wpgis.io import load_dataset


def test_t04_coverage_at_1400_and_2100(dataset):
    at14 = calculate_coverage(dataset, "14:00", "weekday", "outpatient_pediatrics", 3000)
    at21 = calculate_coverage(dataset, "21:00", "weekday", "outpatient_pediatrics", 3000)
    assert (at14.covered_population, at14.coverage_rate) == (300, 100.0)
    assert (at21.covered_population, at21.coverage_rate) == (180, 60.0)
    assert at21.uncovered_population == 120
    assert at21.data_label == "SYNTHETIC_TEST_ONLY"


def test_threshold_is_inclusive_and_opening_time_filters(dataset):
    result = calculate_coverage(dataset, "21:00", "weekday", "outpatient_pediatrics", 2000)
    assert bool(result.by_grid.set_index("grid_id").loc["G002", "covered"]) is True
    assert bool(result.by_grid.set_index("grid_id").loc["G003", "covered"]) is False


def test_nearest_open_facility_is_reported_even_beyond_threshold(dataset):
    result = calculate_coverage(dataset, "21:00", "weekday", "outpatient_pediatrics", 3000)
    grid = result.by_grid.set_index("grid_id").loc["G005"]
    assert grid["nearest_open_facility_id"] == "H001"
    assert grid["nearest_network_distance_m"] == 9000


def test_multiple_facilities_do_not_double_count_population(dataset):
    result = calculate_coverage(dataset, "14:00", "weekday", "outpatient_pediatrics", 3000)
    assert result.covered_population == 300
    row = result.by_grid.set_index("grid_id").loc["G004"]
    assert row["covering_facility_count"] == 2
    assert row["covered_population"] == 40


def test_unknown_route_keeps_coverage_unknown(copy_fixture):
    import pandas as pd

    from wpgis.io import load_dataset

    matrix = pd.read_csv(copy_fixture / "distance_matrix.csv", dtype=str)
    matrix = matrix[~((matrix.grid_id == "G003") & (matrix.facility_id == "H001"))]
    matrix.to_csv(copy_fixture / "distance_matrix.csv", index=False)
    result = calculate_coverage(load_dataset(copy_fixture), "21:00", "weekday", "outpatient_pediatrics", 3000)
    assert result.by_grid.set_index("grid_id").loc["G003", "coverage_status"] == "unknown"
    assert not result.is_complete


def test_zero_total_population_returns_na(copy_fixture):
    import pandas as pd

    population = pd.read_csv(copy_fixture / "population_points.csv", dtype=str)
    population.loc[:, "pop_0_14"] = "0"
    population.to_csv(copy_fixture / "population_points.csv", index=False)
    from wpgis.io import load_dataset

    result = calculate_coverage(load_dataset(copy_fixture), "21:00", "weekday", "outpatient_pediatrics", 3000)
    assert result.coverage_rate is None
    assert result.covered_population == 0


def test_untrusted_districts_do_not_create_district_summary(dataset):
    result = calculate_coverage(dataset, "21:00", "weekday", "outpatient_pediatrics", 3000)
    assert result.by_district == []
