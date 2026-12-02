"""把 B01 交付的边界包（EPSG:4547 米制）转成制图与校验用的 WGS84 GeoJSON。

输入为赵新雨 2026-12-02 边界包中的两个 shapefile：
  wuchang_boundary_gk38.shp       武昌区行政边界，单要素双部件（主体 + 石洞街道飞地）
  research_zone_5km_gk38.shp      武昌区外扩 5 km 的研究范围

输出两个 GeoJSON（WGS84，EPSG:4326），并打印面积/部件数核对结果。
边界是单要素多部件，**不得只取最大部件**，否则飞地会被裁掉。

用法：
    python scripts/prepare_boundary.py \
        --src data/raw/boundary_2026-12-02 \
        --out data/raw/boundary_2026-12-02
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import shapefile
from pyproj import CRS, Transformer
from shapely import transform as shp_transform
from shapely.geometry import Polygon

SRC_CRS = "EPSG:4547"
DST_CRS = "EPSG:4326"
#: 面积与部件数核对基准（km², 部件数），面积来自边界包 README。
#: research_zone 的部件数 README 写作 1，实测为 2：飞地距主体 15.7 km，
#: 自身外扩 5 km 后与主体缓冲带不相连，必然分成两片；总面积 561.792 km² 与说明一致。
EXPECTED = {"wuchang_boundary_gk38": (100.175, 2), "research_zone_5km_gk38": (561.79, 2)}


def read_parts(shp_path: Path) -> list[Polygon]:
    """读单个 shapefile 的全部部件，返回 4547 坐标下的多边形列表。"""
    reader = shapefile.Reader(str(shp_path), encoding="utf-8")
    parts: list[Polygon] = []
    for shape in reader.shapes():
        offsets = list(shape.parts) + [len(shape.points)]
        for start, end in zip(offsets[:-1], offsets[1:]):
            ring = shape.points[start:end]
            if len(ring) < 3:
                continue
            polygon = Polygon(ring)
            if not polygon.is_valid:
                polygon = polygon.buffer(0)
            if polygon.area > 0:
                parts.append(polygon)
    reader.close()
    return parts


def to_wgs84(polygons: list[Polygon]) -> list[list[list[float]]]:
    transformer = Transformer.from_crs(SRC_CRS, DST_CRS, always_xy=True).transform
    rings = []
    for polygon in polygons:
        converted = shp_transform(polygon, transformer, interleaved=False)
        rings.append([[round(x, 7), round(y, 7)] for x, y in converted.exterior.coords])
    return rings


def build_collection(rings: list[list[list[float]]], name: str, version: str) -> dict:
    return {
        "type": "FeatureCollection",
        "name": name,
        "crs": None,
        "dataset_version": version,
        "features": [
            {
                "type": "Feature",
                "properties": {"name": "武昌区" if "boundary" in name else "武昌区外扩5km", "part": index + 1},
                "geometry": {"type": "Polygon", "coordinates": [ring]},
            }
            for index, ring in enumerate(rings)
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", type=Path, default=Path("data/raw/boundary_2026-12-02"))
    parser.add_argument("--out", type=Path, default=Path("data/raw/boundary_2026-12-02"))
    parser.add_argument("--version", default="boundary_v2026-12-02")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    problems = []
    for stem in EXPECTED:
        shp = args.src / f"{stem}.shp"
        if not shp.is_file():
            problems.append(f"缺少 {shp}")
            continue
        prj = shp.with_suffix(".prj")
        if prj.is_file() and "CM_114E" not in prj.read_text(encoding="utf-8", errors="ignore"):
            problems.append(f"{stem} 的 .prj 不是 CM 114E 高斯投影，请核对坐标系")
        parts = read_parts(shp)
        area_km2 = sum(p.area for p in parts) / 1e6
        expected_area, expected_parts = EXPECTED[stem]
        flag = "OK" if abs(area_km2 - expected_area) < 0.5 and len(parts) == expected_parts else "差异"
        print(f"{stem}: {len(parts)} 个部件，面积 {area_km2:.3f} km²（期望 {expected_area} km² / {expected_parts} 部件）{flag}")
        if flag != "OK":
            problems.append(f"{stem} 面积或部件数与边界包说明不符")
        if expected_parts == 2:
            main, secondary = sorted(parts, key=lambda p: p.area, reverse=True)
            gap = main.distance(secondary) / 1000
            label = "飞地" if "boundary" in stem else "飞地缓冲片"
            print(f"  主体 {main.area / 1e6:.3f} km²，{label} {secondary.area / 1e6:.3f} km²，最近距离 {gap:.2f} km")

        rings = to_wgs84(parts)
        name = stem.replace("_gk38", "")
        collection = build_collection(rings, name, args.version)
        target = args.out / f"{name}_wgs84.geojson"
        target.write_text(json.dumps(collection, ensure_ascii=False), encoding="utf-8")
        lons = [x for ring in rings for x, _ in ring]
        lats = [y for ring in rings for _, y in ring]
        print(f"  → {target.name}（{len(rings)} 个要素，{target.stat().st_size / 1024:.0f} KB）")
        print(f"  bbox {min(lons):.5f},{min(lats):.5f} – {max(lons):.5f},{max(lats):.5f}")

    if problems:
        print("\n需人工确认：")
        for item in problems:
            print(f"  - {item}")
        return 1
    print("\n边界转换完成，面积与部件数均与边界包说明一致。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
