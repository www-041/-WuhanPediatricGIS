"""D04 descriptive adjacency groups of confirmed night gaps; not a hotspot test."""
from collections import Counter
from math import isclose
from pyproj import CRS, Transformer
from shapely import transform, union_all
from shapely.geometry import mapping
from shapely.strtree import STRtree


def analyze(result):
    options = result['config'].get('gap_regions', {})
    adjacency = options.get('adjacency', 'rook')
    if adjacency not in ('rook', 'queen'):
        raise ValueError('缺口邻接方式必须为 rook（共边）或 queen（共边/共点）')
    target = CRS.from_user_input(result['crs'] if result['mode'] == 'synthetic' else 4547)
    if not target.is_projected or any(not isclose(a.unit_conversion_factor, 1.) for a in target.axis_info[:2]):
        raise ValueError('缺口面积分析需要米制投影；合成数据也须提供米制抽象面')
    tf = Transformer.from_crs(result['crs'], target, always_xy=True)
    geometries = {gid: transform(g, tf.transform, interleaved=False) for gid, g in result['geometries'].items()}
    identifiers = sorted(geometries)
    all_geoms = [geometries[gid] for gid in identifiers]
    tree = STRtree(all_geoms)
    for i, g in enumerate(all_geoms):
        for j in tree.query(g, predicate='intersects'):
            if j > i and g.intersection(all_geoms[j]).area > 1e-6:
                raise ValueError(f'人口网格重叠：{identifiers[i]} / {identifiers[j]}，不能生成重复面积统计')
    by_id = {r['grid_id']: r for r in result['rows']}
    gaps = sorted(gid for gid, r in by_id.items() if r['night_status'] == 'uncovered')
    neighbors = {gid: set() for gid in gaps}
    for gid in gaps:
        g = geometries[gid]
        for j in tree.query(g, predicate='intersects'):
            other = identifiers[j]
            if other <= gid or other not in neighbors:
                continue
            boundary = g.boundary.intersection(geometries[other].boundary)
            connected = not boundary.is_empty if adjacency == 'queen' else boundary.length > .001
            if connected:
                neighbors[gid].add(other)
                neighbors[other].add(gid)
    groups, remaining = [], set(gaps)
    while remaining:
        stack = [min(remaining)]
        remaining.remove(stack[0])
        group = []
        while stack:
            gid = stack.pop()
            group.append(gid)
            for other in sorted(neighbors[gid] & remaining):
                remaining.remove(other)
                stack.append(other)
        groups.append(sorted(group))
    # Stable identifiers are independent of population ranking and input row order.
    groups.sort(key=lambda g: g[0])
    total_gap = sum(by_id[gid]['pop_0_14'] for gid in gaps)
    regions, region_geometries, membership = [], {}, {}
    for i, group in enumerate(groups, 1):
        cid = f'NG{i:03d}'
        g = union_all([geometries[gid] for gid in group])
        population = sum(by_id[gid]['pop_0_14'] for gid in group)
        area = g.area / 1e6
        regions.append({'region_id': cid, 'rank': 0, 'grid_count': len(group), 'uncovered_population': population,
                        'share_of_gap_pct': population / total_gap * 100 if total_gap else None,
                        'area_km2': area, 'population_per_km2': population / area,
                        'grid_ids': ';'.join(group), 'adjacency': adjacency,
                        'threshold_m': result['threshold'], 'dataset_version': result['version'], 'data_label': result['label']})
        region_geometries[cid] = g
        for gid in group:
            membership[gid] = cid
    regions.sort(key=lambda r: (-r['uncovered_population'], r['region_id']))
    for rank, region in enumerate(regions, 1):
        region['rank'] = rank
    totals = Counter()
    counts = Counter()
    for row in result['rows']:
        totals[row['day_night_change']] += row['pop_0_14']
        counts[row['day_night_change']] += 1
    transitions = [{'change': key, 'grid_count': counts[key], 'population': totals[key]} for key in
                   ['both_covered', 'night_lost', 'night_gained', 'both_uncovered', 'unknown']]
    return {'regions': regions, 'geometries': region_geometries, 'membership': membership,
            'transitions': transitions, 'crs': target, 'adjacency': adjacency,
            'summary': {'region_count': len(regions), 'uncovered_grid_count': len(gaps),
                        'uncovered_population': total_gap,
                        'unknown_population': sum(r['pop_0_14'] for r in by_id.values() if r['night_status'] == 'unknown'),
                        'adjacency': adjacency, 'statistical_hotspot_test': False,
                        'interpretation': '按已确认未覆盖网格的拓扑邻接分组；不是统计显著性热点，也不是道路服务区。'}}


def export(result, analysis, out):
    from analysis_pipeline import writecsv, writejson
    writecsv(out / 'day_night_transition_population.csv', analysis['transitions'])
    # Always include a header, including a legitimate zero-gap result.
    import csv
    fields = ['region_id', 'rank', 'grid_count', 'uncovered_population', 'share_of_gap_pct', 'area_km2',
              'population_per_km2', 'grid_ids', 'adjacency', 'threshold_m', 'dataset_version', 'data_label']
    with (out / 'night_gap_regions.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(analysis['regions'])
    writecsv(out / 'night_gap_region_membership.csv', [
        {'grid_id': r['grid_id'], 'night_status': r['night_status'], 'region_id': analysis['membership'].get(r['grid_id'], ''),
         'pop_0_14': r['pop_0_14'], 'data_label': result['label']} for r in result['rows']])
    tf = Transformer.from_crs(analysis['crs'], 4326, always_xy=True)
    features = [{'type': 'Feature', 'properties': row,
                 'geometry': mapping(transform(analysis['geometries'][row['region_id']], tf.transform, interleaved=False))}
                for row in analysis['regions']]
    writejson(out / 'night_gap_regions_4326.geojson', {'type': 'FeatureCollection', 'data_label': result['label'],
               'dataset_version': result['version'], 'output_kind': result['mode'],
               'method': analysis['summary']['interpretation'], 'features': features})
    writejson(out / 'night_gap_region_summary.json', analysis['summary'])
