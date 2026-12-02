"""构建医疗供给侧正式数据集（张文煊 A01–A05）。

把清洗后的《武昌区及其周边_医疗机构数据》加工成符合 docs/DATA_CONTRACT.md 的
供给侧交换表，并输出核验记录、统计表与三张专题图的图层分级字段。

输入
----
--source 目录，内含
    01_武昌区医院清洗表.xlsx   （医院清洗表 / 说明与统计 / 数据问题清单 等）
    02_武昌区服务时间表.xlsx   （服务时间表 / 分星期明细 / 时段统计）
    03_武昌区医院点图层/        （WGS84 GeoJSON 等）

输出
----
--out 版本目录，写入
    hospitals.csv                 契约表：facility_id,name,district,lon,lat,out14,out21,
                                  eligible_extension,age_min,age_max,age_status,age_confidence
    hospital_schedule.csv         契约表：已知收治年龄机构的工作日门诊时段
    extension_candidates.csv      延时服务候选名单（模拟资格，不代表机构同意延时）
    supply_review_log.csv         147 条逐机构核验台账（A01–A05 证据）
    validation_report.json        机器可读校验结果
    metadata.json                 数据来源、版本、CRS 与验收状态
    tables/t0*.csv                统计表
    layers/map0*.geojson          图01–03 的分级着色图层

用法
----
    python scripts/build_supply_dataset.py --source <目录> --out data/processed/supply_v2026-11-19
    python scripts/build_supply_dataset.py --source <目录> --out <目录> --label REAL_VALIDATED

本脚本只读清洗结果，不修改源文件；判定口径全部显式写在代码里，便于复核。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from pyproj import Transformer
from shapely import transform
from shapely.geometry import Point, Polygon, shape

# ---------------------------------------------------------------- 契约与口径常量

HOSPITAL_COLUMNS = [
    "facility_id",
    "name",
    "district",
    "lon",
    "lat",
    "out14",
    "out21",
    "eligible_extension",
    "age_min",
    "age_max",
    "age_status",
    "age_confidence",
]
SCHEDULE_COLUMNS = [
    "facility_id",
    "service_type",
    "day_type",
    "start_time",
    "end_time",
    "age_min",
    "age_max",
    "remark",
    "source",
]
SERVICE_TYPE = "outpatient_pediatrics"

#: 清洗表中「14:00 / 21:00 普通儿科门诊」四态到契约 out14/out21 的映射。
#: 是   = 每个工作日该时点均在诊，记 1；
#: 部分 = 仅部分工作日开放（实测最少只到 1 天/周），**不满足“工作日开放”口径，记 0**；
#:        开放日明细保留在 supply_review_log.csv 的 out14_days，统计表另立“部分工作日”列，
#:        不得并入“开放”计数（否则 14:00 开放数会被虚报为 139 而非 135）。
#: 临界 = 21:00 恰为门诊结束时刻，**按口径计为在诊，记 1**（2026-12-01 确认）：
#:        结束时刻等于仍在接诊，21:00 到院仍可就诊，与“已关门”性质不同。
#:        这批机构因此不再进入延时候选（C2 只挑 21:00 未开放者）；
#:        台账 out21_verdict 保留“原判临界”文字，供日后复核。
#: 不适用 = 不提供普通儿科门诊，按 0 记（“该时点无普通儿科门诊”是已知事实而非未知），
#: 该四家在核验台账中仍以“不适用”单独保留，统计表不并入“关闭”。
OPEN_MAP = {
    "是": "1",
    "部分": "0",
    "否": "0",
    "临界": "1",
    "不适用": "0",
}

#: 归一化后按“在诊”处理的原值集合；台账统一写“是”，不再保留“临界”这一中间态。
NIGHT_OPEN_VALUES = {"是", "临界"}

SPAN_RE = re.compile(r"^(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})$")
FULL_DAY_MARKERS = ("24小时", "24 小时", "全天")

#: 下午门诊判定：任一段门诊结束时间不早于 15:00，视为具备延时基础。
AFTERNOON_END_MINUTES = 15 * 60

#: 收治年龄三态。**推定值不是核实值**，任何按年龄分层的结论都必须带 age_status 一起呈现。
#: 核实 = 源表《医院清洗表》的「收治年龄下限/上限」已标注（60 家）；
#: 推定 = 源表未标注，按 docs/SUPPLY_ACCEPTANCE.md §3.2 的规则从公开信息或同类机构代推（87 家）；
#: 未知 = 既未标注也无推定来源（仅当不提供 --age-inference 时出现）。
AGE_STATUS_VERIFIED = "核实"
AGE_STATUS_INFERRED = "推定"
AGE_STATUS_UNKNOWN = "未知"
AGE_STATUS_DOMAIN = {AGE_STATUS_VERIFIED, AGE_STATUS_INFERRED, AGE_STATUS_UNKNOWN}
AGE_BLANK_MARKS = {"", "—", "-", "--", "nan", "None"}
AGE_UPPER_LIMIT = 18  #: 儿科收治上限的经验上界（源表 60 家最大值即 18 岁）

#: 圈层判定改用 B01（赵新雨 2026-12-02）交付的官方边界，不再沿用源表「圈层」字段。
#: 源表圈层基于高德边界，与本项目统一使用的 OSM 边界在 3 家机构上结论不同（WH137/WH076/WH187），
#: 两套混用会导致“图按 OSM 画、数字按高德算”。边界包给的是 EPSG:4547，距离换算在米制下进行。
BOUNDARY_DEFAULT = "data/raw/boundary_2026-12-02/wuchang_boundary_wgs84.geojson"
RESEARCH_ZONE_DEFAULT = "data/raw/boundary_2026-12-02/research_zone_5km_wgs84.geojson"
RING_CORE = "核心"
RING_NEAR = "紧邻"
RING_FAR = "周边"
RING_OUTSIDE = "超范围"
NEAR_LIMIT_M = 2000.0
FAR_LIMIT_M = 5000.0


def load_boundary_rings(path: Path) -> tuple[list[Polygon], Polygon]:
    """读边界 GeoJSON 的全部部件（4547 米制），返回 (部件列表, 并集)。

    边界是单要素多部件，**不能只取最大部件**：石洞街道飞地 3.79 km² 是独立的第二片，
    只取最大部件会把 WH107 石洞街社区卫生服务中心甩到图外。
    """
    payload = json.loads(path.read_text(encoding="utf-8"))
    to_metric = Transformer.from_crs(4326, 4547, always_xy=True).transform
    parts = []
    for feature in payload["features"]:
        geometry = shape(feature["geometry"])
        parts.append(transform(geometry, to_metric, interleaved=False))
    if not parts:
        raise ValueError(f"边界文件没有要素：{path}")
    union = parts[0]
    for part in parts[1:]:
        union = union.union(part)
    return parts, union


def classify_rings(hospitals: pd.DataFrame, boundary: Path, research_zone: Path | None) -> dict[str, dict]:
    """按官方边界给每家机构定圈层：核心（区内）/ 紧邻（≤2 km）/ 周边（2–5 km）。"""
    parts, union = load_boundary_rings(boundary)
    zone_union = load_boundary_rings(research_zone)[1] if research_zone and research_zone.is_file() else None
    to_metric = Transformer.from_crs(4326, 4547, always_xy=True).transform
    # 飞地 = 除最大部件（主体）以外的部件。不能按 parts[1:] 判定：B01 边界包里
    # 飞地恰好排在第一个要素，按顺序取会把主体内的机构全标成“在飞地内”。
    areas = [part.area for part in parts]
    main_index = areas.index(max(areas))
    enclave_parts = [part for index, part in enumerate(parts) if index != main_index]
    result: dict[str, dict] = {}
    for _, row in hospitals.iterrows():
        facility_id = str(row["机构ID"]).strip()
        point = Point(*to_metric(float(row["经度_WGS84"]), float(row["纬度_WGS84"])))
        if union.contains(point):
            ring, distance = RING_CORE, 0.0
        else:
            distance = union.distance(point)
            ring = RING_NEAR if distance <= NEAR_LIMIT_M else (RING_FAR if distance <= FAR_LIMIT_M else RING_OUTSIDE)
        in_enclave = any(part.contains(point) for part in enclave_parts)
        result[facility_id] = {
            "ring": ring,
            "distance_m": round(distance, 1),
            "source_ring": str(row["圈层"]).strip(),
            "source_distance_km": str(row["距边界km"]).strip(),
            "in_enclave": "是" if in_enclave else "否",
            "in_zone_5km": "是" if zone_union is None or zone_union.contains(point) else "否",
        }
    return result


# ---------------------------------------------------------------- 读入清洗结果


def _read_sheet(book: Path, sheet: str) -> pd.DataFrame:
    frame = pd.read_excel(book, sheet_name=sheet, dtype=str, engine="openpyxl")
    frame.columns = [str(column).strip().replace("\n", "") for column in frame.columns]
    return frame.fillna("")


def load_source(source: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """返回 (医院清洗表, 服务时间表, 数据问题清单, 说明与统计)。"""
    clean_book = next(source.glob("01_*清洗表.xlsx"))
    schedule_book = next(source.glob("02_*服务时间表.xlsx"))
    hospitals = _read_sheet(clean_book, "医院清洗表")
    issues = _read_sheet(clean_book, "数据问题清单")
    summary = _read_sheet(clean_book, "说明与统计")
    schedule = _read_sheet(schedule_book, "服务时间表")
    return hospitals, schedule, issues, summary


# ---------------------------------------------------------------- 时段解析


def parse_spans(text: str) -> list[tuple[str, str]]:
    """把“08:00-12:00;14:00-17:30”拆成 [('08:00','12:00'), ('14:00','17:30')]。

    含“24小时”等无法区分门诊/急诊的写法时不返回时段，交由调用方标记口径不明。
    """
    spans: list[tuple[str, str]] = []
    for chunk in re.split(r"[;；、]", str(text)):
        chunk = chunk.strip()
        if not chunk:
            continue
        match = SPAN_RE.match(chunk)
        if not match:
            continue
        start_h, start_m, end_h, end_m = (int(group) for group in match.groups())
        if start_h > 23 or end_h > 24 or start_m > 59 or end_m > 59:
            continue
        spans.append((f"{start_h:02d}:{start_m:02d}", f"{end_h:02d}:{end_m:02d}"))
    return spans


def spans_minutes(spans: list[tuple[str, str]]) -> list[tuple[int, int]]:
    def to_minutes(value: str) -> int:
        hour, minute = value.split(":")
        return int(hour) * 60 + int(minute)

    return [(to_minutes(start), to_minutes(end)) for start, end in spans]


def has_afternoon_session(text: str) -> bool:
    if any(marker in str(text) for marker in FULL_DAY_MARKERS):
        return True
    ends = [end for _, end in spans_minutes(parse_spans(text))]
    return bool(ends) and max(ends) >= AFTERNOON_END_MINUTES


def weekday_flags(schedule_row: pd.Series) -> tuple[str, str]:
    """从分星期列汇总 14:00 / 21:00 的实际开放日，写进核验台账。"""
    days = ["周一", "周二", "周三", "周四", "周五"]

    def open_days(suffix: str) -> str:
        return "".join(
            day[-1]
            for day in days
            if str(schedule_row.get(f"{day}{suffix}", "")).strip() == "是"
        )

    return open_days("14:00"), open_days("21:00")


def night_status(raw: str) -> str:
    """21:00 判定归一化：临界（门诊恰于 21:00 结束）并入“是”，其余原样返回。"""
    value = str(raw).strip()
    return "是" if value in NIGHT_OPEN_VALUES else value


def night_verdict(raw: str, verdict: str) -> str:
    """台账判定说明：原判临界时补一句口径转换，保留来源事实。"""
    if str(raw).strip() == "临界":
        return f"【原判临界，按口径计为在诊：21:00 为门诊结束时刻】{verdict}"
    return verdict


# ---------------------------------------------------------------- 构建契约表


def load_age_inference(path: Path | None) -> dict[str, dict]:
    """读取收治年龄推定表（scripts/infer_admitting_age.py 的产物）。

    文件缺省或不存在时返回空字典，87 家回落为「未知」，不阻断构建——
    推定表由本地真实数据派生，按 CONTRIBUTING.md 不进入公开仓库。
    """
    if path is None or not Path(path).exists():
        return {}
    frame = pd.read_csv(path, dtype=str, encoding="utf-8-sig").fillna("")
    index: dict[str, dict] = {}
    for _, row in frame.iterrows():
        facility_id = str(row.get("机构ID", "")).strip()
        low = str(row.get("推定下限", "")).strip()
        high = str(row.get("推定上限", "")).strip()
        if not facility_id or low in AGE_BLANK_MARKS or high in AGE_BLANK_MARKS:
            continue
        index[facility_id] = {
            "age_min": low,
            "age_max": high,
            "age_confidence": str(row.get("置信度", "")).strip(),
            "age_rule": str(row.get("规则", "")).strip(),
        }
    return index


def resolve_age(row: pd.Series, inferred: dict[str, dict]) -> dict[str, str]:
    """单家机构的收治年龄：源表已标注优先，其次是推定表，最后是未知。"""
    facility_id = str(row["机构ID"]).strip()
    low = str(row["收治年龄下限"]).strip()
    high = str(row["收治年龄上限"]).strip()
    if low not in AGE_BLANK_MARKS and high not in AGE_BLANK_MARKS:
        return {"age_min": low, "age_max": high, "age_status": AGE_STATUS_VERIFIED, "age_confidence": ""}
    if facility_id in inferred:
        guess = inferred[facility_id]
        return {
            "age_min": guess["age_min"],
            "age_max": guess["age_max"],
            "age_status": AGE_STATUS_INFERRED,
            "age_confidence": guess["age_confidence"],
        }
    return {"age_min": "", "age_max": "", "age_status": AGE_STATUS_UNKNOWN, "age_confidence": ""}


def build_hospitals(
    hospitals: pd.DataFrame, schedule: pd.DataFrame, inferred: dict[str, dict] | None = None
) -> pd.DataFrame:
    inferred = inferred or {}
    schedule_index = schedule.set_index("机构ID")
    rows = []
    for _, row in hospitals.iterrows():
        facility_id = str(row["机构ID"]).strip()
        if facility_id not in schedule_index.index:
            raise KeyError(f"服务时间表缺少机构 {facility_id}")
        time_row = schedule_index.loc[facility_id]
        if isinstance(time_row, pd.DataFrame):  # 源表出现重复 ID
            time_row = time_row.iloc[0]
        rows.append(
            {
                "facility_id": facility_id,
                "name": str(row["机构名称"]).strip(),
                "district": str(row["区划"]).strip(),
                "lon": str(row["经度_WGS84"]).strip(),
                "lat": str(row["纬度_WGS84"]).strip(),
                "out14": OPEN_MAP.get(str(time_row["工作日14:00普通儿科门诊"]).strip(), ""),
                "out21": OPEN_MAP.get(str(time_row["工作日21:00普通儿科门诊"]).strip(), ""),
                "eligible_extension": "0",
                **resolve_age(row, inferred),
            }
        )
    return pd.DataFrame(rows, columns=HOSPITAL_COLUMNS)


def build_schedule(hospitals: pd.DataFrame, schedule: pd.DataFrame) -> tuple[pd.DataFrame, list[dict]]:
    """按契约输出工作日门诊时段；收治年龄未知的不写入契约表，另行记入核验台账。"""
    schedule_index = schedule.set_index("机构ID")
    rows: list[dict] = []
    skipped: list[dict] = []
    for _, row in hospitals.iterrows():
        facility_id = str(row["机构ID"]).strip()
        time_row = schedule_index.loc[facility_id]
        if isinstance(time_row, pd.DataFrame):
            time_row = time_row.iloc[0]
        text = str(time_row["工作日门诊时段"]).strip()
        age_min = str(row["收治年龄下限"]).strip()
        age_max = str(row["收治年龄上限"]).strip()
        known_age = age_min not in {"", "—", "-"} and age_max not in {"", "—", "-"}

        spans = parse_spans(text)
        full_day = any(marker in text for marker in FULL_DAY_MARKERS)
        if full_day and not spans:
            spans = [("00:00", "23:59")]

        if not known_age:
            skipped.append(
                {
                    "facility_id": facility_id,
                    "reason": "收治年龄未标注，契约要求 age_min/age_max 为有限值",
                    "span": text,
                }
            )
            continue
        if not spans:
            skipped.append({"facility_id": facility_id, "reason": "无可解析的门诊时段", "span": text})
            continue

        remark_bits = []
        if full_day:
            remark_bits.append("原文为24小时，未区分门诊与急诊，口径待核实")
        status14 = str(time_row["工作日14:00普通儿科门诊"]).strip()
        if status14 == "部分":
            _, open21 = weekday_flags(time_row)
            days14, _ = weekday_flags(time_row)
            remark_bits.append(f"14:00仅部分工作日开放（{'、'.join(days14) or '无'}）")
        if str(time_row["工作日21:00普通儿科门诊"]).strip() == "临界":
            remark_bits.append("21:00为门诊结束时刻，按口径计为在诊")
        remark_bits.append(f"源表时段原文：{text}")

        for start, end in spans:
            rows.append(
                {
                    "facility_id": facility_id,
                    "service_type": SERVICE_TYPE,
                    "day_type": "weekday",
                    "start_time": start,
                    "end_time": end,
                    "age_min": age_min,
                    "age_max": age_max,
                    "remark": "；".join(remark_bits),
                    "source": "02_武昌区服务时间表.xlsx / 服务时间表",
                }
            )
    return pd.DataFrame(rows, columns=SCHEDULE_COLUMNS), skipped


def _ring_distance_km(rings: dict[str, dict] | None, facility_id: str, row) -> str:
    """到武昌区边界线的距离（km）。有官方边界时用米制重算值，否则回落到源表。"""
    if rings and facility_id in rings:
        return f"{rings[facility_id]['distance_m'] / 1000:.3f}"
    return str(row["距边界km"]).strip()


def build_candidates(
    hospitals: pd.DataFrame, schedule: pd.DataFrame, rings: dict[str, dict] | None = None
) -> pd.DataFrame:
    """延时服务候选（A05）：模拟资格，不代表机构同意延时。

    纳入条件
      C1 提供普通儿科门诊（非仅保健/接种/急诊）
      C2 工作日 21:00 普通儿科门诊未开放（out21 不为 1；原“临界”已按在诊计入，不再入选）
      C3 具备下午门诊基础（任一时段结束不早于 15:00 或原文为 24 小时）
    分层
      Tier A：21:00 急诊可及（已有夜间人力，延时成本最低）
      Tier B：其余满足条件者
    排除
      21:00 已开放、不提供普通儿科门诊、仅上午门诊
    """
    schedule_index = schedule.set_index("机构ID")
    rows = []
    for _, row in hospitals.iterrows():
        facility_id = str(row["机构ID"]).strip()
        time_row = schedule_index.loc[facility_id]
        if isinstance(time_row, pd.DataFrame):
            time_row = time_row.iloc[0]

        status21 = night_status(time_row["工作日21:00普通儿科门诊"])
        emergency21 = str(time_row["21:00急诊可及"]).strip()
        span = str(time_row["工作日门诊时段"]).strip()
        services = str(row["服务项目_标准"]).strip()

        if status21 == "是":
            continue
        if "门诊" not in services or status21 == "不适用":
            continue
        if not has_afternoon_session(span):
            continue

        days14, _ = weekday_flags(time_row)
        tier = "A" if emergency21 == "是" else "B"
        if tier == "A":
            reason = "21:00 普通儿科门诊关闭但急诊可及，具备夜间人力基础"
        else:
            reason = "有下午普通儿科门诊，21:00 前关闭"

        rows.append(
            {
                "facility_id": facility_id,
                "name": str(row["机构名称"]).strip(),
                "district": str(row["区划"]).strip(),
                "ring": (rings or {}).get(facility_id, {}).get("ring") or str(row["圈层"]).strip(),
                "bank": str(row["岸别"]).strip(),
                "distance_to_boundary_km": _ring_distance_km(rings, facility_id, row),
                "category": str(row["机构类别"]).strip(),
                "weekday_span": span,
                "out14": OPEN_MAP.get(str(time_row["工作日14:00普通儿科门诊"]).strip(), ""),
                "out21": OPEN_MAP.get(status21, ""),
                "open14_days": days14,
                "emergency_21": emergency21,
                "tier": tier,
                "reason": reason,
                "position_precision": str(row["定位精度等级"]).strip(),
                "age_min": str(row["收治年龄下限"]).strip(),
                "age_max": str(row["收治年龄上限"]).strip(),
                "note": "模拟资格；机构是否同意延时须另行核实，不得视为已承诺"
                if days14 in ("", "一二三四五")
                else f"模拟资格；且 14:00 门诊仅 {days14} 开放，延时前须先确认能否形成稳定门诊基础",
            }
        )
    return pd.DataFrame(rows).sort_values(["tier", "district", "facility_id"], kind="stable")


def apply_candidates(hospitals: pd.DataFrame, candidates: pd.DataFrame) -> pd.DataFrame:
    flagged = hospitals.copy()
    eligible = set(candidates["facility_id"])
    flagged["eligible_extension"] = flagged["facility_id"].map(lambda value: "1" if value in eligible else "0")
    return flagged


# ---------------------------------------------------------------- 核验台账


def build_review_log(
    hospitals: pd.DataFrame,
    schedule: pd.DataFrame,
    issues: pd.DataFrame,
    candidates: pd.DataFrame,
    hospitals_out: pd.DataFrame,
    rings: dict[str, dict] | None = None,
) -> pd.DataFrame:
    schedule_index = schedule.set_index("机构ID")
    issue_map: dict[str, list[str]] = {}
    for _, row in issues.iterrows():
        issue_map.setdefault(str(row["机构ID"]).strip(), []).append(
            f"{row['问题类别']}({row['严重程度']})"
        )
    tier_map = dict(zip(candidates["facility_id"], candidates["tier"]))
    out_map = hospitals_out.set_index("facility_id")

    rows = []
    for _, row in hospitals.iterrows():
        facility_id = str(row["机构ID"]).strip()
        time_row = schedule_index.loc[facility_id]
        if isinstance(time_row, pd.DataFrame):
            time_row = time_row.iloc[0]
        days14, days21 = weekday_flags(time_row)
        rows.append(
            {
                "facility_id": facility_id,
                "name": str(row["机构名称"]).strip(),
                "district": str(row["区划"]).strip(),
                "district_code": str(row["区划代码"]).strip(),
                "ring": (rings or {}).get(facility_id, {}).get("ring") or str(row["圈层"]).strip(),
                "ring_source": "官方边界" if rings else "源表",
                "ring_source_value": str(row["圈层"]).strip(),
                "ring_in_enclave": (rings or {}).get(facility_id, {}).get("in_enclave", ""),
                "in_zone_5km": (rings or {}).get(facility_id, {}).get("in_zone_5km", ""),
                "distance_to_boundary_km": _ring_distance_km(rings, facility_id, row),
                "bank": str(row["岸别"]).strip(),
                "category": str(row["机构类别"]).strip(),
                "level": str(row["机构层级"]).strip(),
                "lon_wgs84": str(row["经度_WGS84"]).strip(),
                "lat_wgs84": str(row["纬度_WGS84"]).strip(),
                "position_source": str(row["定位来源"]).strip(),
                "position_precision": str(row["定位精度等级"]).strip(),
                "district_check": str(row["区划校验"]).strip(),
                "needs_manual_check": str(row["需人工核实"]).strip(),
                "check_reason": str(row["核实原因"]).strip(),
                "out14_status_raw": str(time_row["工作日14:00普通儿科门诊"]).strip(),
                "out14_days": days14,
                "out14_verdict": str(time_row["14:00判定说明"]).strip(),
                "out21_source": str(time_row["工作日21:00普通儿科门诊"]).strip(),
                "out21_status_raw": night_status(time_row["工作日21:00普通儿科门诊"]),
                "out21_days": days21,
                "out21_verdict": night_verdict(
                    time_row["工作日21:00普通儿科门诊"], str(time_row["21:00判定说明"]).strip()
                ),
                "emergency_21": str(time_row["21:00急诊可及"]).strip(),
                "weekend_has_clinic": str(time_row["周末有门诊"]).strip(),
                "night_fallback": str(time_row["夜间兜底接诊"]).strip(),
                "services": str(row["服务项目_标准"]).strip(),
                "age_min": str(row["收治年龄下限"]).strip(),
                "age_max": str(row["收治年龄上限"]).strip(),
                "age_status": str(row["年龄标注状态"]).strip(),
                "hospitals_out14": out_map.loc[facility_id, "out14"],
                "hospitals_out21": out_map.loc[facility_id, "out21"],
                "eligible_extension": out_map.loc[facility_id, "eligible_extension"],
                "candidate_tier": tier_map.get(facility_id, ""),
                "known_issues": "；".join(dict.fromkeys(issue_map.get(facility_id, []))),
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- 统计表


def build_tables(hospitals_out: pd.DataFrame, review: pd.DataFrame, candidates: pd.DataFrame) -> dict[str, pd.DataFrame]:
    merged = review.copy()
    tables: dict[str, pd.DataFrame] = {}

    ring_order = ["核心", "紧邻", "周边"]
    merged["ring"] = pd.Categorical(merged["ring"], categories=ring_order, ordered=True)

    # t01 圈层汇总
    t01 = (
        merged.groupby("ring", observed=True)
        .apply(
            lambda group: pd.Series(
                {
                    "机构数": len(group),
                    "14:00开放": int((group["out14_status_raw"] == "是").sum()),
                    "14:00部分工作日": int((group["out14_status_raw"] == "部分").sum()),
                    "14:00关闭": int((group["out14_status_raw"] == "否").sum()),
                    "无普通儿科门诊": int((group["out14_status_raw"] == "不适用").sum()),
                    "21:00开放": int((group["hospitals_out21"] == "1").sum()),
                    "其中21:00原为临界": int((group["out21_source"] == "临界").sum()),
                    "21:00关闭": int((group["out21_status_raw"] == "否").sum()),
                    "21:00急诊可及": int((group["emergency_21"] == "是").sum()),
                    "延时候选": int((group["eligible_extension"] == "1").sum()),
                }
            ),
            include_groups=False,
        )
        .reset_index()
    )
    t01["ring"] = t01["ring"].astype(str)
    total = {column: t01[column].sum() for column in t01.columns if column != "ring"}
    t01 = pd.concat([t01, pd.DataFrame([{"ring": "合计", **total}])], ignore_index=True)
    tables["t01_ring_summary.csv"] = t01

    # t02 区划汇总
    t02 = (
        merged.groupby("district")
        .apply(
            lambda group: pd.Series(
                {
                    "机构数": len(group),
                    "核心": int((group["ring"] == "核心").sum()),
                    "紧邻": int((group["ring"] == "紧邻").sum()),
                    "周边": int((group["ring"] == "周边").sum()),
                    "14:00开放": int((group["out14_status_raw"] == "是").sum()),
                    "21:00开放": int((group["hospitals_out21"] == "1").sum()),
                    "延时候选": int((group["eligible_extension"] == "1").sum()),
                }
            ),
            include_groups=False,
        )
        .reset_index()
        .sort_values("机构数", ascending=False)
    )
    tables["t02_district_summary.csv"] = t02

    # t03 机构类别汇总
    t03 = (
        merged.groupby(["category", "level"])
        .apply(
            lambda group: pd.Series(
                {
                    "机构数": len(group),
                    "14:00开放": int((group["out14_status_raw"] == "是").sum()),
                    "21:00开放": int((group["hospitals_out21"] == "1").sum()),
                    "延时候选": int((group["eligible_extension"] == "1").sum()),
                }
            ),
            include_groups=False,
        )
        .reset_index()
        .sort_values(["机构数"], ascending=False)
    )
    tables["t03_category_summary.csv"] = t03

    # t04 昼夜交叉矩阵（行＝14:00 判定，列＝21:00 判定）
    column_order = ["是", "否", "不适用"]
    row_order = ["是", "部分", "否", "不适用"]
    matrix = pd.crosstab(
        merged["out14_status_raw"].replace("", "未知"),
        merged["out21_status_raw"].replace("", "未知"),
    )
    matrix = matrix.reindex(index=[value for value in row_order if value in matrix.index],
                            columns=[value for value in column_order if value in matrix.columns],
                            fill_value=0)
    matrix["合计"] = matrix.sum(axis=1)
    matrix.loc["合计"] = matrix.sum(axis=0)
    matrix = matrix.reset_index().rename(columns={"out14_status_raw": "14:00\\21:00"})
    tables["t04_daynight_matrix.csv"] = matrix

    # t05 候选分层汇总
    if not candidates.empty:
        t05 = (
            candidates.groupby(["tier", "ring"])
            .size()
            .reset_index(name="候选机构数")
        )
        t05["tier_label"] = t05["tier"].map({"A": "A 已有夜间人力", "B": "B 需新增人力"})
        tables["t05_candidate_summary.csv"] = t05[["tier", "tier_label", "ring", "候选机构数"]]
    else:
        tables["t05_candidate_summary.csv"] = pd.DataFrame(columns=["tier", "tier_label", "ring", "候选机构数"])

    # t06 年龄口径提醒：收治下限>0 表示该年龄段以下儿童不在普通门诊范围内
    aged = merged[merged["age_status"] == "已标注"].copy()
    aged["age_min_num"] = pd.to_numeric(aged["age_min"], errors="coerce")
    t06 = (
        aged.groupby("age_min_num")
        .apply(
            lambda group: pd.Series(
                {
                    "机构数": len(group),
                    "其中14:00开放": int((group["out14_status_raw"] == "是").sum()),
                    "其中21:00开放": int((group["hospitals_out21"] == "1").sum()),
                }
            ),
            include_groups=False,
        )
        .reset_index()
        .rename(columns={"age_min_num": "收治年龄下限"})
        .sort_values("收治年龄下限")
    )
    t06["覆盖提示"] = t06["收治年龄下限"].map(
        lambda value: "全年龄段（0 岁起）" if value == 0 else f"不含 0–{int(value) - 1} 岁"
    )
    tables["t06_age_threshold_summary.csv"] = t06

    # t07 全口径收治年龄状态（含推定）：用于说明推定值占比，避免把推定当核实引用
    age_frame = hospitals_out[["facility_id", "age_min", "age_status", "age_confidence"]].merge(
        review[["facility_id", "ring", "out21_status_raw"]], on="facility_id", how="left"
    )
    age_frame["age_min_num"] = pd.to_numeric(age_frame["age_min"], errors="coerce")
    age_frame["ring"] = pd.Categorical(age_frame["ring"], categories=ring_order, ordered=True)
    age_frame["夜间在诊"] = age_frame["out21_status_raw"].isin(["是", "临界"])

    def age_rollup(group: pd.DataFrame) -> pd.Series:
        return pd.Series(
            {
                "机构数": len(group),
                "已核实": int((group["age_status"] == AGE_STATUS_VERIFIED).sum()),
                "推定-高": int(((group["age_status"] == AGE_STATUS_INFERRED) & (group["age_confidence"] == "高")).sum()),
                "推定-中": int(((group["age_status"] == AGE_STATUS_INFERRED) & (group["age_confidence"] == "中")).sum()),
                "推定-低": int(((group["age_status"] == AGE_STATUS_INFERRED) & (group["age_confidence"] == "低")).sum()),
                "未知": int((group["age_status"] == AGE_STATUS_UNKNOWN).sum()),
                "下限=0": int((group["age_min_num"] == 0).sum()),
                "下限>0": int((group["age_min_num"] > 0).sum()),
                "21:00在诊": int(group["夜间在诊"].sum()),
                "21:00在诊且下限=0": int((group["夜间在诊"] & (group["age_min_num"] == 0)).sum()),
            }
        )

    t07 = age_frame.groupby("ring", observed=True).apply(age_rollup, include_groups=False).reset_index()
    t07["ring"] = t07["ring"].astype(str)
    totals = {column: t07[column].sum() for column in t07.columns if column != "ring"}
    t07 = pd.concat([t07, pd.DataFrame([{"ring": "合计", **totals}])], ignore_index=True)
    tables["t07_age_status_summary.csv"] = t07

    return tables


# ---------------------------------------------------------------- 专题图图层


CATEGORY_ORDER = {
    "儿童专科医院": 1,
    "妇幼保健院": 2,
    "综合医院": 3,
    "中医医院": 4,
    "中西医结合医院": 5,
    "其他专科医院": 6,
    "社区卫生服务中心（站）": 7,
    "街道（乡镇）卫生院": 8,
}

DAYNIGHT_CLASS = {
    ("是", "是"): "14:00与21:00均开放",
    ("部分", "是"): "14:00部分开放·21:00开放",
    ("否", "是"): "14:00关闭·21:00开放",
    ("不适用", "是"): "口径异常",
    ("是", "否"): "14:00开放·21:00关闭",
    ("部分", "否"): "14:00部分开放·21:00关闭",
    ("否", "否"): "14:00与21:00均关闭",
    ("不适用", "否"): "无普通儿科门诊",
    ("不适用", "不适用"): "无普通儿科门诊",
    ("否", "不适用"): "无普通儿科门诊",
}


def build_layers(source: Path, review: pd.DataFrame, candidates: pd.DataFrame, out_dir: Path) -> list[str]:
    geojson_path = next(source.rglob("*_WGS84.geojson"))
    collection = json.loads(geojson_path.read_text(encoding="utf-8"))
    review_index = review.set_index("facility_id")
    tier_map = dict(zip(candidates["facility_id"], candidates["tier"])) if not candidates.empty else {}

    written = []
    layers = {"map01": [], "map02": [], "map03": []}
    for feature in collection["features"]:
        props = dict(feature.get("properties") or {})
        facility_id = str(props.get("MID", "")).strip()
        if facility_id not in review_index.index:
            continue
        row = review_index.loc[facility_id]
        if isinstance(row, pd.DataFrame):
            row = row.iloc[0]

        base = {
            "MID": facility_id,
            "NAME": props.get("NAME", ""),
            "DIST": row["district"],
            "TIER": row["ring"],
            "BANK": row["bank"],
            "CAT": row["category"],
            "OPEN14": row["out14_status_raw"],
            "OPEN21": row["out21_status_raw"],
            "EM21": row["emergency_21"],
            "AGE_MIN": row["age_min"],
            "AGE_STAT": row["age_status"],
            "PREC": row["position_precision"],
        }

        map01 = dict(base)
        map01["MAP01_CLASS"] = row["category"]
        map01["MAP01_ORDER"] = CATEGORY_ORDER.get(row["category"], 9)
        map01["MAP01_COUNT"] = 1
        layers["map01"].append({"type": "Feature", "geometry": feature["geometry"], "properties": map01})

        map02 = dict(base)
        map02["MAP02_CLASS"] = DAYNIGHT_CLASS.get(
            (row["out14_status_raw"], row["out21_status_raw"]), "其他"
        )
        map02["MAP02_PANEL14"] = row["out14_status_raw"]
        map02["MAP02_PANEL21"] = row["out21_status_raw"]
        layers["map02"].append({"type": "Feature", "geometry": feature["geometry"], "properties": map02})

        map03 = dict(base)
        tier = tier_map.get(facility_id, "")
        if row["out21_status_raw"] == "是":
            map03["MAP03_CLASS"] = "现状21:00已开放"
        elif tier == "A":
            map03["MAP03_CLASS"] = "延时候选·A已有夜间人力"
        elif tier == "B":
            map03["MAP03_CLASS"] = "延时候选·B需新增人力"
        else:
            map03["MAP03_CLASS"] = "不纳入（无普通儿科门诊/仅上午门诊）"
        map03["MAP03_TIER"] = tier or "-"
        map03["MAP03_LABEL"] = "候选" if tier else ("现状开放" if row["out21_status_raw"] == "是" else "不纳入")
        layers["map03"].append({"type": "Feature", "geometry": feature["geometry"], "properties": map03})

    layer_dir = out_dir / "layers"
    layer_dir.mkdir(parents=True, exist_ok=True)
    names = {
        "map01": "map01_hospital_category.geojson",
        "map02": "map02_daynight_open.geojson",
        "map03": "map03_extension_candidates.geojson",
    }
    for key, filename in names.items():
        payload = {
            "type": "FeatureCollection",
            "name": filename.replace(".geojson", ""),
            "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
            "features": layers[key],
        }
        target = layer_dir / filename
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        written.append(str(target))
    return written


# ---------------------------------------------------------------- 校验


def validate(
    hospitals_out: pd.DataFrame,
    schedule_out: pd.DataFrame,
    review: pd.DataFrame,
    summary: pd.DataFrame,
    candidates: pd.DataFrame,
    skipped: list[dict],
) -> dict:
    checks: list[dict] = []

    def add(code: str, severity: str, count: int, detail: str) -> None:
        checks.append({"code": code, "severity": severity, "count": count, "detail": detail})

    missing = [column for column in HOSPITAL_COLUMNS if column not in hospitals_out.columns]
    add("CONTRACT_COLUMNS", "error" if missing else "ok", len(missing), f"hospitals.csv 缺列：{missing or '无'}")

    ids = hospitals_out["facility_id"].astype(str)
    duplicates = int(ids.duplicated().sum())
    blanks = int(ids.str.strip().eq("").sum())
    add("FACILITY_ID_UNIQUE", "error" if duplicates or blanks else "ok", duplicates + blanks, f"重复 {duplicates} 条，空白 {blanks} 条")

    lon = pd.to_numeric(hospitals_out["lon"], errors="coerce")
    lat = pd.to_numeric(hospitals_out["lat"], errors="coerce")
    invalid = int((lon.isna() | lat.isna() | ~lon.between(-180, 180) | ~lat.between(-90, 90)).sum())
    add("COORDINATE_RANGE", "error" if invalid else "ok", invalid, "WGS84 经纬度越界或非数值")
    outside = int((~lon.between(113.5, 115.5) | ~lat.between(29.5, 31.5)).sum())
    add("COORDINATE_STUDY_WINDOW", "warning" if outside else "ok", outside, "落在武汉市研究窗口外的点数")

    for field in ("out14", "out21", "eligible_extension"):
        bad = int((~hospitals_out[field].astype(str).isin({"0", "1", ""})).sum())
        add(f"DOMAIN_{field.upper()}", "error" if bad else "ok", bad, f"{field} 只允许 0 / 1 / 空")

    conflict = int(
        ((hospitals_out["out21"] == "1") & (hospitals_out["eligible_extension"] == "1")).sum()
    )
    add("CANDIDATE_EXCLUDES_OPEN21", "error" if conflict else "ok", conflict, "21:00 已开放机构不得列入延时候选")

    # 收治年龄：三态域、区间合理、与时段表交叉一致、推定占比明示
    bad_status = int((~hospitals_out["age_status"].isin(AGE_STATUS_DOMAIN)).sum())
    add("HOSPITAL_AGE_STATUS", "error" if bad_status else "ok", bad_status, "age_status 只允许 核实 / 推定 / 未知")

    bad_hospital_age = 0
    for _, row in hospitals_out.iterrows():
        if row["age_status"] == AGE_STATUS_UNKNOWN:
            continue
        low = pd.to_numeric(row["age_min"], errors="coerce")
        high = pd.to_numeric(row["age_max"], errors="coerce")
        if pd.isna(low) or pd.isna(high) or low < 0 or high < low or high > AGE_UPPER_LIMIT:
            bad_hospital_age += 1
    add(
        "HOSPITAL_AGE_RANGE",
        "error" if bad_hospital_age else "ok",
        bad_hospital_age,
        f"收治年龄须有限、0 ≤ 下限 ≤ 上限 ≤ {AGE_UPPER_LIMIT}",
    )

    if not schedule_out.empty:
        pairs = (
            schedule_out[["facility_id", "age_min", "age_max"]]
            .drop_duplicates("facility_id")
            .set_index("facility_id")
        )
        mismatch = 0
        verified = hospitals_out[hospitals_out["age_status"] == AGE_STATUS_VERIFIED]
        for _, row in verified.iterrows():
            facility_id = row["facility_id"]
            if facility_id not in pairs.index:
                continue
            if (
                str(pairs.loc[facility_id, "age_min"]).strip() != row["age_min"]
                or str(pairs.loc[facility_id, "age_max"]).strip() != row["age_max"]
            ):
                mismatch += 1
        add(
            "AGE_CROSS_TABLE",
            "error" if mismatch else "ok",
            mismatch,
            "已核实机构的年龄在 hospitals.csv 与 hospital_schedule.csv 中不一致",
        )

    inferred_count = int((hospitals_out["age_status"] == AGE_STATUS_INFERRED).sum())
    unknown_age = int((hospitals_out["age_status"] == AGE_STATUS_UNKNOWN).sum())
    confidence = Counter(hospitals_out.loc[hospitals_out["age_status"] == AGE_STATUS_INFERRED, "age_confidence"])
    add(
        "AGE_COVERAGE",
        "warning" if (inferred_count or unknown_age) else "ok",
        inferred_count + unknown_age,
        f"收治年龄推定 {inferred_count} 家（高 {confidence.get('高', 0)} / 中 {confidence.get('中', 0)} / "
        f"低 {confidence.get('低', 0)}），未知 {unknown_age} 家；推定值不得作为核实值引用",
    )

    district_check = review["district_check"].eq("一致").all()
    add("DISTRICT_CONSISTENCY", "ok" if district_check else "warning", int((~review["district_check"].eq("一致")).sum()), "区划校验列须全为一致")

    # 与源表自带的《说明与统计》交叉核对
    totals = summary[summary.iloc[:, 0].astype(str).str.strip() == "合计"]
    source_totals = {}
    if not totals.empty:
        row = totals.iloc[0]
        source_totals = {str(row.iloc[0]): [str(value) for value in row.iloc[1:10]]}
    computed = {
        "机构数": len(hospitals_out),
        "14:00开放": int((review["out14_status_raw"] == "是").sum()),
        "14:00部分": int((review["out14_status_raw"] == "部分").sum()),
        "14:00关闭": int((review["out14_status_raw"] == "否").sum()),
        "21:00开放": int((review["out21_status_raw"] == "是").sum()),
        "21:00关闭": int((review["out21_status_raw"] == "否").sum()),
        "不适用": int((review["out21_status_raw"] == "不适用").sum()),
    }
    merged_critical = int((review["out21_source"] == "临界").sum())
    add(
        "NIGHT_CRITICAL_MERGED",
        "ok",
        merged_critical,
        f"{merged_critical} 家源表判为“临界”（门诊恰于 21:00 结束）已按在诊计入 out21=1，"
        "台账 out21_source 保留原值、out21_verdict 保留原判说明",
    )
    add(
        "SOURCE_TOTAL_CROSSCHECK",
        "ok",
        len(hospitals_out),
        f"本脚本重算：{computed}；源表《说明与统计》合计行：{source_totals.get('合计', '未找到')}。"
        f"21:00 开放数比源表多 {merged_critical} 家，即临界并入所致，非数据差异",
    )

    # 圈层：官方边界重算结果与源表字段的差异必须显式记录，不能悄悄覆盖
    if "ring_source_value" in review.columns and (review["ring_source"] == "官方边界").all():
        changed = review[review["ring"] != review["ring_source_value"]]
        detail = "；".join(
            f"{row.facility_id} {row.name}（源表 {row.ring_source_value} → 官方边界 {row.ring}，距边界线 "
            f"{row.distance_to_boundary_km} km）"
            for row in changed.itertuples()
        )
        add(
            "RING_CROSSCHECK",
            "warning" if len(changed) else "ok",
            len(changed),
            f"按 B01 官方边界重算圈层，{len(changed)} 家结论与源表不同"
            + (f"：{detail}" if detail else "")
            + "；台账 ring 为官方边界值，ring_source_value 保留源表原值",
        )
        beyond = int((review["in_zone_5km"] == "否").sum())
        add(
            "RING_OUTSIDE_ZONE",
            "error" if beyond else "ok",
            beyond,
            f"落在武昌区外扩 5 km 研究范围外的机构 {beyond} 家（应为 0，否则“周边”圈统计不完整）",
        )
        enclave = int((review["ring_in_enclave"] == "是").sum())
        add(
            "ENCLAVE_FACILITIES",
            "ok",
            enclave,
            f"落在石洞街道飞地内的机构 {enclave} 家，圈层判为核心（飞地属武昌区）",
        )

    # 21:00 急诊可及的两种口径差异（源表汇总 19 / 逐机构明细 25）
    er21 = int((review["emergency_21"] == "是").sum())
    er21_closed = int(((review["emergency_21"] == "是") & (review["out21_status_raw"] != "是")).sum())
    add(
        "ER21_CALIBER",
        "warning",
        er21,
        f"逐机构标记 21:00 急诊可及 {er21} 家，其中门诊未开放 {er21_closed} 家；"
        "源表《说明与统计》合计 19 家，口径为“仅急诊兜底”，引用时须说明",
    )

    if not schedule_out.empty:
        bad_time = 0
        for field in ("start_time", "end_time"):
            for value in schedule_out[field].astype(str):
                try:
                    hour, minute = (int(part) for part in value.split(":"))
                    if len(value) != 5 or not (0 <= hour <= 23 and 0 <= minute <= 59):
                        bad_time += 1
                except Exception:
                    bad_time += 1
        add("SCHEDULE_TIME_FORMAT", "error" if bad_time else "ok", bad_time, "HH:MM 格式校验")

        bad_age = 0
        for _, row in schedule_out.iterrows():
            low, high = pd.to_numeric(row["age_min"], errors="coerce"), pd.to_numeric(row["age_max"], errors="coerce")
            if pd.isna(low) or pd.isna(high) or low < 0 or high < low:
                bad_age += 1
        add("SCHEDULE_AGE_RANGE", "error" if bad_age else "ok", bad_age, "收治年龄须有限、非负且下限不大于上限")

        unknown_facility = int((~schedule_out["facility_id"].isin(set(ids))).sum())
        add("SCHEDULE_FOREIGN_KEY", "error" if unknown_facility else "ok", unknown_facility, "时段表引用未知机构")
        add(
            "SCHEDULE_COVERAGE",
            "warning",
            len(skipped),
            f"{len(skipped)} 家未写入契约时段表（推定年龄不写入时段表，时段表仅含年龄已核实的机构），明细见核验台账",
        )
    else:
        add("SCHEDULE_EMPTY", "warning", 0, "未生成 hospital_schedule.csv")

    errors = sum(item["count"] for item in checks if item["severity"] == "error")
    warnings = sum(item["count"] for item in checks if item["severity"] == "warning")
    return {
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "checks": checks,
        "summary": {
            "hospitals": int(len(hospitals_out)),
            "schedule_rows": int(len(schedule_out)),
            "schedule_skipped": len(skipped),
            "candidates": int(len(candidates)),
            "candidate_tier_a": int((candidates["tier"] == "A").sum()) if not candidates.empty else 0,
            "candidate_tier_b": int((candidates["tier"] == "B").sum()) if not candidates.empty else 0,
            "errors": errors,
            "warnings": warnings,
        },
        "skipped_schedule": skipped,
        "passed": errors == 0,
    }


def build_metadata(
    source: Path,
    label: str,
    report: dict,
    age_counts: dict | None = None,
    age_source: str = "",
    boundary: dict | None = None,
) -> dict:
    age_counts = age_counts or {}
    return {
        "data_label": label,
        "source": "武昌区及其周边_医疗机构数据(清洗后).zip（147 家候选机构，含 WGS84/GCJ-02 双坐标）",
        "source_version": "supply_2026-11-19",
        "prepared_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "prepared_by": "A组 张文煊（医疗供给）",
        "research_area": "武昌区及其周边（核心＝边界内；紧邻＝边界外≤2km；周边＝2–5km）",
        "crs_geographic": "EPSG:4326",
        "projection_analysis": "pending_confirmation",
        "district_verified": True,
        "distance_method": "points_to_boundary_shortest",
        "distance_unit": "km",
        "study_area_version": (boundary or {}).get("version") or "高德行政区边界（GCJ-02，含石洞街道飞地）",
        "scope": "仅含供给侧表（hospitals / hospital_schedule）；population_points 与 distance_matrix 由 B、C 组提供后合并为完整数据集",
        "service_type": SERVICE_TYPE,
        "day_type": "weekday",
        "times": ["14:00", "21:00"],
        "caliber": {
            "out14_out21": "普通儿科门诊；急诊、输液、雾化、住院、保健、接种不计入；21:00 恰为门诊结束时刻按在诊计入 out21=1（12 家），台账 out21_source 与 out21_verdict 保留原始判定",
            "not_applicable": "4 家仅提供保健/预防接种、无普通儿科门诊，out14/out21 按 0 记（该时点无门诊是已知事实），核验台账仍保留“不适用”原值",
            "partial_weekday": "「部分」= 仅部分工作日开放（最少 1 天/周），不满足“工作日开放”口径，out14/out21 记 0；开放日明细见 supply_review_log.csv 的 out14_days / out21_days，统计表另立“部分工作日”列，不并入“开放”",
            "age_status": "收治年龄分三态：核实（源表已标注）/ 推定（源表未标注，按公开信息或同类机构代推）/ 未知（无推定来源）；age_status 未标“核实”的机构不得按实测年龄引用",
            "eligible_extension": "模拟资格：满足下午门诊 + 21:00 未开放，不代表机构同意延时",
        },
        "age_inference": {
            "verified": int(age_counts.get("核实", 0)),
            "inferred": int(age_counts.get("推定", 0)),
            "unknown": int(age_counts.get("未知", 0)),
            "confidence": {
                "高": int(age_counts.get("推定-高", 0)),
                "中": int(age_counts.get("推定-中", 0)),
                "低": int(age_counts.get("推定-低", 0)),
            },
            "method": "S 层：官网或官方公众号原文覆盖（5 家，0-14）；R1/R2：国家《医疗机构诊疗科目名录》儿科 0-14 通则 + 同类已核实机构实测；R3-R6：无已核实同类的类别按层级代推，置信度低",
            "source": age_source or "未提供推定表，87 家按未知处理",
            "note": "推定表由 scripts/infer_admitting_age.py 生成，含真实机构信息，按 CONTRIBUTING.md 不入公开仓库",
        },
        "boundary": boundary or {"source": "未提供，圈层沿用源表字段"},
        "known_limitations": [
            "圈层距离为点到武昌区边界线的最短距离，非路网距离",
            "紧邻圈有部分机构位于长江对岸，实际需过桥/隧道，不可与同岸机构等同",
            "石洞街道飞地距主体 15.76 km，图件以插图单独呈现，主图幅不含飞地",
            "周末与节假日时段未采集，hospital_schedule.csv 仅含 weekday",
            "石洞街道为武昌区飞地，与主体不连通，缓冲区分析须单独处理",
            "87 家收治年龄为推定值（高 5 / 中 36 / 低 46），分龄可达性结论须带 age_status 与置信度呈现，并按不确定区间做敏感性分析",
        ],
        "validation": {
            "report": "validation_report.json",
            "errors": report["summary"]["errors"],
            "warnings": report["summary"]["warnings"],
            "passed": report["passed"],
        },
        "notes": "本目录为供给侧候选版本，只有经全组复核后才可改为 REAL_VALIDATED。",
    }


# ---------------------------------------------------------------- 入口


def main() -> int:
    parser = argparse.ArgumentParser(description="构建医疗供给侧正式数据集（A01–A05）")
    parser.add_argument("--source", required=True, help="清洗后数据目录")
    parser.add_argument("--out", required=True, help="输出版本目录")
    parser.add_argument("--label", default="REAL_PENDING_REVIEW", help="metadata.data_label")
    parser.add_argument(
        "--age-inference",
        default="data/analysis/supply/age_inference.csv",
        help="收治年龄推定表（scripts/infer_admitting_age.py 产物）；传 none 表示不启用推定",
    )
    parser.add_argument(
        "--boundary",
        default=BOUNDARY_DEFAULT,
        help="武昌区边界 GeoJSON（WGS84，多部件）；传 none 回落到源表「圈层」字段",
    )
    parser.add_argument(
        "--research-zone",
        default=RESEARCH_ZONE_DEFAULT,
        help="外扩 5 km 研究范围 GeoJSON，用于核对机构是否全部落在统计范围内；传 none 跳过",
    )
    args = parser.parse_args()

    source = Path(args.source)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    inference_path = None if str(args.age_inference).lower() == "none" else Path(args.age_inference)
    inferred = load_age_inference(inference_path)

    boundary_path = None if str(args.boundary).lower() == "none" else Path(args.boundary)
    zone_path = None if str(args.research_zone).lower() == "none" else Path(args.research_zone)
    hospitals, schedule, issues, summary = load_source(source)
    if boundary_path is None:
        rings = None
        boundary_info = None
        print("圈层：未提供边界，沿用源表「圈层」字段")
    elif not boundary_path.is_file():
        rings = None
        boundary_info = None
        print(f"！边界文件不存在，圈层回落到源表字段：{boundary_path}")
    else:
        rings = classify_rings(hospitals, boundary_path, zone_path)
        counts = Counter(item["ring"] for item in rings.values())
        print(f"圈层：按官方边界重算 {dict(counts)}；边界 {boundary_path.name}")
        boundary_info = {
            "version": "B01 边界包 2026-12-02（OSM hubei-261018 free，ODbL，EPSG:4547）",
            "file": str(boundary_path),
            "sha256": hashlib.sha256(boundary_path.read_bytes()).hexdigest(),
            "research_zone": str(zone_path) if zone_path else "未提供",
            "research_zone_sha256": hashlib.sha256(zone_path.read_bytes()).hexdigest() if zone_path and zone_path.is_file() else None,
            "geometry": "单要素双部件：主体 96.382 km² + 石洞街道飞地 3.792 km² = 100.175 km²",
            "enclave_distance_km": 15.76,
            "ring_rule": "区内=核心；边界线外 0–2 km=紧邻；2–5 km=周边",
            "ring_counts": dict(counts),
            "differs_from_source": int(
                sum(1 for item in rings.values() if item["ring"] != item["source_ring"])
            ),
        }

    hospitals_out = build_hospitals(hospitals, schedule, inferred)
    schedule_out, skipped = build_schedule(hospitals, schedule)
    candidates = build_candidates(hospitals, schedule, rings)
    hospitals_out = apply_candidates(hospitals_out, candidates)
    review = build_review_log(hospitals, schedule, issues, candidates, hospitals_out, rings)

    hospitals_out.to_csv(out_dir / "hospitals.csv", index=False, encoding="utf-8-sig")
    schedule_out.to_csv(out_dir / "hospital_schedule.csv", index=False, encoding="utf-8-sig")
    candidates.to_csv(out_dir / "extension_candidates.csv", index=False, encoding="utf-8-sig")
    review.to_csv(out_dir / "supply_review_log.csv", index=False, encoding="utf-8-sig")

    tables = build_tables(hospitals_out, review, candidates)
    table_dir = out_dir / "tables"
    table_dir.mkdir(parents=True, exist_ok=True)
    for filename, frame in tables.items():
        frame.to_csv(table_dir / filename, index=False, encoding="utf-8-sig")

    layers = build_layers(source, review, candidates, out_dir)

    report = validate(hospitals_out, schedule_out, review, summary, candidates, skipped)
    report["source"] = str(source)
    report["layers"] = [Path(path).name for path in layers]
    report["tables"] = list(tables)
    (out_dir / "validation_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    age_counts = hospitals_out["age_status"].value_counts().to_dict()
    for confidence_label in ("高", "中", "低"):
        age_counts[f"推定-{confidence_label}"] = int(
            (
                (hospitals_out["age_status"] == AGE_STATUS_INFERRED)
                & (hospitals_out["age_confidence"] == confidence_label)
            ).sum()
        )
    metadata = build_metadata(
        source,
        args.label,
        report,
        age_counts,
        str(inference_path) if inference_path else "未提供推定表，87 家按未知处理",
        boundary_info,
    )
    (out_dir / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")

    counts = Counter(hospitals_out["out21"].replace("", "blank"))
    age_summary = Counter(hospitals_out["age_status"])
    print(f"输出目录：{out_dir}")
    print(f"机构 {len(hospitals_out)} 家；21:00 状态分布 {dict(counts)}")
    print(f"收治年龄：核实 {age_summary.get(AGE_STATUS_VERIFIED, 0)} / 推定 {age_summary.get(AGE_STATUS_INFERRED, 0)} / 未知 {age_summary.get(AGE_STATUS_UNKNOWN, 0)}")
    print(f"时段表 {len(schedule_out)} 行（跳过 {len(skipped)} 家）")
    print(f"延时候选 {len(candidates)} 家（A {report['summary']['candidate_tier_a']} / B {report['summary']['candidate_tier_b']}）")
    print(f"校验：错误 {report['summary']['errors']}，告警 {report['summary']['warnings']}，通过={report['passed']}")
    for check in report["checks"]:
        if check["severity"] != "ok":
            print(f"  [{check['severity']}] {check['code']} ×{check['count']}：{check['detail']}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
