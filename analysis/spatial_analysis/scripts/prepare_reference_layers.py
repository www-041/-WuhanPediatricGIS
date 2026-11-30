"""Convert reviewed source geometry for browsing; never approve model inputs."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import shapefile
from pyproj import CRS, Transformer
from shapely import transform
from shapely.geometry import shape, mapping

LABEL = 'REAL_REFERENCE_ONLY'

def readjson(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def projected_features(path):
    path = Path(path)
    crs = CRS.from_wkt(path.with_suffix('.prj').read_text())
    if crs.to_epsg() != 4547:
        raise ValueError(f'本批整合成果应为EPSG:4547：{path.name}')
    tf = Transformer.from_crs(crs, 4326, always_xy=True)
    encoding = path.with_suffix('.cpg').read_text().strip()
    encoding = {'936': 'gbk', '65001': 'utf-8'}.get(encoding, encoding)
    with shapefile.Reader(str(path), encoding=encoding) as reader:
        for record in reader.iterShapeRecords():
            geometry = shape(record.shape.__geo_interface__)
            if geometry.is_empty or not geometry.is_valid:
                raise ValueError(f'存在无效几何：{path.name}')
            converted = transform(geometry, tf.transform, interleaved=False)
            bounds = converted.bounds
            if not all(math.isfinite(v) for v in bounds) or not (113 < bounds[0] <= bounds[2] < 116 and 29 < bounds[1] <= bounds[3] < 32):
                raise ValueError(f'转换后坐标不在武汉周边：{path.name}')
            yield converted, record.record.as_dict()

def prepare(config_path, out):
    config = readjson(config_path)
    source_root = Path(config['d01_root'])
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    # The earlier integration must still correspond to the supplier's current files.
    for record in readjson(source_root / 'checks/source_manifest.json'):
        source = Path(record['source'])
        if source.suffix.lower() in {'.xlsx', '.shp', '.dbf', '.prj', '.geojson', '.tif'}:
            if not source.is_file() or digest(source) != record['sha256']:
                raise ValueError(f'来源已变化，请重新核对整合成果：{source.name}')
    with (source_root / 'tables/hospitals.csv').open(encoding='utf-8-sig', newline='') as stream:
        hospital_rows = list(csv.DictReader(stream))
    hospitals = {r['facility_id']: r for r in hospital_rows}
    if len(hospitals) != len(hospital_rows):
        raise ValueError('医院编号重复')
    source_hospitals = readjson(config['hospital_geojson'])
    ids = [f['properties']['MID'] for f in source_hospitals['features']]
    if len(ids) != len(set(ids)) or set(ids) != set(hospitals):
        raise ValueError('医院图层与清洗表的编号不一致')
    facility_features = []
    for feature in source_hospitals['features']:
        raw = feature['properties']; row = hospitals[raw['MID']]
        geometry = shape(feature['geometry'])
        if geometry.geom_type != 'Point' or not geometry.is_valid:
            raise ValueError('医院图层不是有效点')
        lon, lat = geometry.coords[0]
        if not (113 < lon < 116 and 29 < lat < 32):
            raise ValueError('医院坐标异常')
        if abs(lon-float(row['lon'])) > 1e-7 or abs(lat-float(row['lat'])) > 1e-7:
            raise ValueError('医院WGS84图层与清洗表坐标不一致')
        properties = {'facility_id': row['facility_id'], 'name': row['name'], 'district': row['district'],
            'address': raw.get('ADDR') or '', 'lon': lon, 'lat': lat,
            'out14': row['out14'] if row['out14'] in {'0','1'} else None,
            'out21': row['out21'] if row['out21'] in {'0','1'} else None,
            'service_type': '儿科服务（来源记录）', 'service_time': row.get('weekday_hours_raw') or '',
            'data_label': LABEL, 'is_synthetic': False, 'acceptance_status': 'pending'}
        facility_features.append({'type':'Feature','geometry':mapping(geometry),'properties':properties})
    populations = []
    for geometry, row in projected_features(source_root/'areas/population_pixels_QA_4547.shp'):
        pop = float(row['POP_0_14'])
        if not math.isfinite(pop) or pop < 0:
            raise ValueError('人口值异常')
        populations.append({'type':'Feature','geometry':mapping(geometry),'properties':{
            'grid_id':row['GRID_ID'],'pop_0_14':pop,'geometry_status':'raster_pixel_reference', 'data_label':LABEL}})
    points = dict((row['GRID_ID'], float(row['POP_0_14'])) for _, row in projected_features(source_root/'points/population_4547.shp'))
    grid_ids = [f['properties']['grid_id'] for f in populations]
    if len(grid_ids) != len(set(grid_ids)) or set(grid_ids) != set(points):
        raise ValueError('人口像元与需求点编号不一致')
    if any(not math.isclose(f['properties']['pop_0_14'],points[f['properties']['grid_id']],abs_tol=1e-6) for f in populations):
        raise ValueError('人口像元与需求点人口不一致')
    roads=[]
    for index, (geometry, row) in enumerate(projected_features(source_root/'network/motor_roads_candidate_4547.shp'),1):
        roads.append({'type':'Feature','geometry':mapping(geometry),'properties':{
            'road_id':f'R{index:05d}','osm_id':str(row.get('OSM_ID','')),'name':row.get('NAME') or '',
            'road_class':row.get('FCLASS') or '', 'oneway':row.get('ONEWAY'), 'data_label':LABEL}})
    boundaries=[{'type':'Feature','geometry':mapping(g),'properties':{'name':r['NAME'],'boundary_status':'candidate','data_label':LABEL}}
        for g,r in projected_features(source_root/'areas/wuchang_boundary_candidate_4547.shp')]
    collections={'facilities':facility_features,'population':populations,'roads':roads,'study_area':boundaries}
    version='reference-20261201'
    files={}
    for name, features in collections.items():
        content={'type':'FeatureCollection','data_label':LABEL,'is_synthetic':False,'dataset_version':version,
            'analysis_ready':False,'features':features}
        path=out/(name+'.geojson')
        path.write_text(json.dumps(content,ensure_ascii=False,allow_nan=False,separators=(',',':')),encoding='utf-8')
        files[name]={'file':path.name,'count':len(features),'sha256':digest(path),'bytes':path.stat().st_size}
    manifest={'schema_version':1,'state':'ready','data_label':LABEL,'is_synthetic':False,'dataset_version':version,
        'analysis_ready':False,'acceptance_status':'pending','display_crs':'EPSG:4326',
        'files':files,'counts':{key:len(value) for key,value in collections.items()},
        'population_total':sum(f['properties']['pop_0_14'] for f in populations),
        'population_geometry':'原人口栅格的94个有效像元，供浏览核对；正式分析网格仍待验收。',
        'message_zh':'真实图层已接入；服务口径、道路距离矩阵及正式分析结果待核验。'}
    (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'counts':manifest['counts'],'population_total':manifest['population_total'],'total_bytes':sum(f['bytes'] for f in files.values())},ensure_ascii=False))
    return manifest

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',required=True,type=Path)
    parser.add_argument('--out',required=True,type=Path)
    args=parser.parse_args();prepare(args.config,args.out)
