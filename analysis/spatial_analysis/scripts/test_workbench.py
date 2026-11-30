import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from workbench import Workspace, create_server, PACKAGE


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.workspace = Workspace(Path(self.tmp.name) / 'exports')
        self.server = create_server(0, self.workspace)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.workspace.temp.cleanup()
        self.tmp.cleanup()

    def post(self, path, payload=None, token=True):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['X-Workbench-Token'] = self.workspace.token
        with urlopen(Request(self.base+path, data=json.dumps(payload or {}).encode(), headers=headers)) as r:
            return json.load(r)

    def test_starts_empty_and_demo_is_explicit(self):
        with urlopen(self.base+'/api/session') as response:
            self.assertFalse(json.load(response)['state']['loaded'])
        state=self.post('/api/demo')
        self.assertEqual(state['label'], 'SYNTHETIC_TEST_ONLY')
        self.assertEqual(state['region_summary']['uncovered_population'], 120)
        self.assertEqual(state['optimization']['newly_covered_population'], 100)

    def test_real_loader_never_silently_uses_a_demo_or_marks_approval(self):
        folder = Path(self.tmp.name) / 'real'
        folder.mkdir()
        self.workspace.real_root = folder
        self.post('/api/demo')
        with self.assertRaises(HTTPError):
            self.post('/api/real')
        (folder / 'config.json').write_text(json.dumps({'output_kind': 'formal'}))
        with self.assertRaises(HTTPError):
            self.post('/api/real')
        with urlopen(self.base+'/api/session') as response:
            self.assertEqual(json.load(response)['state']['label'], 'SYNTHETIC_TEST_ONLY')

    def test_threshold_switch_uses_existing_scenario(self):
        self.post('/api/demo')
        state=self.post('/api/select', {'threshold_m':5000,'k':1,'adjacency':'rook'})
        self.assertEqual(state['threshold_m'], 5000)
        self.assertEqual(len(state['grids']),5)

    def test_failed_switch_preserves_last_valid_state(self):
        self.post('/api/demo')
        with self.assertRaises(HTTPError) as error:
            self.post('/api/select', {'threshold_m':3000,'k':999})
        self.assertEqual(error.exception.code,422)
        with urlopen(self.base+'/api/session') as response:
            self.assertEqual(json.load(response)['state']['k'],1)

    def test_import_bundle_validates_before_replacing_state(self):
        config=json.loads((PACKAGE/'demo_config.json').read_text(encoding='utf-8'))
        bundle={'config':config}
        for key in ['comparison','metadata','grid','facilities']:
            rel=config[key]['file'] if key in ['grid','facilities'] else config[key]
            bundle[key]=json.loads((PACKAGE/rel).read_text(encoding='utf-8'))
        bundle['grid']['features'].reverse()
        result=self.post('/api/import',bundle)
        self.assertEqual(result['grids'][0]['properties']['grid_id'],'G001')
        bundle['config']['output_kind']='formal'
        with self.assertRaises(HTTPError):self.post('/api/import',bundle)
        with urlopen(self.base+'/api/session') as response:
            self.assertEqual(json.load(response)['state']['mode'],'synthetic')

    def test_missing_token_is_refused(self):
        with self.assertRaises(HTTPError) as error:self.post('/api/demo',token=False)
        self.assertEqual(error.exception.code,403)

    def test_stale_page_cannot_export_or_select_another_dataset(self):
        previous = self.post('/api/demo')
        current = self.post('/api/select', {'threshold_m': 5000, 'k': 1, 'expected_revision': previous['revision']})
        self.assertNotEqual(previous['revision'], current['revision'])
        for route in ['/api/export', '/api/select']:
            with self.assertRaises(HTTPError) as error:
                self.post(route, {'threshold_m': 3000, 'k': 1, 'expected_revision': previous['revision']})
            self.assertEqual(error.exception.code, 422)
        with urlopen(self.base+'/api/session') as response:
            self.assertEqual(json.load(response)['state']['threshold_m'], 5000)

    def test_download_path_cannot_read_arbitrary_files(self):
        with self.assertRaises(HTTPError) as error:
            urlopen(self.base+'/download/../../demo_config.json')
        self.assertEqual(error.exception.code,404)


if __name__ == '__main__':unittest.main()
