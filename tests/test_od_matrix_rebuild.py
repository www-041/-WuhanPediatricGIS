"""SYNTHETIC_TEST_ONLY regression checks for the archived OD rebuild."""
import csv
import importlib.util
import json
import sys
from pathlib import Path

import pytest


def load_rebuild(monkeypatch, script_dir):
    pytest.importorskip("numpy")
    pytest.importorskip("shapefile")
    monkeypatch.syspath_prepend(str(script_dir))
    spec = importlib.util.spec_from_file_location(
        "od_rebuild", script_dir / "rebuild_matrix_v20261202.py"
    )
    rebuild = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rebuild)

    segment = dict(a=(0, 0), b=(200, 0), ax=0, ay=0, bx=100, by=0,
                   w=100, fwd=True, bwd=True, is_bt=False, name="", fclass="")
    monkeypatch.setattr(rebuild.B, "load_roads", lambda _: (
        [segment], {"lines": 1, "segments": 1},
    ))
    monkeypatch.setattr(rebuild.B, "main_component_mask",
                        lambda _: rebuild.np.array([True]))
    monkeypatch.setattr(rebuild, "load_pop_points", lambda: [
        {"id": "TEST_GRID_OK", "x": 10, "y": 0, "pop": 1},
        {"id": "TEST_GRID_FAR", "x": 10, "y": 3000, "pop": 1},
    ])
    monkeypatch.setattr(rebuild, "load_fac_points", lambda: [
        {"id": "TEST_FACILITY", "x": 90, "y": 0},
    ])
    return rebuild


@pytest.fixture
def rebuild(monkeypatch):
    return load_rebuild(monkeypatch, Path(__file__).resolve().parents[1] / "scripts" / "od_matrix")


@pytest.mark.parametrize("extra", [[], ["--multisnap", "2"]])
def test_snap_failure_is_unknown(rebuild, monkeypatch, tmp_path, extra):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["rebuild", *extra])
    suffix = "_multisnap2" if extra else ""
    rebuild.main()
    with (tmp_path / f"matrix_v20261202{suffix}.csv").open(encoding="utf-8-sig") as file:
        rows = {row["grid_id"]: row for row in csv.DictReader(file)}
    assert rows["TEST_GRID_OK"]["distance_m"] == "80"
    assert rows["TEST_GRID_FAR"]["route_status"] == "unknown"
    assert rows["TEST_GRID_FAR"]["distance_m"] == ""
    summary = json.loads((tmp_path / f"review/matrix_v20261202_summary{suffix}.json").read_text(encoding="utf-8"))
    assert (summary["reachable"], summary["unreachable"], summary["unknown"]) == (1, 0, 1)


def test_existing_output_is_preserved(rebuild, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["rebuild"])
    matrix = tmp_path / "matrix_v20261202.csv"
    matrix.write_bytes(b"previous matrix")
    with pytest.raises(SystemExit):
        rebuild.main()
    assert matrix.read_bytes() == b"previous matrix"
    assert not (tmp_path / rebuild.OUT_SNAP).exists()
    assert not (tmp_path / rebuild.OUT_SUM).exists()

def test_output_dir_uses_new_destination(rebuild, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    existing = tmp_path / rebuild.OUT_MATRIX
    existing.write_bytes(b"previous matrix")
    destination = tmp_path / "separate"
    monkeypatch.setattr(sys, "argv", ["rebuild", "--output-dir", str(destination)])
    rebuild.main()
    assert existing.read_bytes() == b"previous matrix"
    assert (destination / rebuild.OUT_MATRIX).is_file()


def test_excluded_segments_do_not_create_reachability(rebuild, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["rebuild"])
    monkeypatch.setattr(rebuild.B, "main_component_mask",
                        lambda _: rebuild.np.array([False]))
    rebuild.main()
    with (tmp_path / rebuild.OUT_MATRIX).open(encoding="utf-8-sig") as file:
        assert {row["route_status"] for row in csv.DictReader(file)} == {"unknown"}
