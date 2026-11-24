from pathlib import Path

import pandas as pd
import pytest

from wpgis.io import load_dataset


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def synthetic_dir():
    return ROOT / "data" / "test"


@pytest.fixture
def dataset(synthetic_dir):
    return load_dataset(synthetic_dir)


@pytest.fixture
def copy_fixture(tmp_path, synthetic_dir):
    target = tmp_path / "data"
    target.mkdir()
    for path in synthetic_dir.glob("*.csv"):
        (target / path.name).write_bytes(path.read_bytes())
    (target / "metadata.json").write_bytes((synthetic_dir / "metadata.json").read_bytes())
    if (synthetic_dir / "layers").exists():
        import shutil

        shutil.copytree(synthetic_dir / "layers", target / "layers")
    return target


def write_table(directory, filename, frame, encoding="utf-8"):
    frame.to_csv(directory / filename, index=False, encoding=encoding)
