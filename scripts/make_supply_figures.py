"""生成图01–图03 的制图稿（PNG）。

数据来自 build_supply_dataset.py 产出的分级图层（layers/map0*.geojson），
本脚本只负责把已核验字段画成图，不参与任何判定。

图01 儿科医疗机构空间分布（按机构类别）
图02 昼夜门诊开放机构对比（14:00 / 21:00，同范围同尺度双图）
图03 延时服务候选机构分布（现状已开放 / 候选A / 候选B / 不纳入）

边界说明
--------
底图边界默认读 data/raw/boundary_2026-12-02/wuchang_boundary_wgs84.geojson，
即 B01 赵新雨 2026-12-02 边界包（wuchang_boundary_gk38.shp，EPSG:4547，源 OSM，ODbL）
经 scripts/prepare_boundary.py 转出的 WGS84 版本。**单要素双部件**：主体 96.382 km² +
石洞街道飞地 3.792 km²，飞地距主体 15.76 km，故主图幅只画主体、飞地（及其周边机构）
另出右下插图；只取最大部件会让 WH107 与另外 5 家江夏机构从图上消失。

成图输出 300 dpi PNG（任务书 §6 与 SUPPLY_ACCEPTANCE §6 的统一要求），
同时缩略显示的分级配色与图例不影响可读性。

用法
----
    python scripts/make_supply_figures.py --data data/processed/supply_v2026-11-19
    python scripts/make_supply_figures.py --data <目录> --boundary <边界.geojson>
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

matplotlib.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
matplotlib.rcParams["axes.unicode_minus"] = False

#: 成图分辨率。任务书 §6 与 SUPPLY_ACCEPTANCE §6 要求高清专题图（≥300 dpi），
#: 200 dpi 仅够屏幕预览，报告与答辩打印会发虚，故统一提到 300。
DPI = 300

CATEGORY_STYLE = {
    "儿童专科医院": ("#B2182B", "o", 90),
    "妇幼保健院": ("#EF8A62", "o", 70),
    "综合医院": ("#2166AC", "o", 70),
    "中医医院": ("#5AAE61", "o", 60),
    "中西医结合医院": ("#1B7837", "o", 60),
    "其他专科医院": ("#8073AC", "o", 60),
    "社区卫生服务中心（站）": ("#FDB863", "s", 34),
    "街道（乡镇）卫生院": ("#B2ABD2", "s", 40),
}

RING_STYLE = {"核心": ("-", 1.2), "紧邻": ("--", 0.8), "周边": (":", 0.6)}

STATUS_COLOR = {"是": "#B2182B", "部分": "#EF8A62", "否": "#D9D9D9", "不适用": "#7F7F7F"}

CANDIDATE_STYLE = {
    "现状21:00已开放": ("#2166AC", "o", 62),
    "延时候选·A已有夜间人力": ("#B2182B", "^", 78),
    "延时候选·B需新增人力": ("#F4A582", "^", 52),
    "不纳入（无普通儿科门诊/仅上午门诊）": ("#BFBFBF", "o", 26),
}

#: 圈层带填色（由外到内递深），取中性冷灰以便与医院点的暖色高饱和配色拉开对比。
ZONE_5KM = ("#F7F8F6", "#AEB7AC")
ZONE_2KM = ("#E5E9E2", "#8D9A8B")
BOUNDARY_COLOR = "#4D4D4D"

BOUNDARY_NOTE = (
    "边界：B01 赵新雨 2026-12-02 边界包（wuchang_boundary_gk38.shp，EPSG:4547，源 OSM hubei-261018 free，ODbL）；"
    "单要素双部件：主体 96.382 km² + 石洞街道飞地 3.792 km²，合计 100.175 km²，经 prepare_boundary.py 转为 WGS84"
)

SOURCE_NOTE = (
    "数据来源：武汉市可提供儿科医疗服务的医疗机构名单（310 条）→ 清洗 → 高德地理编码 → 圈层筛选；"
    "坐标 WGS84（EPSG:4326）  制图：张文煊  2026-12-02"
)

M_PER_DEG_LAT = 111132.0


def load_features(path: Path) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [feature for feature in payload["features"] if feature.get("geometry")]


def load_rings(path: Path) -> list[list[tuple[float, float]]]:
    """读取边界的全部部件外环，按面积从大到小排序（第 0 个是主体）。

    武昌区是单要素多部件：主体 96.382 km² + 石洞街道飞地 3.792 km²。
    **不能只取最大部件**，否则飞地（及落在其中的 WH107）会从图上消失。
    """
    payload = json.loads(path.read_text(encoding="utf-8"))
    raw: list[list[list[float]]] = []
    for feature in payload["features"]:
        geom = feature["geometry"]
        if geom["type"] == "Polygon":
            raw.append(geom["coordinates"][0])
        elif geom["type"] == "MultiPolygon":
            raw.extend(polygon[0] for polygon in geom["coordinates"])
        else:
            raise ValueError(f"边界几何类型不支持：{geom['type']}")
    rings = [[(float(x), float(y)) for x, y in ring] for ring in raw if len(ring) >= 4]

    def ring_area(ring: list[tuple[float, float]]) -> float:
        # 以本区中心纬度做等距圆柱近似，仅用于排序，不表达真实面积
        scale = math.cos(math.radians(sum(p[1] for p in ring) / len(ring)))
        total = 0.0
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
            total += (x1 * scale) * y2 - (x2 * scale) * y1
        return abs(total) / 2

    return sorted(rings, key=ring_area, reverse=True)


def dist_to_ring_km(lon: float, lat: float, ring: list[tuple[float, float]]) -> float:
    """点到边界线的最短距离（米制近似，图面标注用，不作统计口径）。"""
    pts = np.asarray(ring, dtype=float)
    x1, y1 = pts[:-1, 0], pts[:-1, 1]
    x2, y2 = pts[1:, 0], pts[1:, 1]
    mx = 111320.0 * math.cos(math.radians(lat))
    px, py = (lon - x1) * mx, (lat - y1) * M_PER_DEG_LAT
    dx, dy = (x2 - x1) * mx, (y2 - y1) * M_PER_DEG_LAT
    den = dx * dx + dy * dy
    t = np.clip((px * dx + py * dy) / np.where(den == 0, 1.0, den), 0.0, 1.0)
    return float(np.min(np.hypot(px - t * dx, py - t * dy))) / 1000.0


def dist_to_boundary_km(lon: float, lat: float, rings) -> float:
    """到边界线的最短距离，多部件取各部件最小值。"""
    return min(dist_to_ring_km(lon, lat, ring) for ring in rings)


def split_by_band(features: list[dict], rings) -> tuple[list[dict], list[dict]]:
    """按 5 km 缓冲带把机构分成范围内 / 范围外两组（多部件取并集）。"""
    if not rings:
        return features, []
    from matplotlib.path import Path as MplPath

    paths = [MplPath(ring) for ring in rings]
    inside, outside = [], []
    for feature in features:
        lon, lat = feature["geometry"]["coordinates"][:2]
        if any(path.contains_point((lon, lat)) for path in paths) or dist_to_boundary_km(lon, lat, rings) <= 5.0:
            inside.append(feature)
        else:
            outside.append(feature)
    return inside, outside


def split_enclave(features: list[dict], rings) -> tuple[list[dict], list[dict]]:
    """按“最近部件”把机构分成主图幅组与飞地组。

    飞地距主体 15.7 km，飞地周边（江夏纸坊一带）的机构到飞地比到主体更近，
    归入飞地组与飞地一起进插图，否则主图幅会被这几家拉长约 20 km。
    """
    if not rings or len(rings) < 2:
        return features, []
    main, enclave = [], []
    for feature in features:
        lon, lat = feature["geometry"]["coordinates"][:2]
        distances = [dist_to_ring_km(lon, lat, ring) for ring in rings]
        (enclave if distances[-1] < distances[0] else main).append(feature)
    return main, enclave


def extent(features: list[dict], rings, pad: float = 0.008):
    """图幅范围：机构点 + **主体环**（飞地距主体 15.7 km，计入会把主图压得过小，另用插图表达）。"""
    xs = [feature["geometry"]["coordinates"][0] for feature in features]
    ys = [feature["geometry"]["coordinates"][1] for feature in features]
    if rings:
        main_ring = rings[0]
        xs += [p[0] for p in main_ring]
        ys += [p[1] for p in main_ring]
    return min(xs) - pad, max(xs) + pad, min(ys) - pad, max(ys) + pad


def set_extent(ax: plt.Axes, bounds, lat_mid: float) -> None:
    """等距圆柱投影：1° 经度按 cos(纬度) 缩放，使 1 km 在横竖方向上等长。"""
    ax.set_xlim(bounds[0], bounds[1])
    ax.set_ylim(bounds[2], bounds[3])
    ax.set_aspect(1.0 / math.cos(math.radians(lat_mid)))


def add_graticule(ax: plt.Axes) -> None:
    ax.grid(True, color="#E6E6E6", linewidth=0.7, linestyle=(0, (2, 2)))
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_color("#666666")
        spine.set_linewidth(0.8)


def add_scale_bar(ax: plt.Axes, bounds, km: float = 3.0) -> None:
    """左下角比例尺。1 度经度 ≈ 111.32·cos(lat) km。"""
    lat0 = (bounds[2] + bounds[3]) / 2
    deg = km / (111.32 * math.cos(math.radians(lat0)))
    x = bounds[0] + 0.006
    y = bounds[2] + 0.012
    ax.plot([x, x + deg], [y, y], color="#333333", linewidth=2.4, solid_capstyle="butt", zorder=8)
    for offset in (0, deg):
        ax.plot([x + offset, x + offset], [y, y + 0.0022], color="#333333", linewidth=1.4, zorder=8)
    ax.text(x + deg / 2, y + 0.0026, f"{km:g} km", ha="center", va="bottom", fontsize=8, color="#333333", zorder=8)


def add_north(ax: plt.Axes, bounds) -> None:
    x = bounds[1] - 0.012
    y = bounds[3] - 0.008
    ax.annotate(
        "N",
        xy=(x, y),
        xytext=(x, y - 0.020),
        ha="center",
        va="center",
        fontsize=11,
        fontweight="bold",
        color="#333333",
        arrowprops={"arrowstyle": "-|>", "color": "#333333", "linewidth": 1.4},
        zorder=9,
    )


def draw_zone(ax: plt.Axes, fig: plt.Figure, rings) -> None:
    """用等宽描边画出 0–2 km 与 2–5 km 两条外扩带，再用白色面把带的内半侧盖住。

    描边宽度按米换算成点（point），由当前坐标轴的实际像素尺寸反算，
    因此不依赖任何缓冲几何库，也不会产生自交伪影。多部件逐片处理。
    """
    fig.canvas.draw()
    box = ax.get_window_extent()
    y0, y1 = ax.get_ylim()
    m_per_px = M_PER_DEG_LAT / (box.height / (y1 - y0))
    m_per_pt = m_per_px * fig.dpi / 72.0

    def stroke(xs, ys, km: float, color: str, extra: float, zorder: float) -> None:
        ax.plot(
            xs,
            ys,
            color=color,
            linewidth=(2 * km * 1000) / m_per_pt + extra,
            solid_capstyle="round",
            solid_joinstyle="round",
            zorder=zorder,
        )

    for ring in rings:
        xs = [p[0] for p in ring]
        ys = [p[1] for p in ring]
        stroke(xs, ys, 5.0, ZONE_5KM[1], 1.6, 0.9)
        stroke(xs, ys, 5.0, ZONE_5KM[0], 0.0, 1.0)
        stroke(xs, ys, 2.0, ZONE_2KM[1], 1.6, 1.05)
        stroke(xs, ys, 2.0, ZONE_2KM[0], 0.0, 1.1)
        ax.fill(xs, ys, facecolor="white", edgecolor="none", zorder=1.2)
        ax.plot(xs, ys, color=BOUNDARY_COLOR, linewidth=1.5, zorder=1.6)


def zone_handles() -> list:
    return [
        Patch(facecolor=ZONE_2KM[0], edgecolor=ZONE_2KM[1], label="紧邻带 0–2 km"),
        Patch(facecolor=ZONE_5KM[0], edgecolor=ZONE_5KM[1], label="周边带 2–5 km"),
        Line2D([0], [0], color=BOUNDARY_COLOR, linewidth=1.5, label="武昌区界（含石洞街道飞地）"),
    ]


def annotate_outside(ax: plt.Axes, outside: list[dict]) -> None:
    """在空白处注明超出 5 km 缓冲带的机构，避免读者误以为漏画。"""
    if not outside:
        return
    cx = sum(f["geometry"]["coordinates"][0] for f in outside) / len(outside)
    cy = max(f["geometry"]["coordinates"][1] for f in outside)
    ax.annotate(
        f"5 km 缓冲带以外：{len(outside)} 家",
        xy=(cx, cy + 0.008),
        xytext=(cx, cy + 0.055),
        ha="center",
        va="bottom",
        fontsize=8,
        color="#6B4F00",
        zorder=10,
        bbox={"boxstyle": "round,pad=0.35", "facecolor": "#FFFDF5", "edgecolor": "#D9C8A0", "alpha": 0.95},
        arrowprops={"arrowstyle": "-|>", "color": "#6B4F00", "linewidth": 1.0},
    )


def add_enclave_inset(ax: plt.Axes, rings, features: list[dict], loc: list[float] | None = None) -> None:
    """右下角插图：石洞街道飞地及其周边（距主体 15.7 km，放进主图会把图幅拉大一倍）。"""
    if len(rings) < 2:
        return
    enclave = rings[-1]
    xs = [p[0] for p in enclave]
    ys = [p[1] for p in enclave]
    points = [f["geometry"]["coordinates"][:2] for f in features]
    if points:
        xs += [p[0] for p in points]
        ys += [p[1] for p in points]
    pad = 0.012
    inset = ax.figure.add_axes(loc) if loc else ax.inset_axes([0.660, 0.028, 0.315, 0.235])
    inset.fill(
        [p[0] for p in enclave], [p[1] for p in enclave],
        facecolor="#FFF8E7", edgecolor=BOUNDARY_COLOR, linewidth=1.1, zorder=1,
    )
    inside = 0
    from matplotlib.path import Path as MplPath

    path = MplPath(enclave)
    for feature in features:
        x, y = feature["geometry"]["coordinates"][:2]
        is_in = path.contains_point((x, y))
        inside += int(is_in)
        inset.scatter(
            x, y, s=52, marker="*" if is_in else "o",
            facecolor="#B2182B" if is_in else "#7A7A7A",
            edgecolor="white", linewidth=0.7, zorder=5,
        )
    inset.set_xlim(min(xs) - pad, max(xs) + pad)
    inset.set_ylim(min(ys) - pad, max(ys) + pad)
    inset.set_aspect(1.0 / math.cos(math.radians((min(ys) + max(ys)) / 2)))
    inset.set_xticks([])
    inset.set_yticks([])
    for spine in inset.spines.values():
        spine.set_edgecolor("#8C6D3F")
        spine.set_linewidth(1.0)
    inset.set_title("石洞街道飞地及其周边（武昌区）", fontsize=7.4, color="#6B4F00", pad=3)
    inset.text(
        0.5,
        -0.045,
        f"3.79 km²｜距主体 15.7 km\n区内 {inside} 家 · 周边 {len(features) - inside} 家",
        transform=inset.transAxes,
        ha="center",
        va="top",
        fontsize=6.4,
        color="#6B4F00",
    )


def finish(fig: plt.Figure, ax: plt.Axes, bounds, rings, note: str, footnote: str) -> None:
    set_extent(ax, bounds, (bounds[2] + bounds[3]) / 2)
    ax.set_xlabel("经度（°E）", fontsize=9)
    ax.set_ylabel("纬度（°N）", fontsize=9)
    ax.tick_params(labelsize=8, colors="#333333")
    add_graticule(ax)
    if rings:
        draw_zone(ax, fig, rings)
    add_scale_bar(ax, bounds)
    add_north(ax, bounds)
    fig.text(0.012, 0.030, note, fontsize=7.0, color="#555555", ha="left")
    fig.text(0.012, 0.012, footnote, fontsize=7.0, color="#B2182B", ha="left")


def figure_01(features: list[dict], out: Path, rings) -> Path:
    main_features, enclave_features = split_enclave(features, rings)
    main_rings = rings[:1] if rings else rings
    bounds = extent(main_features, main_rings)
    _inside, outside = split_by_band(features, rings)
    fig, ax = plt.subplots(figsize=(12.4, 8.6), dpi=DPI)
    set_extent(ax, bounds, (bounds[2] + bounds[3]) / 2)
    add_graticule(ax)
    if rings:
        draw_zone(ax, fig, main_rings)

    ring_alpha = {"核心": 1.0, "紧邻": 0.88, "周边": 0.62}
    for feature in main_features:
        props = feature["properties"]
        category = props.get("MAP01_CLASS", "")
        color, marker, size = CATEGORY_STYLE.get(category, ("#999999", "o", 30))
        ring_name = props.get("TIER", "")
        x, y = feature["geometry"]["coordinates"][:2]
        ax.scatter(
            x,
            y,
            s=size * (1.45 if ring_name == "核心" else 1.0),
            marker=marker,
            facecolor=color,
            edgecolor="#1A1A1A" if ring_name == "核心" else "white",
            linewidth=1.3 if ring_name == "核心" else 0.7,
            alpha=ring_alpha.get(ring_name, 0.7),
            zorder=5 if ring_name == "核心" else 4,
        )

    counts = {}
    for feature in features:
        key = feature["properties"].get("MAP01_CLASS", "")
        counts[key] = counts.get(key, 0) + 1
    handles = [
        Line2D(
            [0],
            [0],
            marker=CATEGORY_STYLE[category][1],
            color="none",
            markerfacecolor=CATEGORY_STYLE[category][0],
            markeredgecolor=CATEGORY_STYLE[category][0],
            markersize=8,
            label=f"{category}（{counts.get(category, 0)}）",
        )
        for category in CATEGORY_STYLE
        if counts.get(category, 0)
    ]
    ring_handles = [
        Line2D([0], [0], marker="o", color="none", markerfacecolor="#666666", markeredgecolor="#1A1A1A", markersize=8, label="核心（区内）：深色描边"),
        Line2D([0], [0], marker="o", color="none", markerfacecolor="#666666", markeredgecolor="white", markersize=8, alpha=0.88, label="紧邻（≤2 km）"),
        Line2D([0], [0], marker="o", color="none", markerfacecolor="#666666", markeredgecolor="white", markersize=8, alpha=0.62, label="周边（2–5 km）"),
    ]
    legend = ax.legend(
        handles=handles + ring_handles + (zone_handles() if rings else []),
        loc="upper left",
        bbox_to_anchor=(1.015, 1.0),
        fontsize=8,
        frameon=True,
        framealpha=0.97,
        edgecolor="#CCCCCC",
        title="机构类别（家数）/ 圈层",
        title_fontsize=8.6,
    )
    legend.get_title().set_multialignment("center")

    ax.set_title(
        "图01  武昌区及其周边儿科医疗机构空间分布（按机构类别，n=147）", fontsize=12.5, fontweight="bold", pad=10
    )
    annotate_outside(ax, outside)
    add_enclave_inset(ax, rings, enclave_features, loc=[0.795, 0.095, 0.185, 0.215])
    fig.subplots_adjust(left=0.07, right=0.775, top=0.94, bottom=0.115)
    finish(
        fig,
        ax,
        bounds,
        main_rings,
        SOURCE_NOTE + "\n" + BOUNDARY_NOTE,
        f"主图幅 {len(main_features)} 家；石洞街道飞地 {len(enclave_features)} 家见右下插图（距主体 15.7 km）。"
        "圈层按边界包重算：区内为核心，边界线外 2 km 内为紧邻，2–5 km 为周边。",
    )
    path = out / "fig01_hospital_category.png"
    fig.savefig(path, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def figure_02(features: list[dict], out: Path, rings) -> Path:
    main_features, enclave_features = split_enclave(features, rings)
    main_rings = rings[:1] if rings else rings
    bounds = extent(main_features, main_rings)
    _inside, outside = split_by_band(features, rings)
    lat_mid = (bounds[2] + bounds[3]) / 2
    fig, axes = plt.subplots(1, 2, figsize=(14.8, 9.2), dpi=DPI)
    panels = [
        ("MAP02_PANEL14", "（a）工作日 14:00 普通儿科门诊"),
        ("MAP02_PANEL21", "（b）工作日 21:00 普通儿科门诊"),
    ]
    for ax, (field, title) in zip(axes, panels):
        set_extent(ax, bounds, lat_mid)
        add_graticule(ax)
        if rings:
            draw_zone(ax, fig, main_rings)
        # 先画关闭/不适用，再画开放，边界情形（部分/临界）最后画，避免被覆盖
        order = {"否": 0, "不适用": 1, "是": 2, "部分": 3, "临界": 3}
        for feature in sorted(main_features, key=lambda item: order.get(item["properties"].get(field, ""), 0)):
            value = feature["properties"].get(field, "")
            color = STATUS_COLOR.get(value, "#7F7F7F")
            marker = {"是": "o", "部分": "o", "临界": "D", "否": "s"}.get(value, "x")
            size = 62 if value == "是" else (58 if value in {"部分", "临界"} else (26 if value == "否" else 22))
            edge = "#7F2704" if value in {"部分", "临界"} else "white"
            x, y = feature["geometry"]["coordinates"][:2]
            extra = {} if marker == "x" else {"edgecolor": edge, "linewidth": 1.0}
            ax.scatter(
                x, y, s=size, marker=marker, facecolor=color, alpha=0.95,
                zorder=4 + order.get(value, 0), **extra,
            )
        ax.set_title(title, fontsize=10.5, pad=6)
        ax.set_xlabel("经度（°E）", fontsize=8.5)
        ax.tick_params(labelsize=7.5, colors="#333333")
    axes[0].set_ylabel("纬度（°N）", fontsize=8.5)
    add_scale_bar(axes[0], bounds)
    add_north(axes[0], bounds)
    add_north(axes[1], bounds)

    handles = [
        Line2D([0], [0], marker="o", color="none", markerfacecolor="#B2182B", markeredgecolor="white", markersize=9, label="开放"),
        Line2D([0], [0], marker="o", color="none", markerfacecolor="#EF8A62", markeredgecolor="#7F2704", markersize=8, label="仅部分工作日开放（不计入开放）"),
        Line2D([0], [0], marker="s", color="none", markerfacecolor="#D9D9D9", markeredgecolor="white", markersize=8, label="关闭"),
        Line2D([0], [0], marker="x", color="#7F7F7F", markersize=8, label="不提供普通儿科门诊"),
    ]
    fig.legend(
        handles=handles,
        loc="lower center",
        ncol=5,
        fontsize=8.2,
        frameon=False,
        bbox_to_anchor=(0.5, 0.098),
    )
    fig.suptitle("图02  昼夜儿科门诊开放机构对比（工作日；同范围、同尺度）", fontsize=12.5, fontweight="bold", y=0.975)
    def panel_count(field: str, value: str) -> int:
        return sum(1 for item in features if item["properties"].get(field, "") == value)

    caption14 = (
        f"14:00 开放 {panel_count('MAP02_PANEL14', '是')} 家 · "
        f"仅部分工作日开放 {panel_count('MAP02_PANEL14', '部分')} 家（不计入）· "
        f"关闭 {panel_count('MAP02_PANEL14', '否')} 家 · "
        f"无普通儿科门诊 {panel_count('MAP02_PANEL14', '不适用')} 家"
    )
    caption21 = (
        f"21:00 开放 {panel_count('MAP02_PANEL21', '是')} 家 · "
        f"关闭 {panel_count('MAP02_PANEL21', '否')} 家 · "
        f"无普通儿科门诊 {panel_count('MAP02_PANEL21', '不适用')} 家"
        "（21:00 恰为门诊结束时刻者已计入开放）"
    )
    fig.text(0.5, 0.062, f"{caption14}　‖　{caption21}", fontsize=8.4, ha="center", color="#B2182B")
    fig.text(0.012, 0.036, SOURCE_NOTE, fontsize=7.0, color="#555555", ha="left")
    fig.text(
        0.012,
        0.014,
        f"{BOUNDARY_NOTE}；两图同范围显示。石洞街道飞地另见右下插图（距主体 15.7 km，未纳入本图幅）",
        fontsize=7.0,
        color="#555555",
        ha="left",
    )
    add_enclave_inset(axes[1], rings, enclave_features, loc=[0.860, 0.445, 0.128, 0.215])
    fig.subplots_adjust(left=0.048, right=0.850, top=0.915, bottom=0.185, wspace=0.08)
    path = out / "fig02_daynight_open.png"
    fig.savefig(path, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def figure_03(features: list[dict], out: Path, rings) -> Path:
    main_features, enclave_features = split_enclave(features, rings)
    main_rings = rings[:1] if rings else rings
    bounds = extent(main_features, main_rings)
    _inside, outside = split_by_band(features, rings)
    fig, ax = plt.subplots(figsize=(12.4, 8.6), dpi=DPI)
    set_extent(ax, bounds, (bounds[2] + bounds[3]) / 2)
    add_graticule(ax)
    if rings:
        draw_zone(ax, fig, main_rings)
    order = {
        "不纳入（无普通儿科门诊/仅上午门诊）": 0,
        "现状21:00已开放": 1,
        "延时候选·B需新增人力": 2,
        "延时候选·A已有夜间人力": 3,
    }
    counts = {}
    for feature in sorted(main_features, key=lambda item: order.get(item["properties"].get("MAP03_CLASS", ""), 0)):
        props = feature["properties"]
        key = props.get("MAP03_CLASS", "")
        color, marker, size = CANDIDATE_STYLE.get(key, ("#BFBFBF", "o", 26))
        x, y = feature["geometry"]["coordinates"][:2]
        ax.scatter(x, y, s=size, marker=marker, facecolor=color, edgecolor="white", linewidth=0.6, alpha=0.95, zorder=4)
        counts[key] = counts.get(key, 0) + 1

    handles = [
        Patch(facecolor=CANDIDATE_STYLE[key][0], label=f"{key}（{counts.get(key, 0)}）")
        for key in CANDIDATE_STYLE
        if counts.get(key, 0)
    ]
    ax.legend(
        handles=handles + (zone_handles() if rings else []),
        loc="upper left",
        bbox_to_anchor=(1.015, 1.0),
        fontsize=8,
        frameon=True,
        framealpha=0.97,
        edgecolor="#CCCCCC",
        title="延时候选分层（家数）",
        title_fontsize=8.6,
    )
    ax.set_title("图03  延时服务候选机构分布（模拟资格，不代表机构同意延时）", fontsize=12.5, fontweight="bold", pad=10)
    annotate_outside(ax, outside)
    add_enclave_inset(ax, rings, enclave_features, loc=[0.795, 0.095, 0.185, 0.215])
    fig.subplots_adjust(left=0.07, right=0.775, top=0.94, bottom=0.115)
    finish(
        fig,
        ax,
        bounds,
        main_rings,
        SOURCE_NOTE + "\n" + BOUNDARY_NOTE,
        "候选口径：有普通儿科门诊 + 21:00 未开放 + 有下午门诊基础；A 层＝21:00 门诊关闭但急诊可及。模拟资格，不得视为机构承诺。",
    )
    path = out / "fig03_extension_candidates.png"
    fig.savefig(path, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description="生成图01–03 制图稿")
    parser.add_argument("--data", required=True, help="build_supply_dataset.py 的输出目录")
    parser.add_argument(
        "--boundary",
        default="data/raw/boundary_2026-12-02/wuchang_boundary_wgs84.geojson",
        help="武昌区边界 GeoJSON（WGS84，多部件，含飞地）；缺省用 B01 2026-12-02 边界包，传 none 则只画点",
    )
    args = parser.parse_args()

    data_dir = Path(args.data)
    layer_dir = data_dir / "layers"
    fig_dir = data_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    rings = None
    if args.boundary and args.boundary.lower() != "none":
        boundary_path = Path(args.boundary)
        if boundary_path.is_file():
            rings = load_rings(boundary_path)
            print(f"边界：{boundary_path}（{len(rings)} 个部件，主环 {len(rings[0])} 个顶点）")
        else:
            print(f"！边界文件不存在，退化为只有点要素：{boundary_path}")

    paths = [
        figure_01(load_features(layer_dir / "map01_hospital_category.geojson"), fig_dir, rings),
        figure_02(load_features(layer_dir / "map02_daynight_open.geojson"), fig_dir, rings),
        figure_03(load_features(layer_dir / "map03_extension_candidates.geojson"), fig_dir, rings),
    ]
    for path in paths:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
