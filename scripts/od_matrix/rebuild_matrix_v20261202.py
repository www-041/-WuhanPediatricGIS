# -*- coding: utf-8 -*-
"""
按 2026-12-02 交付版输入重算 OD 矩阵（142 人口点 x 147 医院）

输入：
  - 路网  roads_feidi/roads_merged_wuchang_feidi_gbk.shp（定版 5 km，EPSG:4547）
  - 起点  incoming/pop_20261202/population_points_gk38.csv（142 格，已含投影坐标）
  - 终点  points/facilities_4547.shp（147 家，坐标已核与 hospitals.csv 零差异）

输出（全部为新文件，不覆盖任何既有交付件）：
  - matrix_v20261202.csv            142 x 147 = 20,874 行
  - review/snap_diagnostics_v20261202.csv   289 点接入诊断
  - review/matrix_v20261202_summary.json    统计与自检

口径与 build_distance_matrix.py 一致：弧段挂点、主连通分量、有向 Dijkstra、米制。
distance_m 不含起终点到路网的接入距离（网络内净距离）。
"""
import argparse
import csv
import json
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import shapefile

sys.path.insert(0, ".")
import build_distance_matrix as B

BASE = Path(".")
ROAD_SHP = BASE / "roads_feidi" / "roads_merged_wuchang_feidi_gbk.shp"
POP_CSV = BASE / "incoming" / "pop_20261202" / "population_points_gk38.csv"
FAC_SHP = BASE / "points" / "facilities_4547.shp"
OUT_MATRIX = BASE / "matrix_v20261202.csv"
OUT_SNAP = BASE / "review" / "snap_diagnostics_v20261202.csv"
OUT_SUM = BASE / "review" / "matrix_v20261202_summary.json"

INF = float("inf")


def load_pop_points():
    pts = []
    for r in csv.DictReader(open(POP_CSV, encoding="utf-8-sig")):
        pts.append({
            "id": r["grid_id"],
            "x": float(r["x_gk"]),
            "y": float(r["y_gk"]),
            "pop": float(r["pop_0_14"]),
            "district": r["district"],
        })
    return pts


def load_fac_points():
    facs = []
    r = shapefile.Reader(str(FAC_SHP), encoding="gbk")
    for rec, shp in zip(r.records(), r.shapes()):
        facs.append({
            "id": rec["MID"],
            "x": shp.points[0][0],
            "y": shp.points[0][1],
            "name": rec["NAME"],
            "tier": rec["TIER"],
            "cat": rec["CAT"],
            "open14": rec["OPEN14"],
        })
    return facs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--multisnap", type=int, default=0, metavar="K",
                    help="吸附候选数：0=只用最近段（默认，与既有交付一致）；"
                         "K=每点保留前 K 个候选段，OD 取 KxK 组合最小值。"
                         "输出文件名会自动加 _multisnapK 后缀，不覆盖正式矩阵。")
    ap.add_argument("--allow-bt-snap", action="store_true",
                    help="允许点吸附到隧道/桥梁段。默认禁止：隧道与跨江大桥中途无出入口，"
                         "把起点/终点吸到设施中段等于让其从设施内部出发，"
                         "会系统性低估距离（C1/C2 曾因此偏短 30%%）。")
    args = ap.parse_args()
    suffix = f"_multisnap{args.multisnap}" if args.multisnap > 0 else ""
    if args.allow_bt_snap:
        suffix += "_allowbt"
    out_matrix = OUT_MATRIX.with_name(OUT_MATRIX.stem + suffix + OUT_MATRIX.suffix)
    out_snap = OUT_SNAP.with_name(OUT_SNAP.stem + suffix + OUT_SNAP.suffix)
    out_sum = OUT_SUM.with_name(OUT_SUM.stem + suffix + OUT_SUM.suffix)

    t0 = time.time()
    print("=" * 72)
    print("OD 矩阵重算（2026-12-02 输入版）")
    print("=" * 72)

    segs, rs = B.load_roads(ROAD_SHP)
    seg_len = [((sg["bx"] - sg["ax"]) ** 2 + (sg["by"] - sg["ay"]) ** 2) ** 0.5
               for sg in segs]
    total_km = sum(seg_len) / 1000.0
    print(f"[1/5] 路网  {rs['lines']:,} 条 / {rs['segments']:,} 段 / "
          f"{total_km:,.1f} km")

    ax, ay, bx, by = B.build_arrays(segs)
    mask = B.main_component_mask(segs)
    pins = B.compute_endpoint_pins(segs)
    print(f"      主连通分量 {int(mask.sum()):,} 段 | 端点钉 {len(pins):,}")

    # 吸附目标排除桥隧：隧道/跨江大桥中途无出入口，吸到中段会让起点落在设施内部，
    # 系统性压低距离。只影响"落到哪条路"，桥隧本身仍可通行。
    n_bt = 0
    if not args.allow_bt_snap:
        bt = np.fromiter(
            (bool(s.get("is_bt", False)) or ("隧道" in (s.get("name") or ""))
             for s in segs), dtype=bool, count=len(segs))
        n_bt = int(bt.sum())
        mask = mask & ~bt
        print(f"      禁吸桥隧 {n_bt:,} 段（含按名称补漏标的隧道段）"
              f" | 可吸附 {int(mask.sum()):,}/{len(segs):,}")
    else:
        print("      允许吸附桥隧段（--allow-bt-snap）")

    pops = load_pop_points()
    facs = load_fac_points()
    print(f"[2/5] 起点 {len(pops)} 格（人口 {sum(p['pop'] for p in pops):,.1f}）"
          f" | 终点 {len(facs)} 家")

    ps = [{"id": p["id"], "x": p["x"], "y": p["y"]} for p in pops]
    fs = [{"id": f["id"], "x": f["x"], "y": f["y"]} for f in facs]
    if args.multisnap > 0:
        cp = B.snap_candidates(ps, ax, ay, bx, by, mask, k=args.multisnap)
        cf = B.snap_candidates(fs, ax, ay, bx, by, mask, k=args.multisnap)
        sn_p = [c[0] for c in cp]
        sn_f = [c[0] for c in cf]
        print(f"      吸附口径 multisnap K={args.multisnap}"
              f"（格点 {sum(1 for c in cp if len(c) > 1)}/{len(cp)}、"
              f"医院 {sum(1 for c in cf if len(c) > 1)}/{len(cf)} 有多个候选）")
    else:
        cp = cf = None
        sn_p = B.snap_points(ps, ax, ay, bx, by, mask)
        sn_f = B.snap_points(fs, ax, ay, bx, by, mask)
    print(f"[3/5] 挂点完成  起点中位 {sorted(s['dist'] for s in sn_p)[len(sn_p)//2]:.1f} m"
          f" | 终点中位 {sorted(s['dist'] for s in sn_f)[len(sn_f)//2]:.1f} m")

    if cp is not None:
        snaps = [(f"P:{p['id']}#{j}", s) for p, cs in zip(pops, cp)
                 for j, s in enumerate(cs)]
        snaps += [(f"F:{f['id']}#{j}", s) for f, cs in zip(facs, cf)
                  for j, s in enumerate(cs)]
    else:
        snaps = [(f"P:{i}", s) for i, s in zip([p["id"] for p in pops], sn_p)]
        snaps += [(f"F:{i}", s) for i, s in zip([f["id"] for f in facs], sn_f)]
    adj, n_v, vmap, em, i2k = B.build_graph(segs, snaps, pins)
    print(f"      图 {n_v:,} 结点 / {len(em):,} 有向边")

    print(f"[4/5] Dijkstra {len(pops)} 次 ...")
    rows = []
    reach = 0
    fac_nodes = None
    if cf is not None:
        fac_nodes = [[vmap[f"F:{f['id']}#{j}"]["node"] for j in range(len(cf[fi]))]
                     for fi, f in enumerate(facs)]
    for k, p in enumerate(pops, 1):
        if cp is not None:
            ds = [B.dijkstra(adj, vmap[f"P:{p['id']}#{j}"]["node"], n_v)
                  for j in range(len(cp[k - 1]))]
        else:
            ds = [B.dijkstra(adj, vmap[f"P:{p['id']}"]["node"], n_v)]
        for fi, f in enumerate(facs):
            if fac_nodes is not None:
                dist = min((d[n] for d in ds for n in fac_nodes[fi]), default=INF)
            else:
                dist = ds[0][vmap[f"F:{f['id']}"]["node"]]
            ok = dist != INF
            reach += ok
            rows.append({
                "grid_id": p["id"],
                "facility_id": f["id"],
                "distance_m": str(int(round(dist))) if ok else "",
                "route_status": "reachable" if ok else "unreachable",
            })
        if k % 20 == 0 or k == len(pops):
            print(f"      {k}/{len(pops)}  已完成 {len(rows):,} 行  "
                  f"({time.time()-t0:.1f}s)")

    print(f"[5/5] 写出 ...")
    out_matrix.parent.mkdir(parents=True, exist_ok=True)
    with open(out_matrix, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["grid_id", "facility_id",
                                           "distance_m", "route_status"])
        w.writeheader()
        w.writerows(rows)

    snap_rows = []
    for (p, s) in zip(pops, sn_p):
        snap_rows.append({
            "entity_id": p["id"], "entity_type": "population",
            "x": f"{p['x']:.2f}", "y": f"{p['y']:.2f}",
            "snap_x": f"{s['cx']:.2f}", "snap_y": f"{s['cy']:.2f}",
            "snap_dist_m": f"{s['dist']:.2f}",
            "within_tol": "1" if s["dist"] <= B.SNAP_TOL_M else "0",
            "seg_index": s.get("seg", ""),
            "nearest_name": segs[s["seg"]]["name"] if "seg" in s else "",
            "nearest_fclass": segs[s["seg"]]["fclass"] if "seg" in s else "",
        })
    for (f, s) in zip(facs, sn_f):
        snap_rows.append({
            "entity_id": f["id"], "entity_type": "facility",
            "x": f"{f['x']:.2f}", "y": f"{f['y']:.2f}",
            "snap_x": f"{s['cx']:.2f}", "snap_y": f"{s['cy']:.2f}",
            "snap_dist_m": f"{s['dist']:.2f}",
            "within_tol": "1" if s["dist"] <= B.SNAP_TOL_M else "0",
            "seg_index": s.get("seg", ""),
            "nearest_name": segs[s["seg"]]["name"] if "seg" in s else "",
            "nearest_fclass": segs[s["seg"]]["fclass"] if "seg" in s else "",
        })
    out_snap.parent.mkdir(parents=True, exist_ok=True)
    with open(out_snap, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(snap_rows[0].keys()))
        w.writeheader()
        w.writerows(snap_rows)

    st = Counter(r["route_status"] for r in rows)
    unreach_fac = Counter(r["facility_id"] for r in rows
                          if r["route_status"] == "unreachable")
    unreach_pop = Counter(r["grid_id"] for r in rows
                          if r["route_status"] == "unreachable")
    dists = [int(r["distance_m"]) for r in rows if r["distance_m"]]
    summary = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "road_network": str(ROAD_SHP),
        "road_segments": rs["segments"],
        "road_km": round(total_km, 2),
        "population_source": str(POP_CSV),
        "population_points": len(pops),
        "population_total": round(sum(p["pop"] for p in pops), 2),
        "facility_source": str(FAC_SHP),
        "facilities": len(facs),
        "pairs": len(rows),
        "reachable": st["reachable"],
        "unreachable": st["unreachable"],
        "distance_m_includes_snap": False,
        "snap_tolerance_m": B.SNAP_TOL_M,
        "snap_exclude_bridge_tunnel": not args.allow_bt_snap,
        "snap_excluded_segments": n_bt,
        "multisnap_k": args.multisnap,
        "graph_nodes": n_v,
        "graph_edges": len(em),
        "distance_m": {
            "min": min(dists) if dists else None,
            "max": max(dists) if dists else None,
            "median": sorted(dists)[len(dists) // 2] if dists else None,
            "mean": round(sum(dists) / len(dists), 1) if dists else None,
        },
        "all_unreachable_facilities": sorted(k for k, v in unreach_fac.items()
                                             if v == len(pops)),
        "partial_unreachable_facilities": {k: v for k, v in sorted(
            unreach_fac.items()) if v < len(pops)},
        "all_unreachable_pops": sorted(k for k, v in unreach_pop.items()
                                       if v == len(facs)),
        "enclave_pops": sorted(k for k, v in unreach_pop.items()
                               if v == len(facs) - 6),
        "enclave_reachable_facilities": sorted(
            {r["facility_id"] for r in rows
             if unreach_pop.get(r["grid_id"]) == len(facs) - 6
             and r["route_status"] == "reachable"}),
        "snap_over_tolerance": [
            (s["entity_id"], s["entity_type"], float(s["snap_dist_m"]))
            for s in snap_rows if s["within_tol"] == "0"
        ],
        "elapsed_s": round(time.time() - t0, 1),
    }
    out_sum.write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                       encoding="utf-8")

    print()
    print("=" * 72)
    print(f"完成  {len(rows):,} 行 | reachable {st['reachable']:,} | "
          f"unreachable {st['unreachable']:,}")
    print(f"距离 中位 {summary['distance_m']['median']:,} m | "
          f"最大 {summary['distance_m']['max']:,} m")
    print(f"矩阵  {out_matrix}")
    print(f"诊断  {out_snap}")
    print(f"摘要  {out_sum}")
    print(f"用时  {summary['elapsed_s']} s")
    print("=" * 72)


if __name__ == "__main__":
    main()
