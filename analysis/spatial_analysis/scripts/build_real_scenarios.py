"""Build real-source presentation scenarios using the project's existing models.

Source hours and geometry stay unchanged. Unknown-hour facilities are recorded
outside the explicitly bounded scenario; they are never relabelled as closed.
The resulting dataset remains review-only, not REAL_VALIDATED.
"""
import argparse
import csv
import hashlib
import json
import math
import shutil
from pathlib import Path
import sys
from collections import Counter

import shapefile
from pyproj import CRS
from shapely.geometry import shape

from network_preview import SourceRoadGraph

LABEL = 'REAL_SOURCE_SCENARIO'
VERSION = 'wuhan-source-scenario-20261201'
METHOD = '源机动车道路线端点建图；遵守正反向米制权值；最近道路投影；距离不含两端接入段'


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')


def read_csv(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def write_csv(path, rows, fields=None):
    with Path(path).open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields or list(rows[0]), extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def scenario_facilities(rows):
    included, excluded = [], []
    for row in rows:
        if row['out14'] not in ('0', '1') or row['out21'] not in ('0', '1'):
            excluded.append({key: row[key] for key in ('facility_id', 'name', 'out14', 'out21')})
            continue
        # This is a declared model scenario rule, not reviewed operational consent.
        included.append(dict(row, eligible_extension=str(int(row['out14'] == '1' and row['out21'] == '0'))))
    return included, excluded


def delivered_inputs(hospitals, population, matrix_path, metadata):
    from wpgis.network_matrix import validate_distance_matrix

    if not hospitals or any(r[k] not in ("0", "1") for r in hospitals
                            for k in ("out14", "out21", "eligible_extension")):
        raise ValueError("Delivered OD review requires explicit service and reviewed candidate flags.")
    if any(r["eligible_extension"] == "1" and r["out21"] == "1" for r in hospitals):
        raise ValueError("A hospital open at 21:00 cannot be an extension candidate.")
    matrix = read_csv(matrix_path)
    report = validate_distance_matrix(
        matrix, grid_ids={r["grid_id"] for r in population},
        facility_ids={r["facility_id"] for r in hospitals}, metadata=metadata,
        threshold_truncated=metadata.get("threshold_truncated", False),
    )
    approval_only = {"study_area_unconfirmed", "facility_set_unconfirmed", "network_direction_unconfirmed",
                     "network_access_unconfirmed", "group_approval_missing", "group_approval_reference_missing"}
    if set(report["blockers"]) - approval_only or metadata.get("threshold_truncated", False):
        raise ValueError(f"Delivered OD failed review input checks: {report['blockers']}")
    if float(metadata["max_supported_distance_m"]) < 5000:
        raise ValueError("Delivered OD supports less than the configured 5000 m scenario.")
    return matrix


def build(project_root, source_config, reference_dir, out):
    sys.path.insert(0, str(project_root / 'src'))
    from wpgis.io import load_dataset
    from wpgis.validation import validate_dataset
    from wpgis.coverage import calculate_coverage
    from wpgis.optimization import solve_mclp

    configuration = read_json(source_config)
    source = Path(configuration["d01_root"])
    version = configuration.get("dataset_version", VERSION)
    reference_manifest = read_json(reference_dir / "manifest.json") if "dataset_version" in configuration else {}
    if reference_manifest and reference_manifest.get("dataset_version") != version:
        raise ValueError("Reference manifest differs from the shared source version.")
    # Recheck the delivered sources before using their existing normalized tables.
    for entry in read_json(source / 'checks/source_manifest.json'):
        original = Path(entry['source'])
        if reference_manifest or original.suffix.lower() in ('.xlsx', '.shp', '.dbf', '.prj', '.geojson', '.tif'):
            if not original.is_file() or digest(original) != entry['sha256']:
                raise ValueError(f'来源已变化，需重新整理：{original.name}')
    out.mkdir(parents=True, exist_ok=False)
    hospitals = read_csv(source / 'tables/hospitals.csv')
    population = read_csv(source / 'tables/population_points.csv')
    for rows, key in ((hospitals, 'facility_id'), (population, 'grid_id')):
        if len({r[key] for r in rows}) != len(rows):
            raise ValueError(f'重复编号：{key}')
    delivered = configuration.get("delivered_od")
    if delivered and not reference_manifest:
        raise ValueError("Delivered OD requires a same-version reference manifest.")
    if reference_manifest and not delivered:
        raise ValueError("Versioned review runs require a verified delivered OD matrix.")
    included, excluded = (hospitals, []) if delivered else scenario_facilities(hospitals)
    if not included:
        raise ValueError('没有日夜时段均明确的机构')

    road_path = source / 'network/motor_roads_candidate_4547.shp'
    if CRS.from_wkt(road_path.with_suffix('.prj').read_text()).to_epsg() != 4547:
        raise ValueError('道路必须为EPSG:4547米制投影')
    method = METHOD
    if delivered:
        matrix_path = Path(delivered["matrix"])
        metadata_path = Path(delivered["metadata"])
        if digest(matrix_path) != delivered["matrix_sha256"] or digest(metadata_path) != delivered["metadata_sha256"]:
            raise ValueError("Delivered OD or metadata changed after source validation.")
        network = read_json(metadata_path)
        matrix = delivered_inputs(hospitals, population, matrix_path, network)
        model_matrix = matrix
        shutil.copyfile(matrix_path, out / "distance_matrix.csv")
        if digest(out / "distance_matrix.csv") != delivered["matrix_sha256"]:
            raise ValueError("Copied OD matrix differs from the delivery.")
        road_count = reference_manifest["counts"]["roads"]
        access_gap_count = delivered["large_access_gap_count"]
        method = network["network_method"]
        limitations = [
            "使用交付的原始有向 OD 矩阵和同批供给表中的候选资格；按路网净距离试算。",
            "线路定位、入口接入距离和研究区裁剪效应仍需验收；候选资格不表示服务承诺。",
            "待复核的路线和审批不能作为正式研究结论。",
        ]
    else:
        geometries, weights = [], []
        with shapefile.Reader(str(road_path), encoding='gbk') as reader:
            for record in reader.iterShapeRecords():
                geometry = shape(record.shape.__geo_interface__)
                values = record.record.as_dict()
                pair = (float(values['F0T0IMP']), float(values['T0F0IMP']))
                # Source distance weights should equal line length, up to stored precision.
                if any(w >= 0 and not math.isclose(w, geometry.length, abs_tol=.2, rel_tol=.0001) for w in pair):
                    raise ValueError('道路权值不是预期的米制长度，不能作为距离计算')
                geometries.append(geometry)
                weights.append(pair)
        graph = SourceRoadGraph(geometries, weights)
        coordinates = {r['grid_id']: (float(r['x_4547']), float(r['y_4547'])) for r in population}
        coordinates.update({r['facility_id']: (float(r['x_4547']), float(r['y_4547'])) for r in hospitals})
        graph.attach(coordinates)
        matrix = []
        for index, row in enumerate(population, 1):
            costs = graph.distances(row['grid_id'])
            for facility in hospitals:
                cost = costs[facility['facility_id']]
                matrix.append({'grid_id': row['grid_id'], 'facility_id': facility['facility_id'],
                               'distance_m': '' if cost is None else cost,
                               'route_status': 'unreachable' if cost is None else 'reachable',
                               'formal_route_status': 'unknown', 'data_label': LABEL})
            if index % 20 == 0 or index == len(population):
                print(f'Road scenario: {index}/{len(population)} origins', flush=True)
        write_csv(out / 'all_source_pairs.csv', matrix)
        included_ids = {r['facility_id'] for r in included}
        model_matrix = [r for r in matrix if r['facility_id'] in included_ids]
        write_csv(out / 'distance_matrix.csv', model_matrix)
        write_csv(out / 'access_assumptions.csv', list(graph.attachments.values()))
        road_count = len(geometries)
        access_gap_count = sum(r['gap_m'] > 100 for r in graph.attachments.values())
        limitations = [
            f'仅纳入日夜门诊时段均明确的{len(included)}家机构；另{len(excluded)}家机构的状态未确定。',
            '延时情景候选按日间开放、夜间关闭筛选，尚未确认机构延时意愿、容量或年龄资格。',
            '点位按最近道路线投影，距离不含两端接入段。',
        ]
    fields = ['facility_id', 'name', 'district', 'lon', 'lat', 'out14', 'out21', 'eligible_extension']
    write_csv(out / 'hospitals.csv', included, fields)
    write_csv(out / 'population_points.csv', population, ['grid_id', 'lon', 'lat', 'pop_0_14', 'district'])
    write_csv(out / 'excluded_unknown_hours.csv', excluded, ['facility_id', 'name', 'out14', 'out21'])
    scope = {
        'title': '真实数据试算', 'source_facility_count': len(hospitals), 'included_facility_count': len(included),
        'excluded_facility_count': len(excluded), 'grid_count': len(population),
        'candidate_count': sum(r['eligible_extension'] == '1' for r in included),
        'day_open_count': sum(r['out14'] == '1' for r in included),
        'night_open_count': sum(r['out21'] == '1' for r in included),
        'road_count': road_count, 'all_pair_count': len(matrix), 'model_pair_count': len(model_matrix),
        'population_total': sum(float(r['pop_0_14']) for r in population),
        'method': method, 'limitations': limitations, 'large_access_gap_count': access_gap_count,
        'excluded_facility_ids': [r['facility_id'] for r in excluded],
    }
    metadata = {'data_label': LABEL, 'source_version': version, 'acceptance_status': 'pending',
                'is_synthetic': False, 'district_verified': False, 'analysis_crs': 'EPSG:4547',
                'reference_dataset_version': reference_manifest.get('dataset_version'),
                'scenario_scope': scope, 'network_metadata': {'network_method': method, 'distance_unit': 'm',
                'network_version': network['network_version'] if delivered else digest(road_path)[:16],
                'group_approved': False, 'native_mapgis_run': False}}
    write_json(out / 'metadata.json', metadata)
    dataset = load_dataset(out)
    validation = validate_dataset(dataset)
    if validation.errors or not validation.is_complete:
        raise ValueError(f'情景输入未通过结构校验：{validation.to_dict()}')
    scenarios = []
    for threshold in (3000, 5000):
        for time in ('14:00', '21:00'):
            result = calculate_coverage(dataset, time, 'weekday', 'outpatient_pediatrics', threshold)
            summary = result.summary()
            summary['distance_method'] = method
            summary['warnings'] = scope['limitations']
            summary['research_area'] = '源人口栅格范围（待核验）'
            records = json.loads(result.by_grid.to_json(orient='records', force_ascii=False, double_precision=15))
            scenarios.append({'analysis': 'coverage', 'time': time, 'threshold_m': threshold,
                              'status': 'complete' if result.is_complete else 'incomplete', 'summary': summary, 'by_grid': records})
        for k in (0, 1, 3, 5):
            result = solve_mclp(dataset, threshold, k)
            summary = result.summary()
            summary['notes'] += scope['limitations']
            records = json.loads(result.by_grid.to_json(orient='records', force_ascii=False, double_precision=15))
            scenarios.append({'analysis': 'optimization', 'time': '21:00', 'threshold_m': threshold, 'k': k,
                              'status': 'complete', 'summary': summary, 'by_grid': records})
    comparison = {'mode': 'real_source_scenario', 'data_label': LABEL, 'dataset_version': version,
                  'day_type': 'weekday', 'service': 'outpatient_pediatrics', 'scenario_scope': scope, 'scenarios': scenarios}
    write_json(out / 'comparison.json', comparison)
    for role, name, key in [('grid', 'population', 'grid_id'), ('facilities', 'facilities', 'facility_id')]:
        layer = read_json(reference_dir / f'{name}.geojson')
        # Reference geometries and normalized tables must come from the same IDs.
        expected = {r[key] for r in (population if role == 'grid' else hospitals)}
        if {f['properties'][key] for f in layer['features']} != expected:
            raise ValueError(f'{role}图层编号与情景数据不一致')
        layer.update(data_label=LABEL, dataset_version=version)
        for feature in layer['features']:
            feature['properties'].update(data_label=LABEL, dataset_version=version)
        write_json(out / f'{role}.geojson', layer)
    config = {'comparison': 'comparison.json', 'metadata': 'metadata.json', 'output_kind': 'review', 'threshold_m': 3000, 'k': 1,
              'grid': {'file': 'grid.geojson', 'crs': 'EPSG:4326', 'dataset_version': version, 'geometry_status': 'source_population_grid' if delivered else 'source_raster_pixels'},
              'facilities': {'file': 'facilities.geojson', 'crs': 'EPSG:4326', 'dataset_version': version}, 'gap_regions': {'adjacency': 'rook'}}
    write_json(out / 'config.json', config)
    code = ['src/wpgis/coverage.py', 'src/wpgis/optimization.py', 'backend/wpgis_api/routers/api.py']
    checks = {'scenario_scope': scope, 'source_road_sha256': digest(road_path),
              'graph_status_counts': dict(Counter(r['route_status'] for r in matrix)),
              'validation': validation.to_dict(), 'model_code': {name: digest(project_root / name) for name in code},
              'model_input_hashes': {name: digest(out / name) for name in ['hospitals.csv', 'population_points.csv', 'distance_matrix.csv']},
              'approval_status': 'not_accepted', 'original_source_points_changed': False}
    write_json(out / 'checks.json', checks)
    from analysis_pipeline import validate
    from gap_regions import analyze
    result = validate(out / 'config.json')
    gaps = analyze(result)
    print(json.dumps({'scope': scope, 'coverage': result['coverage_summary'], 'optimization': result['optimization_summary'],
                      'gap_regions': len(gaps['regions'])}, ensure_ascii=False), flush=True)
    return checks


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-root', type=Path, required=True)
    parser.add_argument('--source-config', type=Path, required=True)
    parser.add_argument('--reference-dir', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    build(args.project_root.resolve(), args.source_config, args.reference_dir, args.out)
