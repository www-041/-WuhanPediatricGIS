"""导出武昌区边界交付包（供 A/B/C 组共用）。

把 B01 边界包（EPSG:4547 米制）整理成两组文件：

  1. WGS84 GeoJSON —— 网页、OpenLayers、跨组交换用，无 crs 成员
  2. EPSG:4547 Shapefile —— MapGIS、ArcGIS 导入用，附 .prj

图层：
  wuchang_boundary        武昌区行政边界（双部件：主体 + 石洞街道飞地）
  research_zone_5km       5 km 研究范围（外扩缓冲，2 部件）
  ring_band_0_2km         紧邻带（边界外 0–2 km）
  ring_band_2_5km         周边带（边界外 2–5 km）

缓冲带是**真实面几何**，不是制图时用的等宽描边。图上那两条带是为了不引入
缓冲几何而用线宽模拟的，不能当作分析图层使用。

用法：
    python scripts/export_boundary_package.py
    python scripts/export_boundary_package.py --src data/raw/boundary_2026-12-02 \\
        --out data/processed/boundary_v2026-12-02 --tolerance 1.0
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import shapefile  # pyshp
from pyproj import Transformer
import numpy as np
from shapely import transform as shp_map
from shapely.geometry import MultiPolygon, mapping
from shapely.ops import unary_union

#: 边界包自带的坐标系（CGCS2000 3 度带 CM 114°E，米制）
SRC_EPSG = 4547
DST_EPSG = 4326

#: 面积核对基准（km²），与边界包 README 一致
EXPECTED_BOUNDARY_KM2 = 100.175
EXPECTED_ZONE_KM2 = 561.792


def read_parts(path: Path) -> list:
    """读取 shapefile 的每个环，返回彼此独立的部件（不外接、不合并）。

    边界包是「单要素 + 2 个环」（主体与飞地互不相交），若在此处做 union
    会得到一个 MultiPolygon，下游按部件取飞地时就会失手，因此逐环返回。
    若某环被另一环完全包含，则按内环（洞）处理，不单独成为部件。
    """
    from shapely.geometry import Polygon

    reader = shapefile.Reader(str(path))
    polygons = []
    for item in reader.shapes():
        points = item.points
        starts = list(item.parts) + [len(points)]
        for i in range(len(starts) - 1):
            ring = [(float(x), float(y)) for x, y in points[starts[i] : starts[i + 1]]]
            if len(ring) < 4:
                continue
            polygon = Polygon(ring)
            if not polygon.is_valid:
                polygon = polygon.buffer(0)
            if polygon.is_empty:
                continue
            polygons.append(polygon)

    # 被其他环包含的视为洞，不单独成部件
    parts = [
        polygon
        for polygon in polygons
        if not any(other is not polygon and other.contains(polygon) for other in polygons)
    ]
    if not parts:
        raise ValueError(f"{path.name} 没有可用的面要素")
    return parts


def to_wgs84(geom, transformer):
    """按坐标数组批量反算，避免 shapely.ops.transform 的弃用告警。"""

    def apply(coords):
        x, y = transformer.transform(coords[:, 0], coords[:, 1])
        return np.column_stack([x, y])

    return shp_map(geom, apply)


def write_geojson(path: Path, name: str, records: list[tuple[dict, object]]) -> None:
    features = [
        {"type": "Feature", "properties": props, "geometry": mapping(geom)}
        for props, geom in records
    ]
    payload = {"type": "FeatureCollection", "name": name, "features": features}
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    print(f"  → {path.name}（{len(features)} 个要素，{path.stat().st_size / 1024:.0f} KB）")


def write_shapefile(path: Path, records: list[tuple[dict, object]], prj_text: str) -> None:
    """写出 EPSG:4547 面 shapefile，字段名保持 ≤10 字符。"""
    fields = list(records[0][0].keys())
    with shapefile.Writer(str(path.with_suffix("")), shapeType=shapefile.POLYGON) as writer:
        for field in fields:
            writer.field(field, "C", size=48)
        for props, geom in records:
            polygons = list(geom.geoms) if isinstance(geom, MultiPolygon) else [geom]
            parts = []
            for polygon in polygons:
                parts.append([(float(x), float(y)) for x, y in polygon.exterior.coords])
                for ring in polygon.interiors:
                    parts.append([(float(x), float(y)) for x, y in ring.coords])
            writer.poly(parts)
            writer.record(*[str(props[field]) for field in fields])
    path.with_suffix(".prj").write_text(prj_text, encoding="utf-8")
    total = sum(p.stat().st_size for p in path.parent.glob(f"{path.stem}.*"))
    print(f"  → {path.name}（{len(records)} 个要素，含 shx/dbf/prj，共 {total / 1024:.0f} KB）")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", type=Path, default=Path("data/raw/boundary_2026-12-02"))
    parser.add_argument("--out", type=Path, default=Path("data/processed/boundary_v2026-12-02"))
    parser.add_argument(
        "--tolerance",
        type=float,
        default=1.0,
        help="缓冲带简化容差（米）。0 表示不简化；1 m 对视图无影响，可把顶点数降一个量级",
    )
    args = parser.parse_args()

    src = args.src
    out = args.out
    out.mkdir(parents=True, exist_ok=True)

    boundary_shp = src / "wuchang_boundary_gk38.shp"
    zone_shp = src / "research_zone_5km_gk38.shp"
    for path in (boundary_shp, zone_shp):
        if not path.is_file():
            raise SystemExit(f"缺边界文件：{path}")

    prj_text = (src / "wuchang_boundary_gk38.prj").read_text(encoding="utf-8")
    to_4326 = Transformer.from_crs(SRC_EPSG, DST_EPSG, always_xy=True)

    # ---------------------------------------------------------- 行政边界
    parts = read_parts(boundary_shp)
    parts.sort(key=lambda polygon: polygon.area, reverse=True)
    union = unary_union(parts)
    area_km2 = union.area / 1e6
    if abs(area_km2 - EXPECTED_BOUNDARY_KM2) > 0.01:
        raise SystemExit(f"边界面积 {area_km2:.3f} km² 与基准 {EXPECTED_BOUNDARY_KM2} 不符")
    labels = ["主体", "石洞街道飞地"] if len(parts) == 2 else [f"部件{i + 1}" for i in range(len(parts))]
    boundary_records = [
        (
            {
                "name": "武昌区",
                "part": labels[i] if i < len(labels) else f"部件{i + 1}",
                "area_km2": round(polygon.area / 1e6, 3),
                "epsg": SRC_EPSG,
            },
            polygon,
        )
        for i, polygon in enumerate(parts)
    ]
    print(f"行政边界：{len(parts)} 个部件，合计 {area_km2:.3f} km²")

    # ---------------------------------------------------------- 研究范围
    zone_parts = read_parts(zone_shp)
    zone_area = unary_union(zone_parts).area / 1e6
    if abs(zone_area - EXPECTED_ZONE_KM2) > 0.5:
        raise SystemExit(f"研究范围面积 {zone_area:.3f} km² 与基准 {EXPECTED_ZONE_KM2} 不符")
    zone_records = [
        ({"name": "研究区5km", "part": f"部件{i + 1}", "area_km2": round(p.area / 1e6, 3)}, p)
        for i, p in enumerate(zone_parts)
    ]

    # ---------------------------------------------------------- 圈层缓冲带
    inner = union.buffer(2000)
    outer = union.buffer(5000)
    band_02 = inner.difference(union)
    band_25 = outer.difference(inner)

    def bands(geom, tag: str, inner_m: int, outer_m: int) -> list[tuple[dict, object]]:
        polygons = list(geom.geoms) if isinstance(geom, MultiPolygon) else [geom]
        if args.tolerance > 0:
            polygons = [p.simplify(args.tolerance) for p in polygons]
        polygons = [p for p in polygons if not p.is_empty]
        polygons.sort(key=lambda p: p.area, reverse=True)
        return [
            (
                {
                    "band": tag,
                    "inner_m": inner_m,
                    "outer_m": outer_m,
                    "part": f"部件{i + 1}",
                    "area_km2": round(p.area / 1e6, 3),
                },
                p,
            )
            for i, p in enumerate(polygons)
        ]

    band_02_records = bands(band_02, "0-2km", 0, 2000)
    band_25_records = bands(band_25, "2-5km", 2000, 5000)
    print(
        f"缓冲带：0–2 km {len(band_02_records)} 片 / {sum(r[0]['area_km2'] for r in band_02_records):.2f} km²；"
        f"2–5 km {len(band_25_records)} 片 / {sum(r[0]['area_km2'] for r in band_25_records):.2f} km²"
    )

    # ---------------------------------------------------------- 写 WGS84
    print("WGS84 GeoJSON：")
    layer_specs = [
        ("wuchang_boundary", "武昌区行政边界", boundary_records),
        ("research_zone_5km", "研究区 5 km 范围", zone_records),
        ("ring_band_0_2km", "紧邻带 0-2km", band_02_records),
        ("ring_band_2_5km", "周边带 2-5km", band_25_records),
    ]
    for stem, title, records in layer_specs:
        converted = [(props, to_wgs84(geom, to_4326)) for props, geom in records]
        write_geojson(out / f"{stem}_wgs84.geojson", title, converted)

    # ---------------------------------------------------------- 写 4547
    print(f"EPSG:{SRC_EPSG} Shapefile：")
    for stem, _title, records in layer_specs:
        write_shapefile(out / f"{stem}_gk38.shp", records, prj_text)

    # 原始 shapefile 一并留档，避免有人再去找旧的主环版本
    legacy = out / "source_shp"
    legacy.mkdir(exist_ok=True)
    for pattern in ("wuchang_boundary_gk38.*", "research_zone_5km_gk38.*"):
        for path in src.glob(pattern):
            shutil.copy2(path, legacy / path.name)

    # ---------------------------------------------------------- 清单
    files = []
    for path in sorted(out.rglob("*")):
        if path.is_file() and path.name != "manifest.json":
            files.append(
                {
                    "file": str(path.relative_to(out)).replace("\\", "/"),
                    "bytes": path.stat().st_size,
                    "sha256": sha256(path),
                }
            )
    manifest = {
        "package": "boundary_v2026-12-02",
        "owner": "B01 赵新雨（边界）／A01 张文煊（转换与打包）",
        "source": "06_给A组_边界包（2026-12-02）",
        "license": "ODbL（底层为 OSM hubei-261018-free）",
        "analysis_crs": f"EPSG:{SRC_EPSG}",
        "display_crs": f"EPSG:{DST_EPSG}",
        "study_area_km2": round(area_km2, 3),
        "research_zone_km2": round(zone_area, 3),
        "parts": len(parts),
        "files": files,
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"\n输出目录：{out}")
    print(f"文件 {len(files)} 个，清单已写入 manifest.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
