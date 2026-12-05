"""Local D03-D06 workbench for consuming existing model exports.

This is a presentation/analysis adapter, not the shared project's model API.
"""
import argparse
import copy
import json
import os
import secrets
import threading
import tempfile
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote
from pyproj import Transformer
from shapely import transform
from shapely.geometry import mapping
from analysis_pipeline import validate, run, InputError
from gap_regions import analyze
from reference_layers import ReferenceLayers

PACKAGE = Path(__file__).resolve().parents[1]


class Workspace:
    def __init__(self, output_root, reference_root=None, real_root=None):
        self.temp = tempfile.TemporaryDirectory(prefix='spatial_analysis_')
        self.root = Path(self.temp.name)
        self.output_root = Path(output_root)
        self.config = None
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.exports = {}
        self.revision = secrets.token_hex(12)
        self.reference = ReferenceLayers(reference_root or PACKAGE.parents[1] / 'data/processed/reference_v1')
        self.real_root = Path(real_root or PACKAGE.parents[1] / 'data/processed/real_scenario_v1')

    def load_real(self):
        config = self.real_root / 'config.json'
        if not config.is_file():
            raise InputError('真实数据情景尚未生成，请先准备同版本模型成果。')
        # Built-in source scenarios are explicitly review-only; no approval is inferred.
        settings = json.loads(config.read_text(encoding='utf-8-sig'))
        if settings.get('output_kind') != 'review':
            raise InputError('本地真实数据试算应保持review状态。')
        metadata = json.loads((self.real_root / settings['metadata']).read_text(encoding='utf-8-sig'))
        if metadata.get('data_label') != 'REAL_SOURCE_SCENARIO' or not metadata.get('scenario_scope'):
            raise InputError('真实数据试算缺少来源范围说明。')
        reference = self.reference.status()
        if reference.get('state') == 'ready' and (
            not reference.get('dataset_version')
            or metadata.get('reference_dataset_version') != reference['dataset_version']
        ):
            raise InputError('试算成果与当前参考图层版本不一致，请重新准备同版成果。')
        return self.load(config)

    def load(self, config):
        path = Path(config).resolve()
        value = json.loads(path.read_text(encoding='utf-8-sig'))
        for field in ('comparison', 'metadata'):
            value[field] = str((path.parent / value[field]).resolve())
        for field in ('grid', 'facilities'):
            if value.get(field):
                value[field]['file'] = str((path.parent / value[field]['file']).resolve())
        return self.accept(value)

    def accept(self, config):
        path = self.root / f'config_{secrets.token_hex(6)}.json'
        path.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')
        result = validate(path)
        gaps = analyze(result)
        self.config = path  # Only replace the active dataset after successful validation.
        self.revision = secrets.token_hex(12)
        return self.present(result, gaps)

    def import_bundle(self, bundle):
        config = copy.deepcopy(bundle['config'])
        directory = self.root / secrets.token_hex(6)
        directory.mkdir()
        for field in ('comparison', 'metadata', 'grid', 'facilities'):
            if field == 'facilities' and not config.get(field):
                continue
            content = bundle[field]
            if not isinstance(content, dict):
                raise InputError('上传文件必须为JSON对象')
            path = directory / (field + '.json')
            path.write_text(json.dumps(content, ensure_ascii=False, allow_nan=False), encoding='utf-8')
            if field in ('grid', 'facilities'):
                config[field]['file'] = str(path)
            else:
                config[field] = str(path)
        return self.accept(config)

    def select(self, payload):
        if self.config is None:
            raise InputError('请先导入模型结果，或选择合成演示')
        config = json.loads(self.config.read_text(encoding='utf-8'))
        config['threshold_m'] = payload['threshold_m']
        config['k'] = payload.get('k')
        config['gap_regions'] = {'adjacency': payload.get('adjacency', 'rook')}
        return self.accept(config)

    def present(self, result, gaps):
        display_crs = gaps['crs'] if result['mode'] == 'synthetic' else 'EPSG:3857'
        tf = Transformer.from_crs(result['crs'], display_crs, always_xy=True)
        grids = [{'type': 'Feature', 'geometry': mapping(transform(result['geometries'][r['grid_id']], tf.transform, interleaved=False)),
                  'properties': dict(r, region_id=gaps['membership'].get(r['grid_id']))} for r in result['rows']]
        selected = []
        if result['selected_ids']:
            ft = Transformer.from_crs(result['config']['facilities']['crs'], display_crs, always_xy=True)
            layer = json.loads(result['paths']['facilities'].read_text(encoding='utf-8-sig'))
            details = {f['properties']['facility_id']: f['properties'] for f in layer['features']}
            selected = [{'id': fid, 'name': details.get(fid, {}).get('name', ''),
                         'district': details.get(fid, {}).get('district') or '',
                         'coordinates': list(transform(result['facility_geometries'][fid], ft.transform, interleaved=False).coords)[0]}
                        for fid in result['selected_ids']]
        region_tf = Transformer.from_crs(gaps['crs'], display_crs, always_xy=True)
        scenarios = result['data']['scenarios']
        thresholds = sorted({s['threshold_m'] for s in scenarios if s['analysis'] == 'coverage'})
        options = []
        for t in thresholds:
            times = {s['time'] for s in scenarios if s['analysis'] == 'coverage' and s['threshold_m'] == t and s['status'] in ('complete', 'incomplete')}
            if not {'14:00', '21:00'} <= times:
                continue
            ks = sorted({s['k'] for s in scenarios if s['analysis'] == 'optimization' and s['threshold_m'] == t and s['status'] == 'complete' and s.get('summary', {}).get('solver_status') == 'Optimal'})
            options.append({'threshold_m': t, 'k_values': ks if 0 in ks else []})
        optimization_trend = []
        current_option = next((option for option in options if option['threshold_m'] == result['threshold']), None)
        total = result['coverage_summary']['21:00']['total_population']
        if self.config is not None and current_option and total > 0:
            for k in current_option['k_values']:
                try:
                    scenario = result if k == result['k'] else validate(self.config, k_override=k)
                except InputError:
                    continue
                summary = scenario['optimization_summary']
                optimization_trend.append({'k': k, 'population': summary['optimized_population'],
                                           'rate': 100 * summary['optimized_population'] / total})
        return {'loaded': True, 'revision': self.revision, 'label': result['label'], 'version': result['version'], 'mode': result['mode'],
                'threshold_m': result['threshold'], 'k': result['k'], 'options': options,
                'optimization_trend': optimization_trend,
                'coverage': result['coverage_summary'], 'optimization': result['optimization_summary'],
                'grids': grids, 'selected_facilities': selected, 'grid_count': len(grids), 'map_crs': str(display_crs),
                'scenario_scope': result['metadata'].get('scenario_scope'),
                'regions': gaps['regions'], 'region_geometries': {rid: mapping(transform(g, region_tf.transform, interleaved=False)) for rid, g in gaps['geometries'].items()},
                'region_summary': gaps['summary'], 'transitions': gaps['transitions'], 'adjacency': gaps['adjacency']}

    def export(self):
        if self.config is None:
            raise InputError('尚未载入分析结果')
        export_id = secrets.token_hex(8)
        folder = self.output_root / ('result_' + export_id)
        stats = run(self.config, folder)
        archive = folder.with_suffix('.zip')
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
            for p in sorted(folder.iterdir()):
                if p.is_file():
                    z.write(p, p.name)
        self.exports[export_id] = archive
        return {'download_url': '/download/' + export_id, 'data_label': stats['data_label'], 'file_count': len(list(folder.iterdir()))}


def create_server(port, workspace):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def send(self, value, status=200, mime='application/json; charset=utf-8'):
            body = json.dumps(value, ensure_ascii=False, allow_nan=False).encode() if isinstance(value, dict) else value
            self.send_response(status)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def host_allowed(self):
            return self.headers.get('Host') in {f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}'}

        def do_GET(self):
            if not self.host_allowed():
                return self.send({'error': '仅接受本机访问'}, 403)
            path = urlparse(self.path).path
            if path.startswith('/api/reference'):
                try:
                    if path == '/api/reference':
                        return self.send(workspace.reference.status())
                    if path.startswith('/api/reference/layers/'):
                        return self.send(workspace.reference.layer(path.removeprefix('/api/reference/layers/')))
                    if path.startswith('/api/reference/figure-assets/'):
                        filename = path.removeprefix('/api/reference/figure-assets/')
                        figure = workspace.reference.integrated_figure(filename)
                        if figure is None:
                            return self.send({'error': '未找到一致版本的图件'}, 404)
                        return self.send(figure, mime='application/pdf' if filename.endswith('.pdf') else 'image/png')
                    if path.startswith('/api/reference/figures/'):
                        figure = workspace.reference.figure(path.removeprefix('/api/reference/figures/'))
                        if figure is None:
                            return self.send({'error': '未找到参考图件'}, 404)
                        return self.send(figure, mime='image/png')
                    if path == '/api/reference/facilities':
                        query = parse_qs(urlparse(self.path).query)
                        return self.send(workspace.reference.facilities(**{key:query.get(key,[default])[0] for key,default in [('q',''),('district',''),('time','14:00')]}))
                    if path.startswith('/api/reference/facilities/'):
                        result = workspace.reference.facility(unquote(path.removeprefix('/api/reference/facilities/')))
                        return self.send(result if result else {'error':'未找到机构'}, 200 if result else 404)
                    return self.send({'error':'未找到参考资源'},404)
                except (ValueError, OSError, KeyError) as error:
                    return self.send({'error':str(error)},422)
            if path == '/api/session':
                with workspace.lock:
                    result = {'loaded': False}
                    if workspace.config is not None:
                        data = validate(workspace.config)
                        result = workspace.present(data, analyze(data))
                    return self.send({'token': workspace.token, 'state': result})
            files = {'/': ('index.html', 'text/html; charset=utf-8'), '/app.js': ('app.js', 'text/javascript; charset=utf-8'), '/style.css': ('style.css', 'text/css; charset=utf-8')}
            if path in files:
                name, mime = files[path]
                return self.send((PACKAGE / 'ui' / name).read_bytes(), mime=mime)
            if path.startswith('/download/'):
                file = workspace.exports.get(path.rsplit('/', 1)[-1])
                if file and file.is_file():
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/zip')
                    self.send_header('Content-Disposition', 'attachment; filename="PediatricGIS_analysis_results.zip"')
                    body = file.read_bytes()
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
            return self.send({'error': '未找到资源'}, 404)

        def do_POST(self):
            if not self.host_allowed() or self.headers.get('X-Workbench-Token') != workspace.token:
                return self.send({'error': '请求不是来自当前工作台'}, 403)
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if length <= 0 or length > 16 * 1024 * 1024:
                    return self.send({'error': '导入内容需为1字节至16MB的JSON'}, 413)
                payload = json.loads(self.rfile.read(length))
                with workspace.lock:
                    if self.path in ('/api/select', '/api/export') and 'expected_revision' in payload and payload['expected_revision'] != workspace.revision:
                        raise InputError('结果已在另一页面变更，请重新载入后再操作')
                    if self.path == '/api/demo':
                        return self.send(workspace.load(PACKAGE / 'demo_config.json'))
                    if self.path == '/api/real':
                        return self.send(workspace.load_real())
                    if self.path == '/api/import':
                        return self.send(workspace.import_bundle(payload))
                    if self.path == '/api/select':
                        return self.send(workspace.select(payload))
                    if self.path == '/api/export':
                        return self.send(workspace.export())
                self.send({'error': '未找到操作'}, 404)
            except (InputError, ValueError, TypeError, KeyError, OSError) as e:
                self.send({'error': str(e)}, 422)

    return ThreadingHTTPServer(('127.0.0.1', port), Handler)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8766)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--output-root', type=Path, default=PACKAGE / 'runs')
    parser.add_argument('--reference-root', type=Path, default=os.environ.get('WPGIS_REFERENCE_DIR'))
    parser.add_argument('--real-root', type=Path, default=os.environ.get('WPGIS_REVIEW_SCENARIO_DIR'))
    args = parser.parse_args()
    workspace = Workspace(args.output_root, reference_root=args.reference_root, real_root=args.real_root)
    if args.config:
        workspace.load(args.config)
    server = create_server(args.port, workspace)
    print(f'Spatial analysis service: http://127.0.0.1:{server.server_port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        workspace.temp.cleanup()
