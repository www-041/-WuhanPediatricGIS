from wpgis.m3_intake import (
    acceptance_blockers,
    compare_population_values,
    normalize_facility_record,
    normalize_open_status,
    normalize_population_record,
    summarize_numeric_gaps,
)


def test_open_status_keeps_critical_and_partial_as_unknown():
    assert normalize_open_status("是") == "1"
    assert normalize_open_status("否") == "0"
    assert normalize_open_status("临界") == ""
    assert normalize_open_status("部分") == ""
    assert normalize_open_status("不适用") == ""


def test_facility_normalization_separates_emergency_and_preserves_age_unknown():
    result = normalize_facility_record(
        {
            "MID": "WH001",
            "NAME": "测试医院",
            "DIST": "武昌区",
            "LON": 114.3,
            "LAT": 30.5,
            "OPEN14": "是",
            "OPEN21": "临界",
            "EM14": "否",
            "EM21": "是",
            "AGE_MIN": None,
            "AGE_MAX": None,
            "AGE_STAT": "未标注·待补录",
            "raw_marker": "keep-me",
        }
    )

    assert result["facility_id"] == "WH001"
    assert result["out14"] == "1"
    assert result["out21"] == ""
    assert result["emergency14"] == "0"
    assert result["emergency21"] == "1"
    assert result["age_min"] == ""
    assert result["age_max"] == ""
    assert result["source_MID"] == "WH001"
    assert result["source_fields"]["raw_marker"] == "keep-me"


def test_population_normalization_preserves_opaque_id_and_raster_value():
    result = normalize_population_record(
        {
            "pid": "0007",
            "pop_00": 1.11,
            "pop_01": 2.22,
            "pop_05": 3.33,
            "pop_10": 4.44,
            "pop_0_14": 11.1,
            "district": "武昌区",
        },
        lon=114.3,
        lat=30.5,
        x_4547=530000,
        y_4547=3380000,
        raster_pop_0_14=11.123456,
    )

    assert result["grid_id"] == "0007"
    assert result["pop_0_14"] == 11.123456
    assert result["pop_0_14_source"] == 11.1
    assert result["pop_00"] == 1.11
    assert result["source_pid"] == "0007"


def test_population_raster_comparison_allows_two_decimal_source_rounding():
    result = compare_population_values([10.12, 20.25], [10.1234, 20.2549], tolerance=0.0051)
    assert result["consistent"] is True
    assert result["mismatch_count"] == 0


def test_missing_distance_matrix_blocks_formal_acceptance():
    blockers = acceptance_blockers(
        distance_matrix_present=False,
        matrix_complete=False,
        mapgis_route_provenance=False,
        study_area_confirmed=False,
        coordinates_verified=False,
        pediatric_age_resolved=False,
        group_approved=False,
    )

    assert "distance_matrix_missing" in blockers
    assert "matrix_incomplete" in blockers
    assert "study_area_unconfirmed" in blockers
    assert "group_approval_missing" in blockers


def test_attachment_gap_summary_describes_planar_diagnostics_only():
    result = summarize_numeric_gaps([0.075, 46.462, 623.4, 1130.356])
    assert result == {
        "count": 4,
        "min_m": 0.075,
        "median_m": 334.931,
        "p95_m": 1054.313,
        "max_m": 1130.356,
        "over_100m_count": 2,
    }
