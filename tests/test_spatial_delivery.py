import hashlib
import json

from scripts.audit_spatial_delivery import audit_manifest


def write_delivery(tmp_path, *, duplicate=False, wrong_version=False, accepted=False):
    label, version = "SYNTHETIC_TEST_ONLY", "synthetic-int-v1"
    feature = {
        "type": "Feature",
        "properties": {"facility_id": "TEST_H1"},
        "geometry": {"type": "Point", "coordinates": [0, 0]},
    }
    layer = {
        "type": "FeatureCollection",
        "data_label": label,
        "dataset_version": "other-version" if wrong_version else version,
        "features": [feature, feature] if duplicate else [feature],
    }
    payload = json.dumps(layer).encode()
    (tmp_path / "facilities.geojson").write_bytes(payload)
    manifest = {
        "schema_version": 1, "data_label": label, "dataset_version": version,
        "display_crs": "EPSG:4326", "acceptance_status": "accepted" if accepted else "pending",
        "files": {"facilities": {"file": "facilities.geojson", "bytes": len(payload),
                                "count": len(layer["features"]), "sha256": hashlib.sha256(payload).hexdigest()}},
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


def test_review_delivery_records_formal_and_map_gaps(tmp_path):
    report = audit_manifest(write_delivery(tmp_path))
    assert not report["errors"]
    assert report["pending"]
    assert report["unregistered_maps"] == [f"{n:02d}" for n in range(1, 12)]
    assert not report["formal_input_checks_passed"]


def test_spatial_delivery_rejects_cross_version_join(tmp_path):
    report = audit_manifest(write_delivery(tmp_path, wrong_version=True))
    assert any("version/CRS" in error for error in report["errors"])


def test_spatial_delivery_rejects_duplicate_facility_id(tmp_path):
    report = audit_manifest(write_delivery(tmp_path, duplicate=True))
    assert any("duplicate facility_id" in error for error in report["errors"])


def test_spatial_delivery_detects_changes_after_manifest_written(tmp_path):
    path = write_delivery(tmp_path)
    (tmp_path / "facilities.geojson").write_text("{}", encoding="utf-8")
    report = audit_manifest(path)
    assert any("SHA-256" in error for error in report["errors"])


def test_synthetic_manifest_cannot_declare_acceptance(tmp_path):
    report = audit_manifest(write_delivery(tmp_path, accepted=True))
    assert any("formal readiness" in error for error in report["errors"])


def test_raster_cells_are_validated_against_population_polygons(tmp_path):
    import numpy as np
    import rasterio
    from pyproj import Transformer
    from rasterio.transform import from_origin

    from scripts.audit_spatial_delivery import audit_raster

    path = tmp_path / "fixture.tif"
    with rasterio.open(path, "w", driver="GTiff", height=1, width=1, count=1,
                       dtype="float32", crs="EPSG:4547", transform=from_origin(500000, 3300000, 100, 100)) as raster:
        raster.write(np.array([[12]], dtype="float32"), 1)
    project = Transformer.from_crs(4547, 4326, always_xy=True).transform
    ring = [project(x, y) for x, y in [(500000, 3300000), (500100, 3300000),
                                     (500100, 3299900), (500000, 3299900), (500000, 3300000)]]
    features = {"TEST_1": {"geometry": {"type": "Polygon", "coordinates": [ring]},
                          "properties": {"pop_0_14": 12}}}
    audit_raster(path, features)
    features["TEST_1"]["properties"]["pop_0_14"] = 13
    import pytest
    with pytest.raises(ValueError, match="population differs"):
        audit_raster(path, features)
