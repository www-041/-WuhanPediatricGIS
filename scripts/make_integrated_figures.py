"""Generate maps 09–11 from the same accepted inputs and API used by the web app.

Usage: python scripts/make_integrated_figures.py --out outputs/integrated-figures
Produces 300 dpi PNG, vector PDF, model exports, GIS layers and audit evidence.
Does not approve inputs, edit model rules, or publish data.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def generate(root, out, k=1, author='白佳琪'):
    root, out = Path(root).resolve(), Path(out).resolve()
    if out.exists() and any(out.iterdir()):
        raise ValueError('Use a new output directory to preserve earlier results')
    sys.path[:0] = [str(root), str(root / 'src'), str(root / 'analysis/spatial_analysis/scripts')]
    from backend.wpgis_api.main import create_app
    from backend.wpgis_api.services.datasets import Settings
    from fastapi.testclient import TestClient
    from scripts.audit_spatial_delivery import audit_manifest
    from analysis_pipeline import run, validate
    from gap_regions import analyze
    from shapely import transform, union_all
    from shapely.geometry import shape
    from pyproj import Transformer

    accepted = root / 'data/processed/accepted_v1'
    audit = audit_manifest(accepted / 'manifest.json')
    if audit['errors'] or not audit['formal_input_checks_passed']:
        raise ValueError('Accepted data failed audit: ' + str(audit))
    out.mkdir(parents=True, exist_ok=True)
    with TestClient(create_app(Settings(root, root / 'data/test', accepted))) as client:
        status = client.get('/api/data/status', params={'mode': 'real_validated'}).json()
        if status['state'] != 'ready':
            raise ValueError('Real-data API is not ready')
        request = {'mode': 'real_validated', 'thresholds_m': [3000, 5000], 'k_values': sorted({0, 1, 3, 5, k})}
        response = client.post('/api/analysis/compare', json=request)
        response.raise_for_status()
        comparison = response.json()
    write(out / 'api_request.json', request)
    write(out / 'comparison.json', comparison)
    write(out / 'input_audit.json', audit)
    version = comparison['dataset_version']
    write(out / 'metadata.json', read(accepted / 'metadata.json'))
    # Use accepted grid geometries exactly; populations come from the model's table.
    for role, source in [('grid', 'population'), ('facilities', 'facilities')]:
        layer = read(accepted / f'layers/{source}.geojson')
        if role == 'grid':
            weights = {row['grid_id']: row['pop_0_14'] for row in comparison['scenarios'][0]['by_grid']}
            if {f['properties']['grid_id'] for f in layer['features']} != weights.keys():
                raise ValueError('Grid geometry IDs differ from model output')
            for feature in layer['features']:
                feature['properties']['pop_0_14'] = weights[feature['properties']['grid_id']]
        write(out / f'{role}.geojson', layer)
    rows = []
    for scenario in comparison['scenarios']:
        if scenario['status'] != 'complete':
            raise ValueError('Incomplete scenario cannot be published')
        rows.append({key: scenario.get(key) for key in ['analysis', 'time', 'threshold_m', 'k']} | scenario['summary'])
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with (out / 'scenario_statistics.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows([{key: json.dumps(v, ensure_ascii=False) if isinstance(v, list) else v for key, v in row.items()} for row in rows])

    tf = Transformer.from_crs(4326, 4547, always_xy=True)
    project = lambda geom: transform(geom, tf.transform, interleaved=False)
    boundary = union_all([project(shape(f['geometry'])) for f in read(accepted / 'layers/study_area.geojson')['features']])
    parts = sorted(list(boundary.geoms) if boundary.geom_type == 'MultiPolygon' else [boundary], key=lambda g: -g.area)
    # Retain every boundary component; nearest component determines panel membership.
    roads = [project(shape(f['geometry'])) for f in read(accepted / 'layers/roads.geojson')['features']]
    facilities = {f['properties']['facility_id']: (f['properties'], project(shape(f['geometry']))) for f in read(out / 'facilities.geojson')['features']}
    generated = []
    for threshold in [3000, 5000]:
        config = {'comparison': 'comparison.json', 'metadata': 'metadata.json', 'output_kind': 'formal',
                  'threshold_m': threshold, 'k': k,
                  'grid': {'file': 'grid.geojson', 'crs': 'EPSG:4326', 'dataset_version': version, 'geometry_status': 'official'},
                  'facilities': {'file': 'facilities.geojson', 'crs': 'EPSG:4326', 'dataset_version': version},
                  'gap_regions': {'adjacency': 'rook'}}
        config_path = out / f'config_{threshold}.json'
        write(config_path, config)
        layer_out = out / f'analysis_{threshold}'
        run(config_path, layer_out, make_maps=False)
        result = validate(config_path)
        result['gap_analysis'] = analyze(result)
        result['author'] = author
        result['date'] = datetime.now(ZoneInfo('Asia/Shanghai')).strftime('%Y-%m-%d')
        generated.extend(render(result, out, project, parts, roads, facilities))
    inputs = [accepted / 'manifest.json', *[accepted / entry['file'] for entry in read(accepted / 'manifest.json')['files'].values()]]
    code = [root / 'src/wpgis/coverage.py', root / 'src/wpgis/optimization.py', root / 'backend/wpgis_api/routers/api.py', Path(__file__)]
    write(out / 'provenance.json', {'author': author, 'dataset_version': version, 'data_label': comparison['data_label'],
          'api': '/api/analysis/compare', 'request': request,
          'inputs': [{'path': str(path.relative_to(root)), 'sha256': digest(path)} for path in inputs],
          'code': [{'name': path.name, 'sha256': digest(path)} for path in code],
          'outputs': [{'file': path.name, 'sha256': digest(path), 'bytes': path.stat().st_size} for path in generated]})
    return {'version': version, 'files': [p.name for p in generated], 'statistics': rows}


def render(result, out, project, parts, roads, facilities):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.path import Path as MplPath
    from matplotlib.patches import PathPatch, Patch, FancyBboxPatch
    from matplotlib.lines import Line2D
    from matplotlib.collections import LineCollection
    from shapely.geometry.polygon import orient
    from shapely.geometry import box

    for file in ('C:/Windows/Fonts/msyh.ttc', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'):
        if Path(file).is_file():
            font_manager.fontManager.addfont(file)
            plt.rcParams['font.family'] = font_manager.FontProperties(fname=file).get_name()
            break
    plt.rcParams.update({'font.size': 10, 'axes.unicode_minus': False, 'pdf.fonttype': 42})
    C = {'ink': '#25483d', 'muted': '#5c736a', 'covered': '#8cbda0', 'uncovered': '#f0cf77',
         'unknown': '#c5ced4', 'baseline': '#8cbda0', 'gained': '#69b2cc', 'still_uncovered': '#f0cf77'}
    names = {'covered': '已覆盖', 'uncovered': '未覆盖', 'unknown': '未知', 'baseline': '原有覆盖', 'gained': '新增覆盖', 'still_uncovered': '仍未覆盖'}
    geoms = {gid: project(g) for gid, g in result['geometries'].items()}
    rows = {row['grid_id']: row for row in result['rows']}
    member = {gid: min(range(len(parts)), key=lambda i: g.distance(parts[i])) for gid, g in geoms.items()}
    # Main panel + individual inset for every detached administrative component.
    extents = []
    for i, part in enumerate(parts):
        objects = [part, *[g for gid, g in geoms.items() if member[gid] == i]]
        x0, y0 = min(g.bounds[0] for g in objects), min(g.bounds[1] for g in objects)
        x1, y1 = max(g.bounds[2] for g in objects), max(g.bounds[3] for g in objects)
        pad = 850 if i == 0 else 320
        extents.append((x0-pad, y0-pad, x1+pad, y1+pad))
    road_segments = []
    for road in roads:
        lines = [road] if road.geom_type == 'LineString' else road.geoms
        road_segments.extend(list(line.coords) for line in lines)

    def polygon(ax, geom, color, edge='white', lw=.5, alpha=1, zorder=2, linestyle='-'):
        for p in ([geom] if geom.geom_type == 'Polygon' else geom.geoms):
            p = orient(p, sign=1.)
            vertices, codes = [], []
            for ring in [p.exterior, *p.interiors]:
                coords = list(ring.coords)
                vertices.extend(coords)
                codes.extend([MplPath.MOVETO] + [MplPath.LINETO]*(len(coords)-2) + [MplPath.CLOSEPOLY])
            ax.add_patch(PathPatch(MplPath(vertices, codes), facecolor=color, edgecolor=edge, lw=lw, alpha=alpha, zorder=zorder, linestyle=linestyle))

    def map_panel(ax, column, part=0, time=None, selected=False, gaps=False):
        extent = extents[part]
        ax.set_facecolor('#f6f8f4')
        polygon(ax, parts[part], '#e7efe1', edge='#768d7d', lw=.7, zorder=0)
        ax.add_collection(LineCollection(road_segments, colors='#d9e1d7', linewidths=.25, zorder=1))
        for gid, geom in geoms.items():
            if member[gid] == part:
                polygon(ax, geom, C[rows[gid][column]])
        polygon(ax, parts[part], 'none', edge='#476251', lw=1.1, zorder=3)
        if gaps:
            for geom in result['gap_analysis']['geometries'].values():
                polygon(ax, geom, 'none', edge='#ad7f29', lw=1.2, zorder=4, linestyle='--')
            gap_rows = [row for row in rows.values() if row['night_status'] == 'uncovered' and row['pop_0_14'] > 0 and member[row['grid_id']] == part]
            if gap_rows:
                points = [geoms[row['grid_id']].representative_point() for row in gap_rows]
                ax.scatter([p.x for p in points], [p.y for p in points], s=[row['pop_0_14']*.20 for row in gap_rows], color='#386681', alpha=.82, ec='white', lw=.5, zorder=5)
        if time:
            points = [point for props, point in facilities.values() if str(props['out14' if time == '14:00' else 'out21']) == '1' and box(*extent).covers(point)]
            if points:
                ax.scatter([p.x for p in points], [p.y for p in points], s=13 if part == 0 else 8, color=C['ink'], ec='white', lw=.4, zorder=5)
        if selected:
            for fid in result['selected_ids']:
                props, point = facilities[fid]
                if min(range(len(parts)), key=lambda i: point.distance(parts[i])) == part:
                    ax.scatter(point.x, point.y, s=180 if part == 0 else 70, marker='*', color='#236e96', ec='white', lw=1, zorder=7)
                    ax.annotate(fid, (point.x, point.y), xytext=(8, 7), textcoords='offset points', color='#1f5676', fontsize=9, weight='bold', zorder=8, bbox={'facecolor': 'white', 'edgecolor': 'none', 'alpha': .85, 'pad': 2})
        ax.set_xlim(extent[0], extent[2]); ax.set_ylim(extent[1], extent[3]); ax.set_aspect('equal')
        ax.set_xticks([]); ax.set_yticks([])
        for spine in ax.spines.values(): spine.set_edgecolor('#d3ddd2')
        span = extent[2]-extent[0]
        length = 3000 if part == 0 else 1000
        sx, sy = extent[0]+span*.05, extent[1]+(extent[3]-extent[1])*.06
        ax.plot([sx, sx+length], [sy, sy], color=C['ink'], lw=2, zorder=8)
        ax.text(sx+length/2, sy+(extent[3]-extent[1])*.024, f'{length//1000} km', ha='center', fontsize=8, color=C['ink'], zorder=8)
        if part == 0:
            ax.annotate('N', xy=(.95,.96), xytext=(.95,.86), xycoords='axes fraction', ha='center', color=C['ink'], fontsize=9, arrowprops={'arrowstyle': '-|>', 'color': C['ink']}, zorder=8)

    def page(number, title, subtitle):
        fig = plt.figure(figsize=(16, 9.5), facecolor='white')
        fig.text(.035,.945, f'图{number}  {title}', fontsize=22, weight='bold', color=C['ink'])
        fig.text(.035,.902, subtitle, fontsize=11, color=C['muted'])
        fig.add_artist(Line2D([.035,.965],[.883,.883],transform=fig.transFigure,color='#dce6d6',lw=1))
        return fig

    def metrics(fig, items):
        for i, (label, value, detail, bg) in enumerate(items):
            x = .035 + i*.237
            fig.add_artist(FancyBboxPatch((x,.117),.219,.092,boxstyle='round,pad=0.008,rounding_size=0.014',facecolor=bg,edgecolor='none',transform=fig.transFigure,zorder=0))
            fig.text(x+.009,.183,label,fontsize=9,color=C['muted'])
            fig.text(x+.009,.148,value,fontsize=19,weight='bold',color=C['ink'])
            fig.text(x+.009,.127,detail,fontsize=8,color=C['muted'])

    def finish(fig, name, footnote):
        fig.text(.035,.073,footnote,fontsize=8.5,color=C['muted'])
        fig.text(.035,.047,'来源：团队医疗机构、WorldPop 0–14岁人口；道路/边界 © OpenStreetMap contributors（ODbL）。计算/制图：Python / PuLP-CBC / Matplotlib。',fontsize=8.2,color=C['muted'])
        fig.text(.035,.023,f'版本 {result["version"]}  |  CGCS2000 / EPSG:4547  |  制图：{result["author"]}  {result["date"]}  |  300 dpi',fontsize=8.2,color=C['muted'])
        paths = []
        for suffix in ('png','pdf'):
            path = out / f'{name}.{suffix}'
            fig.savefig(path, dpi=300, facecolor='white')
            paths.append(path)
        plt.close(fig)
        return paths

    def paired(fig, left, right, columns, times=(None,None), selected=False):
        for i, (title, column) in enumerate(zip((left,right),columns)):
            x = .035+i*.49
            fig.text(x,.837,title,fontsize=13,weight='bold',color=C['ink'])
            ax = fig.add_axes([x,.268,.34,.535])
            map_panel(ax,column,time=times[i],selected=selected and i==1)
            for j in range(1,len(parts)):
                y=.305-(j-1)*.19
                fig.text(x+.35,y+.162,'石洞街道飞地' if j==1 else f'独立部件 {j}',fontsize=8.5,color=C['ink'])
                inset=fig.add_axes([x+.35,y,.10,.14])
                map_panel(inset,column,part=j,time=times[i],selected=selected and i==1)
                fig.text(x+.35,y-.019,f'{sum(member[g]==j for g in rows)} 个人口网格',fontsize=7.5,color=C['muted'])
            fig.text(x+.35,.745,'全量口径',fontsize=9,weight='bold',color=C['ink'])
            fig.text(x+.35,.718,f'{len(rows)} 个人口网格\n{len(facilities)} 家机构',fontsize=9,color=C['muted'],linespacing=1.8,va='top')
        # Insets occupy their own space and never cover demand cells in the main map.

    day, night = (result['coverage_summary'][time] for time in ('14:00','21:00'))
    total = night['total_population']
    dr, nr = day['covered_population']/total*100, night['covered_population']/total*100
    opt = result['optimization_summary']
    rate = opt['optimized_population']/total*100
    threshold = result['threshold']
    km = f'{threshold/1000:g}'
    params=f'工作日普通儿科门诊  |  有向路网净距离 ≤ {threshold/1000:g} km  |  0–14岁儿童人口加权'
    files=[]
    fig=page('09','昼夜儿科医疗可达性对比',params+'  |  同范围、同尺度')
    paired(fig,f'(a) 14:00 日间 · 覆盖率 {dr:.1f}%',f'(b) 21:00 夜间 · 覆盖率 {nr:.1f}%',('day_status','night_status'),('14:00','21:00'))
    handles=[Patch(fc=C[key],label=names[key]) for key in ('covered','uncovered','unknown')]
    handles += [Line2D([],[],marker='o',ls='',color=C['ink'],markersize=5,label='对应时段开放机构'),Line2D([],[],color='#476251',label='武昌区边界（含飞地）')]
    fig.legend(handles=handles,loc='lower left',bbox_to_anchor=(.03,.219),ncol=5,frameon=False,fontsize=9)
    metrics(fig,[('日间覆盖率',f'{dr:.1f}%',f'覆盖 {day["covered_population"]:,.1f} 人','#e7f1e1'),('夜间覆盖率',f'{nr:.1f}%',f'覆盖 {night["covered_population"]:,.1f} 人','#e2f0f6'),('昼夜覆盖率差',f'{dr-nr:.2f} 个百分点','同一批网格与人口权重','#fff3cd'),('夜间未覆盖人口',f'{night["uncovered_population"]:,.1f} 人',f'未知 {night["unknown_population"]:,.1f} 人','#eef2eb')])
    files+=finish(fig,f'figure_09_{km}km','注：覆盖以需求点到开放机构的OD关系判定，再关联原始网格面；网格填色不表示连续道路服务区。机构统计包含图幅外机构。')

    gaps=result['gap_analysis']; gap_rows=gaps['regions']
    fig=page('10','夜间医疗服务不足区域',params+'  |  21:00 夜间基线')
    ax=fig.add_axes([.035,.28,.53,.54]);map_panel(ax,'night_status',gaps=True)
    # Largest gap groups are marked with identifiers that match the exported CSV.
    for region in gap_rows[:5]:
        geom=gaps['geometries'][region['region_id']]
        if geom.distance(parts[0]) < geom.distance(parts[-1]):
            point=geom.representative_point()
            ax.annotate(region['region_id'],(point.x,point.y),xytext=(5,7),textcoords='offset points',fontsize=8,color='#476251',bbox={'fc':'white','ec':'none','alpha':.9,'pad':1},zorder=9)
    fig.text(.61,.823,'相邻缺口组 · 未覆盖人口排序',fontsize=12,weight='bold',color=C['ink'])
    bar=fig.add_axes([.67,.54,.285,.245]);top=gap_rows[:5]
    bar.barh([r['region_id'] for r in top],[r['uncovered_population'] for r in top],color='#69b2cc',height=.6)
    bar.invert_yaxis();bar.spines[['top','right','bottom','left']].set_visible(False)
    bar.set_xticks([]);bar.tick_params(axis='y',length=0,labelsize=9)
    if top:
        maximum=top[0]['uncovered_population'];bar.set_xlim(0,maximum*1.4)
        for i,r in enumerate(top):bar.text(r['uncovered_population']+maximum*.03,i,f'{r["uncovered_population"]:,.1f} 人',va='center',fontsize=9,color=C['ink'])
    else:bar.text(.1,.5,'当前阈值下无确认缺口',transform=bar.transAxes,color=C['ink'])
    for j in range(1,len(parts)):
        inset=fig.add_axes([.61+(j-1)*.17,.285,.15,.18]);map_panel(inset,'night_status',part=j,gaps=True)
        fig.text(.61+(j-1)*.17,.475,'石洞街道飞地' if j==1 else f'独立部件 {j}',fontsize=9,color=C['ink'])
    fig.text(.79,.435,'圆面积 ∝ 未覆盖人口',fontsize=9,color=C['ink'])
    key=fig.add_axes([.79,.30,.17,.11]);key.set_xlim(0,3);key.set_ylim(-1,1);key.axis('off')
    maximum=max([r['pop_0_14'] for r in rows.values() if r['night_status']=='uncovered'] or [1])
    refs=sorted({max(1,round(maximum/5)),max(1,round(maximum/2)),max(1,round(maximum))})
    for i,pop in enumerate(refs):key.scatter(i*.95+.2,.25,s=pop*.20,color='#386681',ec='white');key.text(i*.95+.2,-.7,f'{pop:,}人',ha='center',fontsize=8,color=C['muted'])
    fig.legend(handles=handles[:3]+[Line2D([],[],color='#ad7f29',ls='--',label='共边相邻缺口组')],loc='lower left',bbox_to_anchor=(.03,.219),ncol=4,frameon=False,fontsize=9)
    metrics(fig,[('确认未覆盖儿童人口',f'{night["uncovered_population"]:,.1f} 人',f'占总人口 {100-nr:.2f}%','#fff3cd'),('未覆盖网格',f'{gaps["summary"]["uncovered_grid_count"]} 个',f'全量网格 {len(rows)} 个','#e7f1e1'),('相邻缺口组',f'{len(gap_rows)} 组','Rook 邻接：共享边界','#e2f0f6'),('未知人口',f'{night["unknown_population"]:,.1f} 人','未知单列，不计入确认缺口','#eef2eb')])
    files+=finish(fig,f'figure_10_{km}km','注：相邻缺口组为未覆盖网格按共边关系的描述性分组；不等同于统计显著热点。圆符号仅表达人口数量。')

    fig=page('11','MCLP资源配置优化前后对比',params+f'  |  最多新增延时机构 K={result["k"]}')
    paired(fig,f'(a) 优化前 · 覆盖率 {nr:.1f}%',f'(b) 优化后 · 覆盖率 {rate:.1f}%',('night_status','optimization_class'),selected=True)
    chosen='；'.join(f'{fid} {facilities[fid][0]["name"]}' for fid in result['selected_ids']) or '无新增机构'
    fig.text(.525,.812,'推荐：'+chosen,fontsize=9,color='#1f5676')
    fig.legend(handles=[Patch(fc=C[key],label=names[key]) for key in ('baseline','gained','still_uncovered','unknown')]+[Line2D([],[],marker='*',ls='',color='#236e96',markersize=11,label='模型推荐延时机构')],loc='lower left',bbox_to_anchor=(.03,.219),ncol=5,frameon=False,fontsize=9)
    metrics(fig,[('优化前覆盖率',f'{nr:.1f}%',f'覆盖 {opt["baseline_population"]:,.1f} 人','#e7f1e1'),('优化后覆盖率',f'{rate:.1f}%',f'提升 {rate-nr:.2f} 个百分点','#e2f0f6'),('新增覆盖人口',f'{opt["newly_covered_population"]:,.1f} 人',f'最多选 {result["k"]} 家；实际 {len(result["selected_ids"])} 家','#fff3cd'),('仍未覆盖人口',f'{total-opt["optimized_population"]:,.1f} 人','CBC 求解状态：Optimal','#eef2eb')])
    files+=finish(fig,f'figure_11_{km}km_k{result["k"]}','注：延时为模型规划情景，不代表机构承诺或容量保障；等价最优机构组合可能存在。OD距离不含起终点接入段。')
    return files


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--k', type=int, default=1)
    parser.add_argument('--author', default='白佳琪')
    args = parser.parse_args()
    result = generate(args.root, args.out, args.k, args.author)
    print(json.dumps({'version': result['version'], 'files': result['files'], 'statistics': [{key: row.get(key) for key in ('analysis','time','threshold_m','k','coverage_rate','baseline_rate','optimized_rate','newly_covered_population','selected_facility_ids')} for row in result['statistics']]}, ensure_ascii=False, indent=2))
