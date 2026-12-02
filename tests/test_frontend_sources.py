import json

import pytest

from scripts.prepare_frontend_data import SOURCE_ROLES, boundary_parts, load_sources, sha256, summary


def test_source_selection_requires_matching_hashes(tmp_path):
    files = {}
    for role in SOURCE_ROLES:
        source = tmp_path / (role + ".shp")
        source.write_text(role, encoding="utf-8")
        files[role] = {"file": source.name, "sha256": sha256(source)}
    road = tmp_path / "motor_roads.shp"
    files["motor_roads"]["sidecars"] = {}
    for suffix in (".shx", ".dbf", ".prj"):
        sidecar = road.with_suffix(suffix)
        sidecar.write_text(suffix, encoding="utf-8")
        files["motor_roads"]["sidecars"][suffix] = sha256(sidecar)
    config = tmp_path / "sources.json"
    config.write_text(json.dumps({"dataset_version": "synthetic-test", "files": files}), encoding="utf-8")
    assert load_sources(config)[0] == "synthetic-test"
    road.with_suffix(".prj").write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="road sidecar"):
        load_sources(config)


def test_boundary_preserves_both_parts_and_checks_version():
    def feature(lon):
        return {"geometry": {"type": "Polygon", "coordinates": [
            [(lon, 30.5), (lon + .01, 30.5), (lon + .01, 30.51), (lon, 30.51), (lon, 30.5)]
        ]}}

    data = {"dataset_version": "synthetic-boundary", "features": [feature(114), feature(114.2)]}
    assert len(boundary_parts(data, "synthetic-boundary")) == 2
    with pytest.raises(ValueError, match="version"):
        boundary_parts(data, "other")
    data["features"].pop()
    with pytest.raises(ValueError, match="preserve two parts"):
        boundary_parts(data, "synthetic-boundary")


def test_reference_statistics_come_from_table_flags():
    hospitals = {
        "a": {"out14": "1", "out21": "0", "eligible_extension": "1"},
        "b": {"out14": "0", "out21": "1", "eligible_extension": ""},
    }
    assert summary(hospitals) == {"out14": 1, "out21": 1, "extension_candidates": 1}
