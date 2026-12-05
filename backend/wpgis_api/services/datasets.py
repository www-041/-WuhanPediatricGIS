import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from threading import Lock

from wpgis.domain import Dataset, ValidationReport
from wpgis.network_matrix import validate_distance_matrix
from wpgis.io import load_dataset
from wpgis.validation import validate_dataset


class DatasetUnavailable(Exception):
    def __init__(self, code: str, message_zh: str, status_code: int = 409):
        self.code = code
        self.message_zh = message_zh
        self.status_code = status_code
        super().__init__(message_zh)


@dataclass
class Settings:
    project_root: Path
    synthetic_data_dir: Path
    real_data_dir: Path
    api_port: int = 8001
    api_host: str = "127.0.0.1"

    @classmethod
    def from_environment(cls) -> "Settings":
        root = Path(__file__).resolve().parents[3]
        return cls(
            project_root=Path(os.environ.get("WPGIS_PROJECT_ROOT", root)).resolve(),
            synthetic_data_dir=Path(os.environ.get("WPGIS_TEST_DATA_DIR", root / "data" / "test")).resolve(),
            real_data_dir=Path(os.environ.get("WPGIS_REAL_DATA_DIR", root / "data" / "processed" / "accepted_v1")).resolve(),
            api_port=int(os.environ.get("WPGIS_API_PORT", "8001")),
            api_host=os.environ.get("WPGIS_API_HOST", "127.0.0.1"),
        )


def is_accepted_real(dataset: Dataset, report: ValidationReport) -> bool:
    return (
        dataset.data_label == "REAL_VALIDATED"
        and dataset.metadata.get("acceptance_status") == "accepted"
        and report.is_complete
        and report.error_count == 0
        and bool(dataset.metadata.get("source_version") or dataset.metadata.get("study_area_version"))
        and validate_distance_matrix(
            dataset.distances.to_dict("records"),
            grid_ids=set(dataset.population.grid_id),
            facility_ids=set(dataset.hospitals.facility_id),
            metadata=dataset.metadata.get("network_metadata", {}),
            threshold_truncated=dataset.metadata.get("network_metadata", {}).get("threshold_truncated", False),
        )["acceptance_ready"]
    )


class DatasetService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._lock = Lock()
        self._snapshots = {}

    @staticmethod
    def _input_signature(directory: Path) -> tuple:
        signatures = []
        for name in ("hospitals.csv", "population_points.csv", "distance_matrix.csv",
                     "metadata.json", "network_metadata.json", "hospital_schedule.csv"):
            path = directory / name
            try:
                stat = path.stat()
                signatures.append((path.resolve(), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns))
            except FileNotFoundError:
                signatures.append(None)
        return tuple(signatures)

    def _snapshot(self, mode: str):
        directory = self.directory_for(mode)
        with self._lock:
            signature = self._input_signature(directory)
            previous = self._snapshots.get(mode)
            if previous and previous[0] == signature:
                return previous[1]
            snapshot = self._inspect(mode)
            if signature == self._input_signature(directory):
                self._snapshots[mode] = (signature, snapshot)
                return snapshot
            raise DatasetUnavailable("DATA_CHANGED", "数据文件正在更新，请稍后重试。", 409)

    def directory_for(self, mode: str) -> Path:
        return self.settings.synthetic_data_dir if mode == "synthetic_demo" else self.settings.real_data_dir

    def inspect(self, mode: str) -> dict[str, Any]:
        status, _, _ = self._snapshot(mode)
        return status

    def _inspect(self, mode: str):
        directory = self.directory_for(mode)
        files = {
            "hospitals": directory / "hospitals.csv",
            "population": directory / "population_points.csv",
            "distance_matrix": directory / "distance_matrix.csv",
            "metadata": directory / "metadata.json",
        }
        available = {name: path.is_file() for name, path in files.items()}
        base = {
            "mode": mode,
            "is_synthetic": mode == "synthetic_demo",
            "files": available,
            "data_label": "SYNTHETIC_TEST_ONLY" if mode == "synthetic_demo" else "UNVERIFIED_DATA",
            "state": "pending",
            "message_zh": "真实数据待接入" if mode == "real_validated" else "合成演示数据不可用",
            "validation": None,
            "layer_files": self._layer_status(directory, mode),
        }
        if not all(available.values()):
            return base, None, None
        try:
            dataset = load_dataset(directory)
            report = validate_dataset(dataset)
        except Exception as exc:
            base.update(state="invalid", message_zh="数据文件无法读取，请检查格式与编码", validation_error=str(exc))
            return base, None, None
        base["data_label"] = dataset.data_label
        base["dataset_version"] = dataset.metadata.get("source_version") or dataset.metadata.get("study_area_version")
        base["validation"] = report.to_dict()
        if mode == "synthetic_demo":
            ready = dataset.is_synthetic and report.is_complete and report.error_count == 0
            base.update(state="ready" if ready else "invalid", message_zh="合成测试数据已校验" if ready else "合成测试数据校验未通过")
        else:
            ready = is_accepted_real(dataset, report)
            base.update(state="ready" if ready else "pending", message_zh="正式数据已验收" if ready else "真实数据待接入或尚未完成验收")
        return base, dataset, report

    def load(self, mode: str) -> tuple[Dataset, ValidationReport]:
        status, dataset, report = self._snapshot(mode)
        if status["state"] != "ready" or dataset is None or report is None:
            if mode == "real_validated":
                raise DatasetUnavailable("REAL_DATA_NOT_ACCEPTED", "真实数据待接入或尚未通过完整验收，正式分析暂不可用。")
            raise DatasetUnavailable("SYNTHETIC_DATA_UNAVAILABLE", "合成演示数据不可用或未通过校验。", 503)
        return dataset, report

    def geojson_layer(self, mode: str, layer_name: str) -> dict[str, Any]:
        dataset, _ = self.load(mode)
        if layer_name not in {"roads", "study_area"}:
            raise ValueError("动态图层必须通过对应的分析适配函数生成")
        if mode == "synthetic_demo":
            path = self.settings.synthetic_data_dir / "layers" / f"{layer_name}.geojson"
        else:
            relative = (dataset.metadata.get("geojson_layers") or {}).get(layer_name)
            if not relative:
                raise DatasetUnavailable("LAYER_NOT_AVAILABLE", f"正式数据尚未提供{layer_name} GeoJSON图层。", 404)
            path = self._safe_path(self.settings.real_data_dir, relative)
        if not path.is_file():
            raise DatasetUnavailable("LAYER_NOT_AVAILABLE", f"{layer_name} GeoJSON图层尚未接入。", 404)
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DatasetUnavailable("INVALID_GEOJSON", f"{layer_name} GeoJSON文件无法读取或格式错误。", 422) from exc
        if payload.get("type") != "FeatureCollection" or not isinstance(payload.get("features"), list):
            raise DatasetUnavailable("INVALID_GEOJSON", f"{layer_name} GeoJSON必须是FeatureCollection。", 422)
        payload["data_label"] = dataset.data_label
        payload["is_synthetic"] = dataset.is_synthetic
        for feature in payload["features"]:
            feature.setdefault("properties", {})
            feature["properties"].setdefault("data_label", dataset.data_label)
            if dataset.is_synthetic:
                feature["properties"].setdefault("note", "SYNTHETIC_TEST_ONLY：抽象测试几何，不代表真实道路或行政区")
        return payload

    @staticmethod
    def _safe_path(root: Path, relative: str) -> Path:
        base = root.resolve()
        candidate = (base / relative).resolve()
        if base != candidate and base not in candidate.parents:
            raise DatasetUnavailable("INVALID_LAYER_PATH", "图层配置路径必须位于当前数据目录内。", 422)
        return candidate

    def _layer_status(self, directory: Path, mode: str) -> dict[str, bool]:
        if mode == "synthetic_demo":
            return {name: (directory / "layers" / f"{name}.geojson").is_file() for name in ("roads", "study_area")}
        return {"roads": False, "study_area": False}
