"""Read-only reference geometry. This store never makes model inputs ready."""
import json
from pathlib import Path

LAYER_NAMES = {'facilities','population','roads','study_area'}
OPTIONAL_LAYER_NAMES = {'research_zone', 'population_points_layer', 'access_points', 'access_lines'}
LABEL = 'REAL_REFERENCE_ONLY'

class ReferenceLayers:
    def __init__(self, root):
        self.root = Path(root)

    def status(self):
        manifest=self.root/'manifest.json'
        if not manifest.is_file():
            return {'state':'pending','data_label':LABEL,'is_synthetic':False,'analysis_ready':False,'counts':{},'files':{},'message_zh':'真实参考图层尚未接入'}
        data=json.loads(manifest.read_text(encoding='utf-8'))
        if data.get('data_label') != LABEL or data.get('analysis_ready') is not False:
            raise ValueError('参考图层状态配置错误')
        if data.get('state') == 'partial' and data.get('acceptance_status') == 'pending':
            return data
        if data.get('state') != 'ready':
            raise ValueError('参考图层状态配置错误')
        if any(not (self.root/(name+'.geojson')).is_file() for name in LAYER_NAMES):
            raise ValueError('参考图层文件不完整')
        return data

    def layer(self, name):
        if name not in LAYER_NAMES | OPTIONAL_LAYER_NAMES:
            raise ValueError('不存在该参考图层')
        status = self.status()
        if status['state'] != 'ready':
            raise ValueError('真实参考图层尚未接入')
        if name in OPTIONAL_LAYER_NAMES and name not in status.get('files', {}):
            raise ValueError('该参考图层尚未接入')
        return (self.root/(name+'.geojson')).read_bytes()

    def figure(self, map_id):
        status = self.status()
        for item in status.get('maps', []):
            if item.get('map_id') != map_id or item.get('dataset_version') != status.get('dataset_version'):
                continue
            asset = status.get('files', {}).get(item.get('figure_role'), {})
            root = self.root.resolve()
            path = (root / asset.get('file', '')).resolve()
            if path.is_relative_to(root) and path.suffix.lower() == '.png' and path.is_file():
                return path.read_bytes()
        return None

    def facilities(self, q='', district='', time='14:00'):
        if time not in {'14:00','21:00'}:
            raise ValueError('仅支持14:00与21:00来源记录')
        collection=json.loads(self.layer('facilities'))
        items=[]
        for feature in collection['features']:
            row=feature['properties'].copy()
            if q.casefold() not in (row['name']+' '+row['facility_id']).casefold() or district.casefold() not in (row.get('district') or '').casefold():
                continue
            state=row.get('out14' if time=='14:00' else 'out21')
            row['currently_available']=True if state=='1' else False if state=='0' else None
            items.append(row)
        return {'data_label':LABEL,'is_synthetic':False,'analysis_ready':False,'count':len(items),'items':items}

    def facility(self, facility_id):
        rows=self.facilities()['items']
        return next((row for row in rows if row['facility_id']==facility_id),None)
