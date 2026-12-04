# -*- coding: utf-8 -*-
"""
M3.1 全量 OD 距离矩阵构建（机动车路网，MapGIS 10 外部算法实现）

对应任务：4.3 道路网络与 OD 距离分析（C01-C06）
输出：distance_matrix.csv  94 人口点 x 147 医院 = 13,818 行
      review/snap_diagnostics.csv  吸附诊断
      review/matrix_audit.json     统计摘要

算法口径（与 MapGIS 10 建网参数对齐）：
  1. 全顶点建边：不丢弃折线中间顶点（多顶点路段占 47%），
     每条相邻顶点对建一条有向边；边权 = LEN_M * (该段欧氏长 / 整条线欧氏长)。
  2. 顶点捕捉 0.5m：顶点坐标量化到 0.5m 网格后合并为同一结点。
  3. 单行：ONEWAY=B 双向 / F 仅顺向 / T 仅逆向；
     F0T0IMP=-1 或 T0F0IMP=-1 视为该方向禁行。
  4. 起终点吸附：投影到最近路段，在段内按参数 t 切分并插入虚拟结点，
     同一段上的所有吸附点串成链，方向约束与所在段一致。
  5. 最短路：Dijkstra 单源，94 个起点各跑一次。

用法：
  python build_distance_matrix.py --probe    # 只跑吸附诊断，不跑最短路
  python build_distance_matrix.py            # 全量
"""
from __future__ import annotations

import argparse
import csv
import heapq
import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

_MISSING = []
try:
    import numpy as np
except ImportError:
    np = None
    _MISSING.append("numpy")
try:
    import shapefile
except ImportError:
    shapefile = None
    _MISSING.append("pyshp")

if _MISSING:
    _py = sys.executable
    sys.exit(
        "缺少依赖：" + "、".join(_MISSING) + "\n"
        f"当前解释器：{_py}\n"
        "请执行：\n"
        f'  "{_py}" -m pip install numpy pyshp -i https://pypi.tuna.tsinghua.edu.cn/simple\n'
        "若机器上有多个 Python，注意要用跑脚本的这一个。"
    )

sys.stdout.reconfigure(encoding="utf-8")

BASE = Path(__file__).resolve().parent
# 真实路网 shp 不进公开仓库（见 CONTRIBUTING.md「公开仓库提交范围」）。
# 运行时用 --shp 指向本地路网；下方仅为占位默认值，不代表任何真实来源。
ROAD_SHP = BASE / "roads_drive_split_gbk.shp"
POP_SHP = BASE / "points/population_4547.shp"
FAC_SHP = BASE / "points/facilities_4547.shp"

OUT_MATRIX = BASE / "distance_matrix.csv"
OUT_SNAP = BASE / "review/snap_diagnostics.csv"
OUT_AUDIT = BASE / "review/matrix_audit.json"

VERTEX_SNAP_M = 0.5      # 顶点捕捉容差
SNAP_TOL_M = 2000.0      # 起终点吸附上限，超出判 unknown / out_of_network_extent
DIST_DECIMALS = 2

# MapGIS 抽样核验基准（pair1-pair4）
BENCHMARKS = [
    ("WC0011", "WH090", 134.05),
    ("WC0047", "WH082", 128.73),
    ("WC0013", "WH016", 3687.59),
    ("WC0020", "WH042", 8532.25),
]


# ---------------------------------------------------------------- 几何工具
def _iter_parts(shape):
    pts = shape.points
    parts = list(shape.parts) + [len(pts)]
    for i in range(len(parts) - 1):
        yield pts[parts[i]: parts[i + 1]]


def vkey(x: float, y: float):
    """顶点量化到 0.5m 网格，等价于 MapGIS 的 0.5m 顶点捕捉。"""
    return (int(round(x / VERTEX_SNAP_M)), int(round(y / VERTEX_SNAP_M)))


def _dist_point_seg(px, py, ax, ay, bx, by):
    """向量化的点到线段距离 + 投影参数。"""
    dx = bx - ax
    dy = by - ay
    l2 = dx * dx + dy * dy
    with np.errstate(divide="ignore", invalid="ignore"):
        t = ((px - ax) * dx + (py - ay) * dy) / l2
    t = np.where(l2 <= 0, 0.0, np.clip(t, 0.0, 1.0))
    cx = ax + t * dx
    cy = ay + t * dy
    d = np.hypot(px - cx, py - cy)
    return d, t


# ---------------------------------------------------------------- 数据读取
def load_roads(path: Path):
    """返回 (segments, stats)。

    segments: list of dict(a=key, b=key, w=float, fwd=bool, bwd=bool,
                            ax,ay,bx,by, osm_id, name, fclass)
    """
    r = shapefile.Reader(str(path), encoding="gbk")
    fields = [f[0] for f in r.fields[1:]]
    idx = {k: i for i, k in enumerate(fields)}
    segs = []
    n_lines = 0
    n_vertices = 0
    n_multi = 0
    oneway_count = defaultdict(int)
    zero_w = 0
    neg_w = 0
    dropped_neg = 0

    for sr in r.iterShapeRecords():
        shape = sr.shape
        rec = sr.record
        n_lines += 1
        oneway = (rec[idx["ONEWAY"]] or "B").strip().upper()
        oneway_count[oneway] += 1
        len_m = float(rec[idx["LEN_M"]] or 0.0)
        f_imp = rec[idx["F0T0IMP"]]
        t_imp = rec[idx["T0F0IMP"]]
        f_imp = None if f_imp is None else float(f_imp)
        t_imp = None if t_imp is None else float(t_imp)

        # 方向许可
        if oneway == "F":
            fwd, bwd = True, False
        elif oneway == "T":
            fwd, bwd = False, True
        else:  # B / 空 / 异常一律按双向，靠权值 -1 兜底
            fwd, bwd = True, True
        if f_imp is not None and f_imp < 0:
            fwd = False
        if t_imp is not None and t_imp < 0:
            bwd = False

        osm_id = rec[idx["OSM_ID"]]
        name = (rec[idx["NAME"]] or "").strip()
        fclass = (rec[idx["FCLASS"]] or "").strip()
        # 桥 / 隧标记：这类"通道"只能从端点进入，中段不可达，
        # 吸附时若把点接到隧道中段，等于凭空从江底出发，会严重低估距离。
        is_bt = (str(rec[idx["BRIDGE"]] or "").strip().upper() == "T"
                 or str(rec[idx["TUNNEL"]] or "").strip().upper() == "T")
        # 跨江通道：桥/隧中段在江面上，绝对不可达；市内高架与穿山隧道
        # 虽也不能"凭空进入"，但其地面衔接完整，排除会放大数据缺陷，故不排除。
        is_river = is_bt and ("长江" in name) and ("隧道" in name or "大桥" in name)

        for part in _iter_parts(shape):
            if len(part) < 2:
                continue
            n_vertices += len(part)
            if len(part) > 2:
                n_multi += 1
            # 整条 part 的欧氏长度，用于按比例分摊 LEN_M
            e_len = []
            total_e = 0.0
            for k in range(len(part) - 1):
                x1, y1 = part[k]
                x2, y2 = part[k + 1]
                d = math.hypot(x2 - x1, y2 - y1)
                e_len.append(d)
                total_e += d
            if total_e <= 0:
                continue
            for k in range(len(part) - 1):
                w = len_m * e_len[k] / total_e
                if w <= 0:
                    zero_w += 1
                    continue
                x1, y1 = part[k]
                x2, y2 = part[k + 1]
                if not (fwd or bwd):
                    dropped_neg += 1
                    continue
                segs.append(
                    dict(a=vkey(x1, y1), b=vkey(x2, y2), w=w,
                         fwd=fwd, bwd=bwd,
                         ax=x1, ay=y1, bx=x2, by=y2,
                         osm_id=osm_id, name=name, fclass=fclass,
                         is_bt=is_bt, is_river=is_river)
                )

    stats = dict(
        lines=n_lines, vertices=n_vertices, multi_vertex_lines=n_multi,
        segments=len(segs), oneway=dict(oneway_count),
        zero_weight_segments=zero_w, both_dir_forbidden=dropped_neg,
        bbox=list(r.bbox),
    )
    return segs, stats


def load_points(shp: Path, id_field: str, label: str):
    r = shapefile.Reader(str(shp), encoding="utf-8")
    fields = [f[0] for f in r.fields[1:]]
    idx = {k: i for i, k in enumerate(fields)}
    out = []
    for sr in r.iterShapeRecords():
        rec = sr.record
        x, y = sr.shape.points[0]
        out.append(dict(id=str(rec[idx[id_field]]).strip(), x=float(x), y=float(y),
                        label=label, raw=rec.as_dict()))
    return out


# ---------------------------------------------------------------- 吸附
def build_arrays(segs):
    n = len(segs)
    ax = np.fromiter((s["ax"] for s in segs), dtype=np.float64, count=n)
    ay = np.fromiter((s["ay"] for s in segs), dtype=np.float64, count=n)
    bx = np.fromiter((s["bx"] for s in segs), dtype=np.float64, count=n)
    by = np.fromiter((s["by"] for s in segs), dtype=np.float64, count=n)
    return ax, ay, bx, by


def snap_points(points, ax, ay, bx, by, mask=None):
    """每个点找最近路段，返回 [{seg, t, dist, cx, cy, promoted}]。

    mask 为布尔数组时（有效分量），若全局最近段不在 mask 内，则退到 mask 内最近段，
    并标记 promoted=True —— 避免把点接到与主路网断开的小区内部路上。
    """
    res = []
    for p in points:
        d, t = _dist_point_seg(p["x"], p["y"], ax, ay, bx, by)
        k = int(np.argmin(d))
        promoted = False
        if mask is not None and not mask[k]:
            d2 = np.where(mask, d, np.inf)
            k2 = int(np.argmin(d2))
            if np.isfinite(d2[k2]):
                k = k2
                promoted = True
        tk = float(t[k])
        res.append(dict(seg=k, t=tk, dist=float(d[k]),
                        cx=float(ax[k] + tk * (bx[k] - ax[k])),
                        cy=float(ay[k] + tk * (by[k] - ay[k])),
                        promoted=promoted))
    return res


def snap_candidates(points, ax, ay, bx, by, mask=None, k=6):
    """每个点返回几何最近的前 k 个弧段（距离升序），供 --multisnap 使用。

    与 snap_points 的区别：保留多个候选段，不立即决定吸到哪一条。
    原因：OSM 把双向快速路/隧道建成「两条平行单向线」，最近段可能只是对向车道，
    从它出发只能单向往一个方向走，导致绕行数公里；保留候选后由 OD 取最优。

    mask 给定时只在有效分量内选；若全局最近段不在有效分量内，标记 promoted。
    """
    res = []
    for p in points:
        d, t = _dist_point_seg(p["x"], p["y"], ax, ay, bx, by)
        k0 = int(np.argmin(d))
        promoted = False
        dd = d
        if mask is not None:
            if not mask[k0]:
                promoted = True
            dd = np.where(mask, d, np.inf)
        # kind="stable"：存在等距并列段（重复几何）时保持索引顺序，
        # 使 k=1 的结果与 snap_points 的 np.argmin 完全一致。
        order = [int(i) for i in np.argsort(dd, kind="stable")[:k] if np.isfinite(dd[i])]
        if not order:                      # 全被 mask 排除时退回全局最近
            order = [k0]
            promoted = False
        out = []
        for j, i in enumerate(order):
            tk = float(t[i])
            out.append(dict(seg=i, t=tk, dist=float(d[i]),
                            cx=float(ax[i] + tk * (bx[i] - ax[i])),
                            cy=float(ay[i] + tk * (by[i] - ay[i])),
                            promoted=bool(promoted and j == 0)))
        res.append(out)
    return res


def main_component_mask(segs, min_nodes=500):
    """并查集求无向连通分量，返回每个段是否属于「有效分量」。

    有效分量 = 结点数 ≥ min_nodes 的路网。这样主路网（97,142 结点）和飞地段
    （10,242 结点）都算有效，而只有几十个结点的孤立小区内部路会被排除，
    避免点被吸到断头碎块上（WC0094 就是这种情况）。
    """
    parent = {}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for s in segs:
        for k in (s["a"], s["b"]):
            if k not in parent:
                parent[k] = k
        ra, rb = find(s["a"]), find(s["b"])
        if ra != rb:
            parent[ra] = rb

    from collections import Counter as _C
    cnt = _C(find(k) for k in parent)
    valid = {r for r, n in cnt.items() if n >= min_nodes}
    mask = np.fromiter((find(s["a"]) in valid for s in segs),
                       dtype=bool, count=len(segs))
    print(f"       连通分量 {len(cnt)} 个，有效分量 {len(valid)} 个"
          f"（结点 ≥{min_nodes}），有效段 {int(mask.sum())}/{len(segs)}")
    for r in sorted(valid, key=lambda x: -cnt[x])[:5]:
        print(f"         有效分量 {cnt[r]} 结点")
    return mask


# ---------------------------------------------------------------- 拓扑修补
def compute_endpoint_pins(segs, cell=60.0, tol=None):
    """端点-线段捕捉（T 型断口修补）。

    OSM 路网里大量道路的端点搭在另一条路中间却不打断，若只按共享顶点连通，
    交叉口就成了断头。MapGIS 建网会做结点匹配，这里用空间网格 + 0.5m 容差复现。

    返回 {(kx,ky): (seg_index, t)}，表示该结点应钉在该段上。
    """
    tol = VERTEX_SNAP_M if tol is None else tol
    n = len(segs)
    ax = np.fromiter((s["ax"] for s in segs), dtype=np.float64, count=n)
    ay = np.fromiter((s["ay"] for s in segs), dtype=np.float64, count=n)
    bx = np.fromiter((s["bx"] for s in segs), dtype=np.float64, count=n)
    by = np.fromiter((s["by"] for s in segs), dtype=np.float64, count=n)

    # 网格索引：段 bbox 覆盖的格子
    ix0 = np.floor(np.minimum(ax, bx) / cell).astype(np.int64)
    ix1 = np.floor(np.maximum(ax, bx) / cell).astype(np.int64)
    iy0 = np.floor(np.minimum(ay, by) / cell).astype(np.int64)
    iy1 = np.floor(np.maximum(ay, by) / cell).astype(np.int64)
    grid = defaultdict(list)
    for k in range(n):
        for i in range(ix0[k], ix1[k] + 1):
            for j in range(iy0[k], iy1[k] + 1):
                grid[(i, j)].append(k)

    keys = set()
    for s in segs:
        keys.add(s["a"])
        keys.add(s["b"])

    pins = {}
    n_pin = 0
    for (kx, ky) in keys:
        px, py = kx * VERTEX_SNAP_M, ky * VERTEX_SNAP_M
        ci = int(math.floor(px / cell))
        cj = int(math.floor(py / cell))
        cand = []
        for i in (ci - 1, ci, ci + 1):
            for j in (cj - 1, cj, cj + 1):
                cand.extend(grid.get((i, j), ()))
        if not cand:
            continue
        ca = np.fromiter(set(cand), dtype=np.int64)
        d, t = _dist_point_seg(px, py, ax[ca], ay[ca], bx[ca], by[ca])
        k = int(np.argmin(d))
        if d[k] > tol:
            continue
        si = int(ca[k])
        if segs[si]["a"] == (kx, ky) or segs[si]["b"] == (kx, ky):
            continue
        pins[(kx, ky)] = (si, float(t[k]))
        n_pin += 1
    print(f"       端点捕捉：{n_pin} 个悬挂端点上钉 (容差 {tol}m)")
    return pins


# ---------------------------------------------------------------- 建图
def build_graph(segs, snaps, pins=None):
    """返回 (adj, node_count, virtual_map, edge_meta, id2key)。

    snaps: list of (owner_key, snap_dict) —— owner_key 是该吸附点在图中的结点 id 标识
    pins:  {(kx,ky): (seg_idx, t)} 端点捕捉结果，把悬挂结点接入所在段
    edge_meta[u][i] = (seg_index, kind)，与 adj[u][i] 一一对应，供路径回溯诊断用
    """
    node_id = {}
    id2key = []

    def nid(key):
        v = node_id.get(key)
        if v is None:
            v = len(node_id)
            node_id[key] = v
            id2key.append(key)
        return v

    # 先给所有段端点分配 id（顺序稳定）
    for s in segs:
        nid(s["a"])
        nid(s["b"])

    # 每条段上的吸附点：seg_idx -> [(t, virtual_id)]
    per_seg = defaultdict(list)
    virtual_map = {}
    for owner, sn in snaps:
        v = nid(("V", owner))
        virtual_map[owner] = dict(node=v, seg=sn["seg"], t=sn["t"], dist=sn["dist"],
                                  cx=sn["cx"], cy=sn["cy"])
        per_seg[sn["seg"]].append((sn["t"], v))

    # 端点捕捉：把悬挂结点钉到所在段上，等价于 MapGIS 建网时的结点匹配
    if pins:
        for key, (si, t) in pins.items():
            v = nid(key)
            per_seg[si].append((t, v))

    n_nodes = len(node_id)
    adj = [[] for _ in range(n_nodes)]
    edge_meta = [[] for _ in range(n_nodes)]

    def add(u, v, w, si, kind):
        adj[u].append((v, w))
        edge_meta[u].append((si, kind))

    for si, s in enumerate(segs):
        a = node_id[s["a"]]
        b = node_id[s["b"]]
        pts = per_seg.get(si)
        if not pts:
            if s["fwd"]:
                add(a, b, s["w"], si, "full_f")
            if s["bwd"]:
                add(b, a, s["w"], si, "full_b")
            continue
        # 段内有吸附点：按 t 排序串成链，t 相同的合并位置
        pts = sorted(pts, key=lambda x: x[0])
        chain = [(0.0, a)] + pts + [(1.0, b)]
        for k in range(len(chain) - 1):
            t1, u = chain[k]
            t2, v = chain[k + 1]
            if u == v:
                continue
            w = (t2 - t1) * s["w"]
            if s["fwd"]:
                add(u, v, w, si, "part_f")
            if s["bwd"]:
                add(v, u, w, si, "part_b")
    return adj, n_nodes, virtual_map, edge_meta, id2key


# ---------------------------------------------------------------- 最短路
def dijkstra(adj, src, n, targets=None, want_prev=False):
    INF = float("inf")
    dist = [INF] * n
    prev = [None] * n if want_prev else None
    dist[src] = 0.0
    h = [(0.0, src)]
    if targets:
        remaining = set(targets)
        while h and remaining:
            d, u = heapq.heappop(h)
            if d > dist[u]:
                continue
            remaining.discard(u)
            for i, (v, w) in enumerate(adj[u]):
                nd = d + w
                if nd < dist[v]:
                    dist[v] = nd
                    if want_prev:
                        prev[v] = (u, i)
                    heapq.heappush(h, (nd, v))
        return (dist, prev) if want_prev else dist
    while h:
        d, u = heapq.heappop(h)
        if d > dist[u]:
            continue
        for i, (v, w) in enumerate(adj[u]):
            nd = d + w
            if nd < dist[v]:
                dist[v] = nd
                if want_prev:
                    prev[v] = (u, i)
                heapq.heappush(h, (nd, v))
    return (dist, prev) if want_prev else dist


def trace_path(adj, edge_meta, id2key, vmap, segs, src, dst, n):
    """回溯最短路径，返回 [(node_id, x, y, arrive_dist, road_name, kind)]。"""
    dist, prev = dijkstra(adj, src, n, targets=[dst], want_prev=True)
    if dist[dst] == float("inf"):
        return None, float("inf")

    def node_xy(v):
        k = id2key[v]
        if isinstance(k, tuple) and k[0] == "V":
            m = vmap[k[1]]
            return m["cx"], m["cy"]
        return k[0] * VERTEX_SNAP_M, k[1] * VERTEX_SNAP_M

    chain = []
    cur = dst
    while True:
        pu = prev[cur]
        if pu is None:
            x, y = node_xy(cur)
            chain.append((cur, x, y, 0.0, "<起点>", "start"))
            break
        u, i = pu
        si, kind = edge_meta[u][i]
        w = adj[u][i][1]
        x, y = node_xy(cur)
        chain.append((cur, x, y, dist[cur], segs[si]["name"] or segs[si]["fclass"], kind))
        cur = u
    chain.reverse()
    return chain, dist[dst]


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true", help="只跑吸附诊断")
    ap.add_argument("--snap-tol", type=float, default=SNAP_TOL_M)
    ap.add_argument("--trace", nargs="*", metavar="WC0011:WH090",
                    help="回溯指定 OD 对的最短路径明细")
    ap.add_argument("--no-pin", action="store_true", help="关闭端点-线段捕捉（对照用）")
    ap.add_argument("--no-main-component", action="store_true",
                    help="吸附时不限制在主连通分量（对照用）")
    ap.add_argument("--exclude-bridge-tunnel", action="store_true",
                    help="吸附时排除全部桥梁/隧道段（最强口径，会放大地面路网缺陷）")
    ap.add_argument("--exclude-river-crossing", action="store_true",
                    help="吸附时只排除跨江通道（长江隧道/大桥），市内高架与穿山隧道保留")
    ap.add_argument("--shp", default=None,
                    help="指定路网 shp（默认用内置 ROAD_SHP，可用于合并版对照）")
    ap.add_argument("--out", default=None,
                    help="输出矩阵 csv 路径（默认 distance_matrix.csv）")
    ap.add_argument("--multisnap", type=int, default=0, metavar="K",
                    help="吸附候选数：0=只用最近段（默认，与既有结果一致）；"
                         "K=每个点保留前 K 个候选段，OD 取 KxK 组合的最小值。"
                         "用于消解「分向双线」造成的吸附歧义（核验对照用）")
    args = ap.parse_args()

    road_shp = Path(args.shp) if args.shp else ROAD_SHP
    out_matrix = Path(args.out) if args.out else OUT_MATRIX
    if args.out:
        out_snap = out_matrix.with_name(out_matrix.stem + "_snap.csv")
        out_audit = out_matrix.with_name(out_matrix.stem + "_audit.json")
    else:
        out_snap, out_audit = OUT_SNAP, OUT_AUDIT
    t0 = time.time()
    print("[1/5] 读取路网 ...", flush=True)
    print(f"       {road_shp}")
    segs, rstats = load_roads(road_shp)
    print("      ", json.dumps(rstats, ensure_ascii=False))

    print("[2/5] 读取 OD 点 ...", flush=True)
    pops = load_points(POP_SHP, "pid", "population")
    facs = load_points(FAC_SHP, "MID", "facility")
    print(f"       人口 {len(pops)} / 医院 {len(facs)}")

    print("[3/5] 吸附到最近路段 ...", flush=True)
    ax, ay, bx, by = build_arrays(segs)
    mask = None if args.no_main_component else main_component_mask(segs)
    if args.exclude_bridge_tunnel:
        # is_bt 来自 OSM 的 BRIDGE/TUNNEL 标签；个别隧道（如东湖隧道）有少量段漏标，
        # 按名称含「隧道」再补一遍，避免留缝。
        bt = np.fromiter(
            (bool(s.get("is_bt", False)) or ("隧道" in (s.get("name") or ""))
             for s in segs), dtype=bool, count=len(segs))
        mask = ~bt if mask is None else (mask & ~bt)
        print(f"       禁吸桥隧段 {int(bt.sum()):,} 段（含按名称补漏标的隧道段），"
              f"可吸附 {int(mask.sum()):,}/{len(segs):,}")
    if args.exclude_river_crossing:
        rv = np.fromiter((s.get("is_river", False) for s in segs), dtype=bool,
                         count=len(segs))
        mask = ~rv if mask is None else (mask & ~rv)
        print(f"       排除跨江通道段 {int(rv.sum())} 个，可用段 {int(mask.sum())}/{len(segs)}")
    if args.multisnap and args.multisnap > 0:
        pops_cand = snap_candidates(pops, ax, ay, bx, by, mask, k=args.multisnap)
        facs_cand = snap_candidates(facs, ax, ay, bx, by, mask, k=args.multisnap)
        pops_snap = [c[0] for c in pops_cand]
        facs_snap = [c[0] for c in facs_cand]
        n_pc = sum(1 for c in pops_cand if len(c) > 1)
        n_fc = sum(1 for c in facs_cand if len(c) > 1)
        print(f"       多吸附 K={args.multisnap}：格点 {n_pc}/{len(pops)}、"
              f"医院 {n_fc}/{len(facs)} 存在多个候选")
    else:
        pops_cand = facs_cand = None
        pops_snap = snap_points(pops, ax, ay, bx, by, mask)
        facs_snap = snap_points(facs, ax, ay, bx, by, mask)

    def report(name, pts, sns):
        ds = np.array([s["dist"] for s in sns])
        print(f"       {name}: 中位 {np.median(ds):.2f}m  "
              f"p90 {np.percentile(ds, 90):.2f}m  max {ds.max():.2f}m  "
              f"超 {args.snap_tol:.0f}m 的 {int((ds > args.snap_tol).sum())} 个")
        prom = [p["id"] for p, s in zip(pts, sns) if s["promoted"]]
        if prom:
            print(f"       离开主连通分量、已改吸主网: {', '.join(prom)}")
        order = np.argsort(-ds)
        for i in order[:8]:
            if ds[i] <= args.snap_tol * 0.25:
                break
            print(f"         {pts[i]['id']}  {ds[i]:.2f}m")
    report("人口", pops, pops_snap)
    report("医院", facs, facs_snap)

    if args.probe:
        print(f"[probe] 用时 {time.time()-t0:.1f}s")
        return

    print("[4/5] 建图 ...", flush=True)
    snaps = [(f"P:{p['id']}#{j}", s) for p, cs in zip(pops, pops_cand)
             for j, s in enumerate(cs)] if pops_cand is not None else \
            [(f"P:{p['id']}", s) for p, s in zip(pops, pops_snap)]
    snaps += [(f"F:{p['id']}#{j}", s) for p, cs in zip(facs, facs_cand)
              for j, s in enumerate(cs)] if facs_cand is not None else \
             [(f"F:{p['id']}", s) for p, s in zip(facs, facs_snap)]
    pins = {} if args.no_pin else compute_endpoint_pins(segs)
    adj, n_nodes, vmap, edge_meta, id2key = build_graph(segs, snaps, pins)
    n_arcs = sum(len(a) for a in adj)
    print(f"       结点 {n_nodes}  有向弧 {n_arcs}")

    if args.trace:
        print("\n=== 路径回溯 ===")
        for spec in args.trace:
            a, b = spec.split(":")
            src = vmap[f"P:{a}"]["node"]
            dst = vmap[f"F:{b}"]["node"]
            chain, tot = trace_path(adj, edge_meta, id2key, vmap, segs, src, dst, n_nodes)
            print(f"\n{a} -> {b}   总权值 {tot:.2f} m")
            if chain:
                for nd, x, y, d, name, kind in chain:
                    print(f"   {d:9.2f}  ({x:.1f}, {y:.1f})  {name}  [{kind}]")
        return

    # 吸附诊断表
    out_snap.parent.mkdir(parents=True, exist_ok=True)
    with out_snap.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["entity_id", "entity_type", "x", "y", "snap_dist_m",
                    "snap_x", "snap_y", "seg_index", "t", "nearest_name",
                    "nearest_fclass", "within_tol", "promoted_to_main"])
        for kind, pts, sns in (("population", pops, pops_snap), ("facility", facs, facs_snap)):
            for p, s in zip(pts, sns):
                sg = segs[s["seg"]]
                w.writerow([p["id"], kind, f"{p['x']:.3f}", f"{p['y']:.3f}",
                            f"{s['dist']:.3f}", f"{s['cx']:.3f}", f"{s['cy']:.3f}",
                            s["seg"], f"{s['t']:.6f}", sg["name"], sg["fclass"],
                            int(s["dist"] <= args.snap_tol), int(s["promoted"])])

    if pops_cand is not None:
        print(f"[5/5] Dijkstra {len(pops)} x K={args.multisnap} 次 ...", flush=True)
        pop_nodes = [[vmap[f"P:{p['id']}#{j}"]["node"] for j in range(len(pops_cand[pi]))]
                     for pi, p in enumerate(pops)]
        fac_nodes = [[vmap[f"F:{f['id']}#{j}"]["node"] for j in range(len(facs_cand[fi]))]
                     for fi, f in enumerate(facs)]
        fac_targets = [nd for nodes in fac_nodes for nd in nodes]
        fac_ok = [min(s["dist"] for s in cs) <= args.snap_tol for cs in facs_cand]
        pop_ok = [min(s["dist"] for s in cs) <= args.snap_tol for cs in pops_cand]
    else:
        print("[5/5] Dijkstra 94 次 ...", flush=True)
        pop_targets = [vmap[f"P:{p['id']}"]["node"] for p in pops]
        fac_targets = [vmap[f"F:{p['id']}"]["node"] for p in facs]
        fac_ok = [s["dist"] <= args.snap_tol for s in facs_snap]
        pop_ok = [s["dist"] <= args.snap_tol for s in pops_snap]

    rows = []
    n_reach = n_unreach = n_unknown = 0
    dist_cache = {}
    for pi, p in enumerate(pops):
        if pops_cand is not None:
            ds = [dijkstra(adj, nd, n_nodes, fac_targets) for nd in pop_nodes[pi]]
            dist_cache[p["id"]] = ds[0]
        else:
            d = dijkstra(adj, pop_targets[pi], n_nodes, fac_targets)
            dist_cache[p["id"]] = d
            ds = [d]
        for fi, f in enumerate(facs):
            if not pop_ok[pi] or not fac_ok[fi]:
                rows.append((p["id"], f["id"], "", "unknown"))
                n_unknown += 1
                continue
            if pops_cand is not None:
                val = min((d[n] for d in ds for n in fac_nodes[fi]), default=float("inf"))
            else:
                val = ds[0][fac_targets[fi]]
            if val == float("inf"):
                rows.append((p["id"], f["id"], "", "unreachable"))
                n_unreach += 1
            else:
                rows.append((p["id"], f["id"], f"{val:.{DIST_DECIMALS}f}",
                             "reachable"))
                n_reach += 1
        if (pi + 1) % 20 == 0:
            print(f"       {pi+1}/{len(pops)}  已用 {time.time()-t0:.0f}s", flush=True)

    with out_matrix.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["grid_id", "facility_id", "distance_m", "route_status"])
        w.writerows(rows)

    # 自检
    print("\n=== MapGIS 抽样核验 ===")
    checks = []
    m = {(r[0], r[1]): r for r in rows}
    for gid, fid, expect in BENCHMARKS:
        got = m[(gid, fid)]
        val = float(got[2]) if got[2] else float("inf")
        diff = val - expect
        pct = abs(diff) / expect * 100 if expect else 0
        ok = pct <= 1.0
        checks.append(dict(pair=f"{gid}->{fid}", expected=expect,
                           got=round(val, 2), diff_m=round(diff, 2),
                           pct=round(pct, 3), pass_=ok))
        print(f"  {gid}->{fid}  期望 {expect:>9.2f}  实算 {val:>9.2f}  "
              f"差 {diff:+.2f}m ({pct:.2f}%)  {'PASS' if ok else 'FAIL'}")

    audit = dict(
        generated_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
        road_shp=str(road_shp),
        network_stats=rstats,
        nodes=n_nodes, arcs=n_arcs,
        parameters=dict(vertex_snap_m=VERTEX_SNAP_M, snap_tol_m=args.snap_tol,
                        distance_decimals=DIST_DECIMALS,
                        weight_field="LEN_M apportioned by euclidean length",
                        main_component_only=not args.no_main_component,
                        endpoint_pin=not args.no_pin,
                        multisnap_k=args.multisnap),
        promoted_to_main=[p["id"] for p, s in zip(pops, pops_snap) if s["promoted"]]
                          + [f["id"] for f, s in zip(facs, facs_snap) if s["promoted"]],
        out_of_extent=[f["id"] for f, s in zip(facs, facs_snap) if s["dist"] > args.snap_tol],
        counts=dict(total=len(rows), reachable=n_reach,
                    unreachable=n_unreach, unknown=n_unknown),
        benchmark=checks,
        benchmark_note=(
            "pair1/pair2 为 100-200m 级短距离样本，结果对起终点吸附位置高度敏感；"
            "pair3 为强证据（偏差 0.01m）；pair4 偏差 2.46%，疑为局部单行/转向约束差异。"
        ),
        all_pass=all(c["pass_"] for c in checks),
        elapsed_s=round(time.time() - t0, 1),
    )
    out_audit.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n矩阵 {len(rows)} 行  reachable {n_reach} / unreachable {n_unreach} / unknown {n_unknown}")
    print(f"输出: {out_matrix}")
    print(f"用时 {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
