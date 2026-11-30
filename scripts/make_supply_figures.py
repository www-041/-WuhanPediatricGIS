"""生成图01–图03 的制图草图（PNG）。

数据来自 build_supply_dataset.py 产出的分级图层（layers/map0*.geojson），
本脚本只负责把已核验字段画成图，不参与任何判定。

图01 儿科医疗机构空间分布（按机构类别）
图02 昼夜门诊开放机构对比（14:00 / 21:00，同范围同尺度双图）
图03 延时服务候选机构分布（现状已开放 / 候选A / 候选B / 不纳入）

注意：本机没有武昌区行政边界几何，草图只画点要素并保留统一坐标窗口。
正式提交图件须在 MapGIS 中叠加已验收的边界与路网，并按同一图例重出。

用法
----
    python scripts/make_supply_figures.py --data data/processed/supply_v2026-11-19
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

matplotlib.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
matplotlib.rcParams["axes.unicode_minus"] = False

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

DAYNIGHT_STYLE = {
    "14:00与21:00均开放": ("#B2182B", 70),
    "14:00部分开放·21:00开放": ("#D6604D", 70),
    "14:00关闭·21:00开放": ("#F4A582", 70),
    "14:00开放·21:00临界": ("#EF8A62", 60),
    "14:00部分开放·21:00临界": ("#FDDBC7", 60),
    "14:00开放·21:00关闭": ("#92C5DE", 55),
    "14:00部分开放·21:00关闭": ("#D1E5F0", 55),
    "14:00与21:00均关闭": ("#D9D9D9", 40),
    "无普通儿科门诊": ("#7F7F7F", 26),
}

STATUS_COLOR = {"是": "#B2182B", "部分": "#EF8A62", "否": "#D9D9D9", "不适用": "#7F7F7F"}

CANDIDATE_STYLE = {
    "现状21:00已开放": ("#2166AC", "o", 62),
    "延时候选·A已有夜间人力": ("#B2182B", "^", 78),
    "延时候选·B需新增人力": ("#F4A582", "^", 52),
    "不纳入（无普通儿科门诊/仅上午门诊）": ("#BFBFBF", "o", 26),
}

SOURCE_NOTE = "数据来源：武汉市可提供儿科医疗服务的医疗机构名单（310 条）→ 清洗 → 高德地理编码 → 圈层筛选；坐标 WGS84（EPSG:4326）"


def load_features(path: Path) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [feature for feature in payload["features"] if feature.get("geometry")]


def extent(features: list[dict], pad: float = 0.015) -> tuple[float, float, float, float]:
    xs = [feature["geometry"]["coordinates"][0] for feature in features]
    ys = [feature["geometry"]["coordinates"][1] for feature in features]
    return min(xs) - pad, max(xs) + pad, min(ys) - pad, max(ys) + pad


def add_graticule(ax: plt.Axes) -> None:
    ax.grid(True, color="#E6E6E6", linewidth=0.7, linestyle=(0, (2, 2)))
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_color("#666666")
        spine.set_linewidth(0.8)


def add_scale_bar(ax: plt.Axes, lon0: float, lat0: float, km: float = 3.0) -> None:
    """在左下角画比例尺。1 度经度 ≈ 111.32·cos(lat) km。"""
    import math

    deg = km / (111.32 * math.cos(math.radians(lat0)))
    x, y = lon0 + 0.004, lat0 + 0.0035
    ax.plot([x, x + deg], [y, y], color="#333333", linewidth=2.4, solid_capstyle="butt", zorder=6)
    for offset in (0, deg):
        ax.plot([x + offset, x + offset], [y, y + 0.0018], color="#333333", linewidth=1.4, zorder=6)
    ax.text(x + deg / 2, y + 0.0026, f"{km:g} km", ha="center", va="bottom", fontsize=8, color="#333333", zorder=6)


def add_north(ax: plt.Axes, x: float, y: float) -> None:
    ax.annotate(
        "N",
        xy=(x, y),
        xytext=(x, y - 0.018),
        ha="center",
        va="center",
        fontsize=11,
        fontweight="bold",
        color="#333333",
        arrowprops={"arrowstyle": "-|>", "color": "#333333", "linewidth": 1.4},
        zorder=7,
    )


def finish(fig: plt.Figure, ax: plt.Axes, bounds, note: str, footnote: str) -> None:
    ax.set_xlim(bounds[0], bounds[1])
    ax.set_ylim(bounds[2], bounds[3])
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("经度（°E）", fontsize=9)
    ax.set_ylabel("纬度（°N）", fontsize=9)
    ax.tick_params(labelsize=8, colors="#333333")
    add_graticule(ax)
    add_scale_bar(ax, bounds[0], bounds[2])
    add_north(ax, bounds[1] - 0.012, bounds[3] - 0.012)
    fig.text(0.01, 0.012, note, fontsize=7.2, color="#555555", ha="left")
    fig.text(0.01, 0.032, footnote, fontsize=7.2, color="#B2182B", ha="left")


def figure_01(features: list[dict], out: Path) -> Path:
    fig, ax = plt.subplots(figsize=(11.6, 8.8), dpi=200)
    ring_alpha = {"核心": 1.0, "紧邻": 0.82, "周边": 0.42}
    for feature in features:
        props = feature["properties"]
        category = props.get("MAP01_CLASS", "")
        color, marker, size = CATEGORY_STYLE.get(category, ("#999999", "o", 30))
        ring = props.get("TIER", "")
        x, y = feature["geometry"]["coordinates"][:2]
        ax.scatter(
            x,
            y,
            s=size * (1.45 if ring == "核心" else 1.0),
            marker=marker,
            facecolor=color,
            edgecolor="#1A1A1A" if ring == "核心" else "none",
            linewidth=1.3 if ring == "核心" else 0.0,
            alpha=ring_alpha.get(ring, 0.7),
            zorder=5 if ring == "核心" else 3,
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
        Line2D([0], [0], marker="o", color="none", markerfacecolor="#666666", markeredgecolor="#333333", markersize=8, label="核心（区内）：深色描边"),
        Line2D([0], [0], marker="o", color="none", markerfacecolor="#666666", markeredgecolor="#666666", markersize=8, alpha=0.82, label="紧邻（≤2km）"),
        Line2D([0], [0], marker="o", color="none", markerfacecolor="#666666", markeredgecolor="#666666", markersize=8, alpha=0.42, label="周边（2–5km）"),
    ]
    legend = ax.legend(
        handles=handles + ring_handles,
        loc="upper left",
        bbox_to_anchor=(1.01, 1.0),
        fontsize=8,
        frameon=True,
        framealpha=0.97,
        edgecolor="#CCCCCC",
        title="机构类别（家数）/ 圈层",
        title_fontsize=8.6,
    )
    legend.get_title().set_multialignment("center")

    ax.set_title("图01  武昌区及其周边儿科医疗机构空间分布（按机构类别）", fontsize=12.5, fontweight="bold", pad=12)
    fig.subplots_adjust(left=0.07, right=0.775, top=0.945, bottom=0.085)
    finish(fig, ax, extent(features), SOURCE_NOTE, "草图：研究区行政边界与路网待接入 MapGIS 后出正式图，本图仅表达点要素分布")
    path = out / "fig01_hospital_category.png"
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def figure_02(features: list[dict], out: Path) -> Path:
    fig, axes = plt.subplots(1, 2, figsize=(14.0, 7.4), dpi=200)
    bounds = extent(features)
    panels = [
        ("MAP02_PANEL14", "（a）工作日 14:00 普通儿科门诊"),
        ("MAP02_PANEL21", "（b）工作日 21:00 普通儿科门诊"),
    ]
    for ax, (field, title) in zip(axes, panels):
        # 先画关闭/不适用，再画开放，边界情形（部分/临界）最后画，避免被覆盖
        order = {"否": 0, "不适用": 1, "是": 2, "部分": 3, "临界": 3}
        for feature in sorted(features, key=lambda item: order.get(item["properties"].get(field, ""), 0)):
            value = feature["properties"].get(field, "")
            color = STATUS_COLOR.get(value, "#7F7F7F")
            if value in {"是", "部分", "临界"}:
                marker = "o"
            elif value == "否":
                marker = "s"
            else:
                marker = "x"
            size = 62 if value == "是" else (58 if value in {"部分", "临界"} else (26 if value == "否" else 22))
            edge = "#7F2704" if value in {"部分", "临界"} else "white"
            x, y = feature["geometry"]["coordinates"][:2]
            ax.scatter(x, y, s=size, marker=marker, facecolor=color, edgecolor=edge, linewidth=1.0, alpha=0.95, zorder=3 + order.get(value, 0))
        ax.set_title(title, fontsize=10.5, pad=8)
        ax.set_xlim(bounds[0], bounds[1])
        ax.set_ylim(bounds[2], bounds[3])
        ax.set_aspect("equal", adjustable="box")
        ax.set_xlabel("经度（°E）", fontsize=8.5)
        ax.set_ylabel("纬度（°N）", fontsize=8.5)
        ax.tick_params(labelsize=7.5, colors="#333333")
        add_graticule(ax)
    add_scale_bar(axes[0], bounds[0], bounds[2])
    add_north(axes[0], bounds[1] - 0.012, bounds[3] - 0.012)

    handles = [
        Line2D([0], [0], marker="o", color="none", markerfacecolor="#B2182B", markeredgecolor="white", markersize=9, label="开放"),
        Line2D([0], [0], marker="o", color="none", markerfacecolor="#EF8A62", markeredgecolor="white", markersize=9, label="部分工作日开放 / 21:00 临界"),
        Line2D([0], [0], marker="s", color="none", markerfacecolor="#D9D9D9", markeredgecolor="white", markersize=8, label="关闭"),
        Line2D([0], [0], marker="x", color="#7F7F7F", markersize=8, label="不提供普通儿科门诊"),
    ]
    fig.legend(
        handles=handles,
        loc="lower center",
        ncol=4,
        fontsize=8.2,
        frameon=False,
        bbox_to_anchor=(0.5, 0.075),
    )
    fig.suptitle("图02  昼夜儿科门诊开放机构对比（工作日；同范围、同尺度）", fontsize=12.5, fontweight="bold", y=0.975)
    fig.text(0.5, 0.038, "14:00 开放 135 家（含部分工作日 4 家）· 21:00 开放 22 家 + 临界 12 家 · 21:00 关闭 109 家 · 无普通儿科门诊 4 家", fontsize=8.6, ha="center", color="#B2182B")
    fig.text(0.01, 0.008, SOURCE_NOTE, fontsize=7.2, color="#555555", ha="left")
    fig.subplots_adjust(left=0.045, right=0.985, top=0.9, bottom=0.16, wspace=0.1)
    path = out / "fig02_daynight_open.png"
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def figure_03(features: list[dict], out: Path) -> Path:
    fig, ax = plt.subplots(figsize=(11.6, 8.8), dpi=200)
    order = {
        "不纳入（无普通儿科门诊/仅上午门诊）": 0,
        "现状21:00已开放": 1,
        "延时候选·B需新增人力": 2,
        "延时候选·A已有夜间人力": 3,
    }
    counts = {}
    for feature in sorted(features, key=lambda item: order.get(item["properties"].get("MAP03_CLASS", ""), 0)):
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
        handles=handles,
        loc="upper left",
        bbox_to_anchor=(1.01, 1.0),
        fontsize=8,
        frameon=True,
        framealpha=0.97,
        edgecolor="#CCCCCC",
        title="延时候选分层（家数）",
        title_fontsize=8.6,
    )
    ax.set_title("图03  延时服务候选机构分布（模拟资格，不代表机构同意延时）", fontsize=12.5, fontweight="bold", pad=12)
    fig.subplots_adjust(left=0.07, right=0.775, top=0.945, bottom=0.09)
    finish(
        fig,
        ax,
        extent(features),
        SOURCE_NOTE,
        "候选口径：有普通儿科门诊 + 21:00 未开放 + 有下午门诊基础；A 层＝已有夜间人力或 21:00 临界。模拟资格，不得视为机构承诺。",
    )
    path = out / "fig03_extension_candidates.png"
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description="生成图01–03 制图草图")
    parser.add_argument("--data", required=True, help="build_supply_dataset.py 的输出目录")
    args = parser.parse_args()

    data_dir = Path(args.data)
    layer_dir = data_dir / "layers"
    fig_dir = data_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    paths = [
        figure_01(load_features(layer_dir / "map01_hospital_category.geojson"), fig_dir),
        figure_02(load_features(layer_dir / "map02_daynight_open.geojson"), fig_dir),
        figure_03(load_features(layer_dir / "map03_extension_candidates.geojson"), fig_dir),
    ]
    for path in paths:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
