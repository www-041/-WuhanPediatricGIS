import csv
import io
import json
import math
from typing import Literal

import pandas as pd
from fastapi import APIRouter, Query, Request

from fastapi.responses import Response

from wpgis import __version__ as core_version
from wpgis.coverage import calculate_coverage
from wpgis.optimization import solve_mclp

from ..schemas.api import AnalysisRequest, ComparisonRequest, OptimizationRequest
from ..services.datasets import DatasetService, DatasetUnavailable


router = APIRouter(prefix="/api")
Mode = Literal["real_validated", "synthetic_demo"]
Time = Literal["14:00", "21:00"]


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message_zh: str):
        self.status_code = status_code
        self.code = code
        self.message_zh = message_zh
        super().__init__(message_zh)


def _service(request: Request) -> DatasetService:
    return request.app.state.dataset_service


def _as_value(value):
    if value is None:
        return None
    if hasattr(value, "item"):
        value = value.item()
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _records(frame: pd.DataFrame) -> list[dict]:
    return [{key: _as_value(value) for key, value in row.items()} for row in frame.to_dict(orient="records")]


def _collection(mode: str, dataset, features: list[dict]) -> dict:
    return {
        "type": "FeatureCollection",
        "mode": mode,
        "data_label": dataset.data_label,
        "is_synthetic": dataset.is_synthetic,
        "features": features,
    }


def _feature(geometry: dict, properties: dict, data_label: str) -> dict:
    props = dict(properties)
    props["data_label"] = data_label
    if data_label == "SYNTHETIC_TEST_ONLY":
        props["is_synthetic"] = True
    return {"type": "Feature", "geometry": geometry, "properties": props}


def _facility_record(row, data_label: str, scenario_time: str | None = None) -> dict:
    field = "out14" if scenario_time == "14:00" else "out21" if scenario_time == "21:00" else None
    opening = str(getattr(row, field, "")).strip() if field else ""
    record = {
        "facility_id": str(row.facility_id),
        "name": str(row.name),
        "district": str(getattr(row, "district", "")) or None,
        "address": getattr(row, "address", None) or None,
        "lon": _as_value(getattr(row, "lon", None)),
        "lat": _as_value(getattr(row, "lat", None)),
        "out14": _as_value(getattr(row, "out14", None)),
        "out21": _as_value(getattr(row, "out21", None)),
        "service_type": "outpatient_pediatrics",
        "service_time": "工作日14:00、21:00普通儿科门诊状态以对应字段为准",
        "currently_available": (opening == "1") if field and opening in {"0", "1"} else None,
        "data_label": data_label,
        "is_synthetic": data_label == "SYNTHETIC_TEST_ONLY",
    }
    return record


@router.get("/health")
def health(request: Request):
    return {"status": "ok", "service": "wpgis-api", "api_version": request.app.version}


@router.get("/meta")
def metadata(request: Request):
    service = _service(request)
    real_status = service.inspect("real_validated")
    demo_status = service.inspect("synthetic_demo")
    return {
        "project_name": "武汉市儿科医疗服务时空可达性与资源配置辅助决策系统",
        "version": request.app.version,
        "analysis_core_version": core_version,
        "default_mode": "real_validated",
        "real_data_state": real_status["state"],
        "real_data_message": real_status["message_zh"],
        "synthetic_demo_available": demo_status["state"] == "ready",
        "synthetic_data_label": "SYNTHETIC_TEST_ONLY",
    }


@router.get("/data/status")
def data_status(request: Request, mode: Mode = "real_validated"):
    return _service(request).inspect(mode)


@router.get("/scenarios")
def scenarios():
    return {
        "supported_times": ["14:00", "21:00"],
        "service_types": ["outpatient_pediatrics"],
        "day_types": ["weekday"],
        "thresholds_m": [3000, 5000],
        "minimum_threshold_m": 1,
        "maximum_threshold_m": 50000,
        "default_threshold_m": 3000,
        "baseline_time": "21:00",
        "default_k": 1,
    }


@router.get("/facilities")
def facilities(
    request: Request,
    mode: Mode = "real_validated",
    q: str = "",
    district: str = "",
    time: Time | None = None,
    service: str = "outpatient_pediatrics",
):
    if service != "outpatient_pediatrics":
        raise ApiError(422, "UNSUPPORTED_SERVICE", "当前仅支持普通儿科门诊筛选。")
    dataset, _ = _service(request).load(mode)
    frame = dataset.hospitals.copy()
    if q.strip():
        pattern = q.strip()
        frame = frame[frame.name.astype(str).str.contains(pattern, case=False, regex=False)]
    if district.strip() and "district" in frame:
        frame = frame[frame.district.astype(str).str.contains(district.strip(), case=False, regex=False)]
    items = [_facility_record(row, dataset.data_label, time) for row in frame.itertuples(index=False)]
    if time:
        items = [item for item in items if item["currently_available"] is True]
    return {
        "mode": mode,
        "data_label": dataset.data_label,
        "is_synthetic": dataset.is_synthetic,
        "count": len(items),
        "items": items,
    }


@router.get("/facilities/{facility_id}")
def facility_detail(request: Request, facility_id: str, mode: Mode = "real_validated"):
    dataset, _ = _service(request).load(mode)
    match = dataset.hospitals[dataset.hospitals.facility_id.astype(str) == facility_id]
    if match.empty:
        raise ApiError(404, "FACILITY_NOT_FOUND", "没有找到该医疗机构记录。")
    result = _facility_record(next(match.itertuples(index=False)), dataset.data_label)
    if not dataset.schedule.empty and "facility_id" in dataset.schedule:
        entries = dataset.schedule[dataset.schedule.facility_id.astype(str) == facility_id]
        result["schedule"] = _records(entries)
    else:
        result["schedule"] = []
    return result


@router.get("/layers/facilities")
def facility_layer(request: Request, mode: Mode = "real_validated"):
    dataset, _ = _service(request).load(mode)
    features = []
    for row in dataset.hospitals.itertuples(index=False):
        properties = _facility_record(row, dataset.data_label)
        features.append(_feature({"type": "Point", "coordinates": [float(row.lon), float(row.lat)]}, properties, dataset.data_label))
    return _collection(mode, dataset, features)


@router.get("/layers/population")
def population_layer(request: Request, mode: Mode = "real_validated"):
    dataset, _ = _service(request).load(mode)
    features = []
    for row in dataset.population.itertuples(index=False):
        properties = {
            "grid_id": str(row.grid_id),
            "pop_0_14": float(row.pop_0_14),
            "district": getattr(row, "district", None),
        }
        features.append(_feature({"type": "Point", "coordinates": [float(row.lon), float(row.lat)]}, properties, dataset.data_label))
    return _collection(mode, dataset, features)


@router.get("/layers/coverage")
def coverage_layer(
    request: Request,
    mode: Mode = "real_validated",
    time: Time = "21:00",
    day_type: Literal["weekday"] = "weekday",
    service: str = "outpatient_pediatrics",
    threshold_m: float = Query(default=3000, gt=0, le=50000, allow_inf_nan=False),
):
    dataset, _ = _service(request).load(mode)
    try:
        result = calculate_coverage(dataset, time, day_type, service, threshold_m)
    except ValueError as exc:
        raise ApiError(422, "ANALYSIS_INVALID", str(exc)) from exc
    coordinates = dataset.population.set_index("grid_id")[["lon", "lat"]]
    features = []
    for row in result.by_grid.itertuples(index=False):
        point = coordinates.loc[str(row.grid_id)]
        properties = {key: _as_value(value) for key, value in row._asdict().items()}
        features.append(_feature({"type": "Point", "coordinates": [float(point.lon), float(point.lat)]}, properties, dataset.data_label))
    return _collection(mode, dataset, features)


@router.get("/layers/roads")
@router.get("/layers/study_area")
def external_geojson_layer(request: Request, mode: Mode = "real_validated"):
    layer_name = request.url.path.rsplit("/", 1)[-1]
    payload = _service(request).geojson_layer(mode, layer_name)
    payload["mode"] = mode
    return payload


@router.get("/layers/selected")
def selected_facility_layer(request: Request, facility_ids: str = "", mode: Mode = "real_validated"):
    dataset, _ = _service(request).load(mode)
    selected = {facility_id for facility_id in facility_ids.split(",") if facility_id}
    frame = dataset.hospitals[dataset.hospitals.facility_id.astype(str).isin(selected)]
    features = [
        _feature(
            {"type": "Point", "coordinates": [float(row.lon), float(row.lat)]},
            {**_facility_record(row, dataset.data_label), "selected": True},
            dataset.data_label,
        )
        for row in frame.itertuples(index=False)
    ]
    return _collection(mode, dataset, features)


@router.post("/coverage/calculate")
def coverage_calculate(payload: AnalysisRequest, request: Request):
    dataset, report = _service(request).load(payload.mode)
    try:
        result = calculate_coverage(dataset, payload.time, payload.day_type, payload.service, payload.threshold_m)
    except ValueError as exc:
        raise ApiError(422, "ANALYSIS_INVALID", str(exc)) from exc
    status = "complete" if result.is_complete else "incomplete"
    return {
        "parameters": payload.model_dump(),
        "mode": payload.mode,
        "dataset_version": dataset.metadata.get("source_version", dataset.metadata.get("study_area_version")),
        "data_source": "synthetic_test_fixture" if dataset.is_synthetic else "accepted_gis_dataset",
        "data_label": dataset.data_label,
        "is_synthetic": dataset.is_synthetic,
        "status": status,
        "validation": report.to_dict(),
        "summary": result.summary(),
        "by_grid": _records(result.by_grid),
        "warnings": result.warnings,
    }


@router.post("/optimization/solve")
def optimization_solve(payload: OptimizationRequest, request: Request):
    dataset, report = _service(request).load(payload.mode)
    try:
        result = solve_mclp(dataset, payload.threshold_m, payload.k, payload.day_type, payload.service, payload.time)
    except ValueError as exc:
        raise ApiError(422, "OPTIMIZATION_INVALID", str(exc)) from exc
    except RuntimeError as exc:
        raise ApiError(503, "MODEL_SOLVER_ERROR", "优化求解器未能返回最优解，请检查输入或本机CBC求解器。") from exc
    selected = set(result.selected_facility_ids)
    hospitals = dataset.hospitals[dataset.hospitals.facility_id.astype(str).isin(selected)]
    selected_items = [_facility_record(row, dataset.data_label) for row in hospitals.itertuples(index=False)]
    return {
        "parameters": payload.model_dump(),
        "mode": payload.mode,
        "dataset_version": dataset.metadata.get("source_version", dataset.metadata.get("study_area_version")),
        "data_source": "synthetic_test_fixture" if dataset.is_synthetic else "accepted_gis_dataset",
        "data_label": dataset.data_label,
        "is_synthetic": dataset.is_synthetic,
        "status": result.solver_status.lower(),
        "validation": report.to_dict(),
        "summary": result.summary(),
        "selected_facilities": selected_items,
        "by_grid": _records(result.by_grid),
        "warnings": result.notes,
    }


@router.post("/analysis/compare")
def compare_scenarios(payload: ComparisonRequest, request: Request):
    dataset, _ = _service(request).load(payload.mode)
    source = {
        "mode": payload.mode,
        "dataset_version": dataset.metadata.get("source_version") or dataset.metadata.get("study_area_version"),
        "data_label": dataset.data_label,
        "day_type": "weekday",
        "service": "outpatient_pediatrics",
    }
    scenarios = []
    for threshold in dict.fromkeys(payload.thresholds_m):
        try:
            for time in ("14:00", "21:00"):
                result = calculate_coverage(dataset, time, "weekday", source["service"], threshold)
                scenarios.append({"analysis": "coverage", "time": time, "threshold_m": threshold,
                                  "status": "complete" if result.is_complete else "incomplete",
                                  "summary": result.summary(), "by_grid": _records(result.by_grid)})
            candidate_count = None
            for k in dict.fromkeys([0, *payload.k_values]):
                row = {"analysis": "optimization", "time": "21:00", "threshold_m": threshold, "k": k}
                if candidate_count is not None and k > candidate_count:
                    scenarios.append({**row, "status": "infeasible", "candidate_count": candidate_count})
                    continue
                plan = solve_mclp(dataset, threshold, k)
                candidate_count = plan.candidate_count
                scenarios.append({**row, "status": "complete", "summary": plan.summary(),
                                  "by_grid": _records(plan.by_grid)})
        except ValueError as exc:
            raise ApiError(422, "ANALYSIS_INVALID", str(exc)) from exc
        except RuntimeError as exc:
            raise ApiError(503, "MODEL_SOLVER_ERROR", str(exc)) from exc
    return {**source, "scenarios": scenarios}


@router.post("/analysis/download")
def download_comparison(payload: ComparisonRequest, request: Request, format: Literal["csv", "json"] = "csv",
                        detail: Literal["summary", "by_grid"] = "summary"):
    result = compare_scenarios(payload, request)
    scenarios = result.pop("scenarios")
    if format == "json":
        content = json.dumps({**result, "scenarios": scenarios}, ensure_ascii=False, allow_nan=False)
        media_type = "application/json"
    else:
        rows = []
        for scenario in scenarios:
            context = {**result, **{key: value for key, value in scenario.items() if key not in {"summary", "by_grid"}}}
            records = scenario.get("by_grid", [{}]) if detail == "by_grid" else [scenario.get("summary", {})]
            for record in records:
                rows.append({**context, **{key: json.dumps(value, ensure_ascii=False) if isinstance(value, list) else value
                                           for key, value in record.items()}})
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=list(dict.fromkeys(key for row in rows for key in row)))
        writer.writeheader()
        writer.writerows(rows)
        content = "\ufeff" + stream.getvalue()
        media_type = "text/csv"
    return Response(content, media_type=media_type,
                    headers={"Content-Disposition": f'attachment; filename="scenario-comparison.{format}"'})

@router.post("/layers/optimization")
def optimization_layer(payload: OptimizationRequest, request: Request):
    dataset, _ = _service(request).load(payload.mode)
    try:
        plan = solve_mclp(dataset, payload.threshold_m, payload.k, payload.day_type, payload.service, payload.time)
    except ValueError as exc:
        raise ApiError(422, "OPTIMIZATION_INVALID", str(exc)) from exc
    except RuntimeError as exc:
        raise ApiError(503, "MODEL_SOLVER_ERROR", str(exc)) from exc
    geometry = {r.grid_id: {"type": "Point", "coordinates": [float(r.lon), float(r.lat)]}
                for r in dataset.population.itertuples(index=False)}
    geometry_kind = "population_points"
    if (dataset.metadata.get("geojson_layers") or {}).get("population_grid"):
        relative = dataset.metadata["geojson_layers"]["population_grid"]
        path = DatasetService._safe_path(dataset.data_dir, relative)
        try:
            layer = json.loads(path.read_text(encoding="utf-8-sig"))
            polygons = {}
            for feature in layer["features"]:
                gid = feature["properties"]["grid_id"]
                shape = feature["geometry"]
                if gid in polygons or shape["type"] not in {"Polygon", "MultiPolygon"} or not shape["coordinates"]:
                    raise ValueError
                polygons[gid] = shape
            if layer["type"] != "FeatureCollection" or polygons.keys() != geometry.keys():
                raise ValueError
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ApiError(422, "INVALID_GRID_LAYER", "网格面须按唯一 grid_id 与人口表一一对应。") from exc
        geometry, geometry_kind = polygons, "population_grid"
    features = [_feature(geometry[row["grid_id"]], row, dataset.data_label) for row in _records(plan.by_grid)]
    return {**_collection(payload.mode, dataset, features), "geometry_source": geometry_kind,
            "parameters": payload.model_dump(), "selected_facility_ids": plan.selected_facility_ids}
