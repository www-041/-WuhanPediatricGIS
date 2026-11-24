import pytest

from wpgis.optimization import solve_mclp


@pytest.mark.parametrize("k,expected", [(0, 180), (1, 280), (2, 300)])
def test_t04_mclp_hand_calculation(dataset, k, expected):
    result = solve_mclp(dataset, 3000, k, "weekday", "outpatient_pediatrics")
    assert result.optimized_population == expected
    assert result.baseline_population == 180
    assert result.newly_covered_population == expected - 180
    assert result.solver_status == "Optimal"
    assert result.is_synthetic
    assert "SYNTHETIC_TEST_ONLY" in result.data_label
    if k == 1:
        assert result.selected_facility_ids == ["H002"]
    if k == 2:
        assert result.selected_facility_ids == ["H002", "H003"]


def test_k_larger_than_candidate_pool_fails(dataset):
    with pytest.raises(ValueError, match="K=3.*candidate count=2"):
        solve_mclp(dataset, 3000, 3, "weekday", "outpatient_pediatrics")


def test_existing_night_open_facility_is_never_a_candidate(dataset):
    from dataclasses import replace

    hospitals = dataset.hospitals.copy()
    hospitals.loc[hospitals.facility_id == "H001", "eligible_extension"] = "1"
    result = solve_mclp(replace(dataset, hospitals=hospitals), 3000, 1, "weekday", "outpatient_pediatrics")
    assert result.candidate_count == 2
    assert "H001" not in result.selected_facility_ids


def test_overlapping_candidate_coverage_counted_once(dataset):
    result = solve_mclp(dataset, 3000, 2, "weekday", "outpatient_pediatrics")
    assert result.optimized_population == result.baseline_population + result.newly_covered_population
    grid = result.by_grid.set_index("grid_id")
    assert bool(grid.loc["G004", "gained_coverage"])
    assert grid.loc["G004", "pop_0_14"] == 40


def test_empty_candidate_pool_returns_baseline(copy_fixture):
    import pandas as pd

    from wpgis.io import load_dataset

    hospitals = pd.read_csv(copy_fixture / "hospitals.csv", dtype=str)
    hospitals.loc[:, "out14"] = hospitals.loc[:, "out21"]
    hospitals.loc[:, "eligible_extension"] = "0"
    hospitals.to_csv(copy_fixture / "hospitals.csv", index=False)
    result = solve_mclp(load_dataset(copy_fixture), 3000, 0, "weekday", "outpatient_pediatrics")
    assert result.candidate_count == 0
    assert result.optimized_population == result.baseline_population == 180
    assert result.selected_facility_ids == []


def test_unknown_or_incomplete_network_is_rejected(dataset):
    import pandas as pd
    from dataclasses import replace

    changed = dataset.distances.drop(dataset.distances.index[0]).copy()
    with pytest.raises(ValueError, match="incomplete|unknown"):
        solve_mclp(replace(dataset, distances=changed), 3000, 1, "weekday", "outpatient_pediatrics")


def test_zero_population_is_reported_without_division(dataset):
    from dataclasses import replace

    population = dataset.population.copy()
    population["pop_0_14"] = 0
    result = solve_mclp(replace(dataset, population=population), 3000, 1, "weekday", "outpatient_pediatrics")
    assert result.optimized_population == 0
    assert result.optimized_rate is None
