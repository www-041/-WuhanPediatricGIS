from wpgis.network_matrix import validate_distance_matrix


def _metadata(**overrides):
    return {
        "distance_unit": "m",
        "network_method": "MapGIS shortest path",
        "network_source": "confirmed road dataset",
        "network_version": "roads-v1",
        "analysis_crs": "EPSG:4547",
        "sample_routes_reference": "route-checks.csv",
        "max_supported_distance_m": 50000,
        "study_area_confirmed": True,
        "facility_set_confirmed": True,
        "network_direction_confirmed": True,
        "network_access_confirmed": True,
        "group_approved": True,
        "approval_reference": "meeting-record.md",
        **overrides,
    }


def _validate(rows, **kwargs):
    metadata = kwargs.pop("metadata", _metadata())
    return validate_distance_matrix(
        rows,
        grid_ids={"G1", "G2"},
        facility_ids={"H1"},
        metadata=metadata,
        **kwargs,
    )


def test_complete_reachable_and_unreachable_matrix_is_valid():
    result = _validate([
        {"grid_id": "G1", "facility_id": "H1", "distance_m": "125.5", "route_status": "reachable"},
        {"grid_id": "G2", "facility_id": "H1", "distance_m": "", "route_status": "unreachable"},
    ])
    assert result["pair_count"] == 2
    assert result["missing_pair_count"] == 0
    assert result["acceptance_ready"] is True


def test_duplicate_pair_and_missing_foreign_keys_are_errors():
    result = _validate([
        {"grid_id": "G1", "facility_id": "H1", "distance_m": "10", "route_status": "reachable"},
        {"grid_id": "G1", "facility_id": "H1", "distance_m": "11", "route_status": "reachable"},
        {"grid_id": "G9", "facility_id": "HX", "distance_m": "", "route_status": "unknown"},
    ])
    assert result["duplicate_pair_count"] == 1
    assert result["unknown_grid_ids"] == ["G9"]
    assert result["unknown_facility_ids"] == ["HX"]
    assert result["acceptance_ready"] is False


def test_unknown_route_is_preserved_but_blocks_acceptance():
    result = _validate([
        {"grid_id": "G1", "facility_id": "H1", "distance_m": "", "route_status": "unknown"},
        {"grid_id": "G2", "facility_id": "H1", "distance_m": "12", "route_status": "reachable"},
    ])
    assert result["unknown_route_count"] == 1
    assert "unknown_routes_present" in result["blockers"]


def test_bad_reachable_distance_and_unit_source_gates_are_reported():
    result = _validate([
        {"grid_id": "G1", "facility_id": "H1", "distance_m": "Infinity", "route_status": "reachable"},
        {"grid_id": "G2", "facility_id": "H1", "distance_m": "", "route_status": "unreachable"},
    ], metadata=_metadata(distance_unit="km", network_version=""))
    assert result["invalid_distance_count"] == 1
    assert "distance_unit_m_required" in result["blockers"]
    assert "network_version_missing" in result["blockers"]


def test_outlier_and_unconfirmed_threshold_truncation_are_not_silently_accepted():
    result = _validate([
        {"grid_id": "G1", "facility_id": "H1", "distance_m": "40000", "route_status": "reachable"},
        {"grid_id": "G2", "facility_id": "H1", "distance_m": "", "route_status": "unknown"},
    ], max_distance_m=30000, threshold_truncated=True, metadata=_metadata(threshold_semantics_confirmed=False))
    assert result["above_threshold_count"] == 1
    assert "threshold_semantics_unconfirmed" in result["blockers"]
    assert "unknown_routes_present" in result["blockers"]


def test_network_provenance_and_analysis_crs_are_required():
    result = _validate([
        {"grid_id": "G1", "facility_id": "H1", "distance_m": "1", "route_status": "reachable"},
        {"grid_id": "G2", "facility_id": "H1", "distance_m": "2", "route_status": "reachable"},
    ], metadata=_metadata(network_source="", sample_routes_reference="", analysis_crs="EPSG:4326"))
    assert "network_source_missing" in result["blockers"]
    assert "sample_routes_reference_missing" in result["blockers"]
    assert "analysis_crs_4547_required" in result["blockers"]


def test_unreachable_distance_and_missing_approval_reference_are_rejected():
    result = _validate([
        {"grid_id": "G1", "facility_id": "H1", "distance_m": "5", "route_status": "unreachable"},
        {"grid_id": "G2", "facility_id": "H1", "distance_m": "3", "route_status": "reachable"},
    ], metadata=_metadata(approval_reference=""))
    assert result["invalid_distance_count"] == 1
    assert "group_approval_reference_missing" in result["blockers"]
