import json
from hashlib import sha256
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import urlopen
from urllib.error import HTTPError
from reference_layers import ReferenceLayers, LAYER_NAMES, LABEL
from workbench import Workspace, create_server

class ReferenceLayerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)/'reference';self.root.mkdir()
        (self.root/'manifest.json').write_text(json.dumps({'state':'ready','data_label':LABEL,'analysis_ready':False,'counts':{'facilities':1}}))
        for name in LAYER_NAMES:
            features=[]
            if name=='facilities':
                features=[{'type':'Feature','geometry':{'type':'Point','coordinates':[114.3,30.5]},'properties':{'facility_id':'TEST001','name':'测试机构','district':'测试区','out14':'1','out21':None,'data_label':LABEL}}]
            (self.root/(name+'.geojson')).write_text(json.dumps({'type':'FeatureCollection','data_label':LABEL,'is_synthetic':False,'features':features}))
        self.workspace=Workspace(Path(self.tmp.name)/'runs',self.root)
        self.server=create_server(0,self.workspace)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.base=f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
        self.workspace.temp.cleanup();self.tmp.cleanup()

    def get(self,path):
        with urlopen(self.base+path) as response:return json.load(response)

    def test_reference_does_not_enable_analysis_or_load_a_model(self):
        status=self.get('/api/reference')
        self.assertFalse(status['analysis_ready'])
        self.assertEqual(status['data_label'],LABEL)
        self.assertFalse(self.get('/api/session')['state']['loaded'])

    def test_real_points_and_time_unknown_are_preserved(self):
        layer=self.get('/api/reference/layers/facilities')
        self.assertFalse(layer['is_synthetic'])
        self.assertEqual(layer['features'][0]['geometry']['coordinates'],[114.3,30.5])
        day=self.get('/api/reference/facilities?time=14:00')['items'][0]
        night=self.get('/api/reference/facilities?time=21:00')['items'][0]
        self.assertTrue(day['currently_available']);self.assertIsNone(night['currently_available'])

    def test_search_and_detail_use_ids_without_filesystem_access(self):
        self.assertEqual(self.get('/api/reference/facilities?q=TEST001')['count'],1)
        self.assertEqual(self.get('/api/reference/facilities?q=no-match')['count'],0)
        self.assertEqual(self.get('/api/reference/facilities/TEST001')['facility_id'],'TEST001')
        for path in ['/api/reference/layers/coverage','/api/reference/layers/../../manifest.json','/api/reference/facilities/../../manifest.json']:
            with self.assertRaises(HTTPError):self.get(path)

    def test_partial_manifest_serves_figures_without_enabling_layers_or_model(self):
        for name in LAYER_NAMES:
            (self.root / (name + '.geojson')).unlink()
        image = b'\x89PNG\r\n\x1a\n'
        (self.root / 'road.png').write_bytes(image)
        (self.root / 'manifest.json').write_text(json.dumps({
            'state': 'partial', 'acceptance_status': 'pending', 'data_label': LABEL,
            'analysis_ready': False, 'dataset_version': 'fixture',
            'maps': [{'map_id': '07', 'dataset_version': 'fixture', 'figure_role': 'map07'}],
            'files': {'map07': {'file': 'road.png'}},
        }), encoding='utf-8')
        self.assertEqual(self.get('/api/reference')['state'], 'partial')
        with urlopen(self.base + '/api/reference/figures/07') as response:
            self.assertEqual(response.headers.get_content_type(), 'image/png')
            self.assertEqual(response.read(), image)
        with self.assertRaises(HTTPError):
            self.get('/api/reference/layers/roads')
        self.assertFalse(self.get('/api/session')['state']['loaded'])

    def test_integrated_pdf_checks_version_and_checksum(self):
        manifest = self.root / 'manifest.json'
        status = json.loads(manifest.read_text())
        status['dataset_version'] = 'fixture-version'
        manifest.write_text(json.dumps(status))
        bundle = self.root.parent / 'integrated_figures_v1'
        bundle.mkdir()
        filename = 'figure_09_3km.pdf'
        pdf = b'%PDF-1.7 synthetic fixture'
        (bundle / filename).write_bytes(pdf)
        provenance = {
            'dataset_version': status['dataset_version'], 'data_label': 'REAL_VALIDATED',
            'outputs': [{'file': filename, 'bytes': len(pdf), 'sha256': sha256(pdf).hexdigest()}],
        }
        (bundle / 'provenance.json').write_text(json.dumps(provenance))
        self.assertIn(filename, self.get('/api/reference')['integrated_assets'])
        path = '/api/reference/figure-assets/' + filename
        with urlopen(self.base + path) as response:
            self.assertEqual(response.headers.get_content_type(), 'application/pdf')
            self.assertEqual(response.read(), pdf)
        (bundle / filename).write_bytes(pdf[:-1] + b'X')
        with self.assertRaises(HTTPError):
            self.get(path)
        status['dataset_version'] = 'different-version'
        manifest.write_text(json.dumps(status))
        self.assertEqual(self.get('/api/reference')['integrated_assets'], [])

    def test_reference_store_cannot_claim_model_acceptance(self):
        (self.root/'manifest.json').write_text(json.dumps({'state':'ready','data_label':LABEL,'analysis_ready':True}))
        with self.assertRaises(HTTPError):self.get('/api/reference')

if __name__=='__main__':unittest.main()
