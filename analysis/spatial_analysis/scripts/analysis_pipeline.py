"""Spatial analysis D03-D06: validate exported model results, join grids and make maps.

Reads the existing /api/analysis/download?format=json result. Does not compute
coverage, solve optimization, approve datasets, or modify its input files.
"""
from pathlib import Path
import argparse,csv,json,math,hashlib,sys
from collections import Counter
from datetime import datetime

def transform(function,geometry):
    from shapely import transform as transform_geometry
    return transform_geometry(geometry,function,interleaved=False)

class InputError(ValueError):pass

def require(ok,message):
    if not ok:raise InputError(message)
def number(value,where):
    require(not isinstance(value,bool),f'{where}: 布尔值不能作为数值')
    try:v=float(value)
    except (TypeError,ValueError):raise InputError(f'{where}: 缺少有效数值')
    require(math.isfinite(v) and v>=0,f'{where}: 数值必须非负且有限');return v
def same(a,b,where):require(math.isclose(number(a,where),number(b,where),rel_tol=1e-9,abs_tol=1e-6),f'{where}: 统计/参数不一致 ({a} vs {b})')
def readjson(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def writejson(path,obj):path.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def writecsv(path,rows):
    if not rows:return
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def index_rows(rows,key,where):
    require(isinstance(rows,list) and bool(rows),f'{where}: 没有记录')
    result={}
    for row in rows:
        identifier=row.get(key)
        require(isinstance(identifier,str) and identifier.strip()==identifier and identifier,f'{where}: {key} 缺失或含首尾空格')
        require(identifier not in result,f'{where}: 重复 {key}={identifier}');result[identifier]=row
    return result
def match_ids(expected,actual,where):
    missing=sorted(set(expected)-set(actual));extra=sorted(set(actual)-set(expected))
    require(not missing and not extra,f'{where}: ID不匹配，缺失={missing[:8]}，多余={extra[:8]}')
def optional_context(obj,label,version,where):
    if 'data_label' in obj:require(obj['data_label']==label,f'{where}: 数据标签不一致')
    if 'dataset_version' in obj:require(obj['dataset_version']==version,f'{where}: 数据版本不一致')

def validate(config_path, *, k_override=None):
    """Validate everything before creating any result files."""
    from shapely.geometry import shape
    from pyproj import CRS
    config_path=Path(config_path).resolve();config=readjson(config_path);root=config_path.parent
    if k_override is not None:
        config['k'] = k_override
    def resolve(value):
        require(isinstance(value,str) and value.strip(), '配置缺少文件路径')
        return (root/value).resolve()
    paths={k:resolve(config[k]) for k in ['comparison','metadata']}
    paths['grid']=resolve(config['grid']['file'])
    if config.get('facilities'):paths['facilities']=resolve(config['facilities']['file'])
    data=readjson(paths['comparison']);meta=readjson(paths['metadata']);grid=readjson(paths['grid'])
    mode=config.get('output_kind','review');require(mode in ['synthetic','review','formal'],'output_kind 必须为 synthetic/review/formal')
    label=data.get('data_label');version=data.get('dataset_version')
    require(isinstance(label,str) and label.strip() and len(label.encode('utf-8'))<=40,'缺少有效 data_label 或字段过长')
    require(isinstance(version,str) and version.strip(),'结果缺少 dataset_version')
    require(label==meta.get('data_label'),'结果与 metadata 的 data_label 不一致')
    require(version==(meta.get('source_version') or meta.get('study_area_version')),'结果与 metadata 的版本不一致')
    require(config['grid'].get('dataset_version')==version,'网格描述与结果版本不一致')
    if mode=='synthetic':require(label=='SYNTHETIC_TEST_ONLY','合成模式仅接受 SYNTHETIC_TEST_ONLY')
    else:require(label!='SYNTHETIC_TEST_ONLY','合成结果必须选择 synthetic 输出模式')
    if mode=='formal':
        require(label=='REAL_VALIDATED' and meta.get('acceptance_status')=='accepted','正式输出要求上游已有正式验收记录')
        require(config['grid'].get('geometry_status')=='official','正式输出需要正式人口网格面')
    require(data.get('day_type')=='weekday' and data.get('service')=='outpatient_pediatrics','仅支持现有工作日普通儿科门诊结果')
    require(grid.get('type')=='FeatureCollection','网格必须为 FeatureCollection')
    optional_context(grid,label,version,'网格顶层')
    features=grid.get('features');require(isinstance(features,list),'网格缺少 features')
    gridrows=[];geometries={}
    for feature in features:
        props=feature.get('properties',{});gid=props.get('grid_id');g=shape(feature['geometry'])
        require(g.geom_type in ['Polygon','MultiPolygon'] and not g.is_empty and g.is_valid and g.area>0,f'网格 {gid}: 需要有效面几何')
        require(all(math.isfinite(v) for v in g.bounds),f'网格 {gid}: 坐标不是有限数值')
        optional_context(props,label,version,f'网格 {gid}')
        gridrows.append({'grid_id':gid,'pop_0_14':number(props.get('pop_0_14'),f'网格 {gid} 人口')});geometries[gid]=g
    grids=index_rows(gridrows,'grid_id','网格面');crs=CRS.from_user_input(config['grid']['crs'])
    require(all(len(gid.encode('utf-8'))<=40 for gid in grids),'GRID_ID 超出40字节输出字段长度')
    if crs.is_geographic:
        require(all(-180<=g.bounds[0]<=g.bounds[2]<=180 and -90<=g.bounds[1]<=g.bounds[3]<=90 for g in geometries.values()),'地理坐标越界；请检查 CRS')
    threshold=number(config['threshold_m'],'threshold_m');require(threshold>0,'阈值必须大于0')
    scenarios=data.get('scenarios');require(isinstance(scenarios,list),'结果缺少 scenarios')
    def pick(kind,time,k=None):
        found=[s for s in scenarios if s.get('analysis')==kind and s.get('time')==time and number(s.get('threshold_m'),'情景阈值')==threshold and (kind!='optimization' or s.get('k')==k)]
        require(len(found)==1,f'{kind}/{time}/{threshold}/K={k}: 必须有且只有一个情景')
        s=found[0];optional_context(s,label,version,'情景')
        require(s.get('status') in ['complete','incomplete'],f'情景不可用: {s.get("status")}')
        return s
    populations={gid:r['pop_0_14'] for gid,r in grids.items()};total=sum(populations.values())
    cover={};stats={}
    for time in ['14:00','21:00']:
        s=pick('coverage',time);summary=s.get('summary',{});rows=index_rows(s.get('by_grid'),'grid_id',f'{time}结果')
        match_ids(grids,rows,f'{time}结果');optional_context(summary,label,version,f'{time}汇总')
        require(summary.get('scenario_time')==time and summary.get('day_type')=='weekday' and summary.get('service_type')=='outpatient_pediatrics',f'{time}: 汇总时段/服务口径不符')
        same(summary.get('threshold_m'),threshold,f'{time}汇总阈值')
        sums={s:0. for s in ['covered','uncovered','unknown']}
        for gid,row in rows.items():
            optional_context(row,label,version,f'{time}/{gid}');same(row.get('pop_0_14'),populations[gid],f'{time}/{gid}人口')
            require(row.get('scenario_time')==time,f'{gid}: 行时段不一致');same(row.get('threshold_m'),threshold,f'{gid}行阈值')
            state=row.get('coverage_status');require(state in sums,f'{gid}: 缺失/非法覆盖状态，不能默认为未覆盖')
            expected={'covered':True,'uncovered':False,'unknown':None}[state]
            if 'covered' in row:require(row['covered'] is expected,f'{gid}: covered 与 coverage_status 矛盾')
            if 'covered_population' in row:same(row['covered_population'],populations[gid] if state=='covered' else 0,f'{gid}逐格覆盖人口')
            sums[state]+=populations[gid]
        same(summary.get('total_population'),total,f'{time}总人口')
        for state,value in sums.items():same(summary.get(state+'_population'),value,f'{time}/{state}人口')
        if total:same(summary.get('coverage_rate'),sums['covered']/total*100,f'{time}覆盖率')
        else:require(summary.get('coverage_rate') is None,f'{time}: 总人口为0时覆盖率应为空')
        if any(row['coverage_status']=='unknown' for row in rows.values()):require(s['status']=='incomplete' and summary.get('is_complete') is False,f'{time}: 未知状态不得标为完整')
        cover[time]=rows;stats[time]={'total_population':total,**{s+'_population':v for s,v in sums.items()}}
    facilities={};facility_geometries={}
    if 'facilities' in paths:
        desc=config['facilities'];require(desc.get('dataset_version')==version,'医院点与结果版本不一致')
        layer=readjson(paths['facilities']);require(layer.get('type')=='FeatureCollection','医院点必须为 FeatureCollection');optional_context(layer,label,version,'医院图层')
        records=[]
        for f in layer['features']:
            props=f['properties'];g=shape(f['geometry']);require(g.geom_type=='Point' and not g.is_empty and all(math.isfinite(v) for v in g.bounds),'医院需要有效点几何')
            optional_context(props,label,version,'医院点');records.append(props);facility_geometries[props.get('facility_id')]=g
        facilities=index_rows(records,'facility_id','医院点');CRS.from_user_input(desc['crs'])
    opt=None;k=config.get('k');selected=[];optstats=None
    if k is not None:
        require(type(k) is int and k>=0,'k 必须为非负整数或 null')
        # Require and reconcile K=0 as well as the selected scenario.
        for kk in sorted({0,k}):
            s=pick('optimization','21:00',kk);summary=s.get('summary',{});rows=index_rows(s.get('by_grid'),'grid_id',f'K={kk}优化')
            require(s['status']=='complete' and summary.get('solver_status')=='Optimal',f'K={kk}: 优化未完成最优求解')
            match_ids(grids,rows,f'K={kk}优化');optional_context(summary,label,version,'优化汇总')
            require(summary.get('k')==kk and summary.get('baseline_time')=='21:00' and summary.get('day_type')=='weekday' and summary.get('service_type')=='outpatient_pediatrics','优化汇总口径不一致')
            same(summary.get('threshold_m'),threshold,'优化阈值')
            ids=summary.get('selected_facility_ids');require(isinstance(ids,list) and all(isinstance(i,str) and i for i in ids),'优化机构 ID 不合法')
            require(len(ids)==len(set(ids)) and len(ids)<=kk,'推荐机构重复或数量超过K')
            require(set(ids)<=set(facilities),'推荐机构缺少医院点几何')
            sums={'baseline_population':0.,'optimized_population':0.,'newly_covered_population':0.}
            for gid,row in rows.items():
                optional_context(row,label,version,f'优化/{gid}');same(row.get('pop_0_14'),populations[gid],f'优化/{gid}人口')
                b,o,g=(row.get(key) for key in ['baseline_covered','optimized_covered','gained_coverage'])
                require(all(type(v) is bool for v in [b,o,g]),f'{gid}: 优化标志必须为布尔值，不可把缺失转为False')
                require(cover['21:00'][gid]['coverage_status']!='unknown',f'{gid}: 未知夜间基线不能输出确定优化结论')
                require(b==(cover['21:00'][gid]['coverage_status']=='covered'),f'{gid}: 优化基线与21:00不一致')
                require(not(b and not o) and g==(o and not b),f'{gid}: 优化覆盖关系矛盾')
                if kk==0:require(o==b and not g,'K=0 不得新增覆盖')
                for field,flag in [('baseline_population',b),('optimized_population',o),('newly_covered_population',g)]:
                    if flag:sums[field]+=populations[gid]
            for field,value in sums.items():same(summary.get(field),value,f'K={kk}/{field}')
            same(sums['baseline_population']+sums['newly_covered_population'],sums['optimized_population'],'优化人口守恒')
            for field,amount in [('baseline_rate',sums['baseline_population']),('optimized_rate',sums['optimized_population'])]:
                if total:same(summary.get(field),amount/total*100,f'K={kk}/{field}')
                else:require(summary.get(field) is None,'总人口为0时优化比例应为空')
            if kk==k:opt=rows;selected=ids;optstats=sums
    joined=[]
    transitions={('covered','covered'):'both_covered',('covered','uncovered'):'night_lost',('uncovered','covered'):'night_gained',('uncovered','uncovered'):'both_uncovered'}
    for gid in sorted(grids):
        day=cover['14:00'][gid]['coverage_status'];night=cover['21:00'][gid]['coverage_status'];pop=populations[gid]
        row={'grid_id':gid,'pop_0_14':pop,'day_status':day,'night_status':night,'day_night_change':transitions.get((day,night),'unknown'),'confirmed_night_gap_population':pop if night=='uncovered' else 0.,'unknown_night_population':pop if night=='unknown' else 0.,'baseline_covered':None,'optimized_covered':None,'gained_coverage':None,'optimization_class':'pending_input','threshold_m':threshold,'k':k,'dataset_version':version,'data_label':label}
        if opt:
            row.update({key:opt[gid][key] for key in ['baseline_covered','optimized_covered','gained_coverage']})
            row['optimization_class']='baseline' if row['baseline_covered'] else 'gained' if row['gained_coverage'] else 'still_uncovered'
        joined.append(row)
    return {'config':config,'paths':paths,'data':data,'metadata':meta,'geometries':geometries,'crs':crs,'rows':joined,'coverage_summary':stats,'optimization_summary':optstats,'selected_ids':selected,'facility_geometries':facility_geometries,'mode':mode,'label':label,'version':version,'threshold':threshold,'k':k}

def render_maps(result,out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.path import Path as MplPath
    from matplotlib.patches import PathPatch,Patch
    from shapely.geometry.polygon import orient
    from pyproj import Transformer
    font=Path('C:/Windows/Fonts/msyh.ttc')
    if font.exists():font_manager.fontManager.addfont(str(font));plt.rcParams['font.family']=font_manager.FontProperties(fname=str(font)).get_name()
    else:plt.rcParams['font.sans-serif']=['Noto Sans CJK SC','SimHei','DejaVu Sans']
    plt.rcParams.update({'axes.unicode_minus':False,'font.size':10})
    target=result['crs'] if result['mode']=='synthetic' else 'EPSG:4547'
    tf=Transformer.from_crs(result['crs'],target,always_xy=True)
    geoms={gid:transform(tf.transform,g) for gid,g in result['geometries'].items()}
    extent_geoms=list(geoms.values())
    if result['selected_ids']:
        ft=Transformer.from_crs(result['config']['facilities']['crs'],target,always_xy=True)
        extent_geoms.extend(transform(ft.transform,result['facility_geometries'][fid]) for fid in result['selected_ids'])
    x0=min(g.bounds[0] for g in extent_geoms);x1=max(g.bounds[2] for g in extent_geoms);y0=min(g.bounds[1] for g in extent_geoms);y1=max(g.bounds[3] for g in extent_geoms);span=max(x1-x0,y1-y0);pad=span*.10
    extent=(x0-pad,x1+pad,y0-pad,y1+pad)
    palette={'covered':'#77a88d','uncovered':'#d5a08b','unknown':'#dac889','baseline':'#77a88d','gained':'#7ca9bd','still_uncovered':'#d5a08b','pending_input':'#d8ddd2'}
    names={'covered':'已覆盖','uncovered':'未覆盖','unknown':'未知','baseline':'原有覆盖','gained':'新增覆盖','still_uncovered':'仍未覆盖','pending_input':'结果未接入'}
    watermark={'synthetic':'合成测试 · 非武汉分析结论','review':'待验收结果 · 核查用图','formal':'正式数据结果关联图'}[result['mode']]
    if result['label'] == 'REAL_SOURCE_SCENARIO':
        watermark = '真实数据试算 · 路网净距离 · 待验收'
    def panel(ax,column,title,show_selected=False):
        for row in result['rows']:
            geom=geoms[row['grid_id']];polygons=[geom] if geom.geom_type=='Polygon' else list(geom.geoms)
            for polygon in polygons:
                # Compound paths preserve holes; do not fill only the exterior ring.
                polygon=orient(polygon,sign=1.);vertices=[];codes=[]
                for ring in [polygon.exterior,*polygon.interiors]:
                    coords=list(ring.coords);vertices.extend(coords);codes.extend([MplPath.MOVETO]+[MplPath.LINETO]*(len(coords)-2)+[MplPath.CLOSEPOLY])
                ax.add_patch(PathPatch(MplPath(vertices,codes),facecolor=palette[row[column]],edgecolor='white',lw=1.1))
            if len(geoms)<=15:
                q=geom.representative_point();ax.annotate(row['grid_id'],(q.x,q.y),xytext=(0,24 if show_selected else 14),textcoords='offset points',ha='center',va='center',fontsize=10,zorder=6)
        if show_selected and result['selected_ids']:
            desc=result['config']['facilities'];ft=Transformer.from_crs(desc['crs'],target,always_xy=True)
            for fid in result['selected_ids']:
                q=transform(ft.transform,result['facility_geometries'][fid]);ax.scatter(q.x,q.y,marker='*',s=150,facecolor='#182e46',edgecolor='white',lw=.8,zorder=4)
                ax.annotate(fid,(q.x,q.y),xytext=(7,7),textcoords='offset points',fontsize=9,zorder=5)
        ax.set_xlim(extent[:2]);ax.set_ylim(extent[2:]);ax.set_aspect('equal');ax.set_xticks([]);ax.set_yticks([]);ax.set_title(title,loc='left',fontsize=13,pad=12);ax.set_facecolor('#f2f5f8')
        for spine in ax.spines.values():spine.set_color('#d9e2e8')
        if result['mode']!='synthetic':
            length=10**math.floor(math.log10(span/4));sx=extent[0]+span*.06;sy=extent[2]+span*.05
            ax.plot([sx,sx+length],[sy,sy],color='#182e46',lw=2);ax.text(sx,sy+span*.02,f'{length:g} m',fontsize=9)
            ax.annotate('N',xy=(.94,.94),xytext=(.94,.82),xycoords='axes fraction',ha='center',arrowprops={'arrowstyle':'-|>'})
    def page(title,cols,filename,legend_keys):
        fig,axes=plt.subplots(1,len(cols),figsize=(13,7.7),squeeze=False)
        fig.subplots_adjust(left=.045,right=.96,top=.79,bottom=.23,wspace=.14)
        fig.text(.045,.94,title,fontsize=22,fontweight='bold',color='#19334f')
        fig.text(.045,.885,f'{watermark} | 阈值 {result["threshold"]:g} m | 工作日普通儿科门诊',fontsize=12,color='#8b562a' if result['mode']!='formal' else '#52677c')
        for ax,(column,subtitle,selected) in zip(axes[0],cols):panel(ax,column,subtitle,selected)
        handles=[Patch(facecolor=palette[key],label=names[key]) for key in legend_keys]
        if any(c[2] for c in cols):
            from matplotlib.lines import Line2D
            handles.append(Line2D([],[],linestyle='',marker='*',color='#182e46',markersize=12,label='模型推荐机构'))
        fig.legend(handles=handles,loc='lower left',bbox_to_anchor=(.04,.13),ncol=4,frameon=False)
        night=result['coverage_summary']['21:00'];note=f'夜间：已覆盖 {night["covered_population"]:g}；未覆盖 {night["uncovered_population"]:g}；未知 {night["unknown_population"]:g}（人口）'
        if any(c[2] for c in cols):
            opt=result['optimization_summary'];note=f'覆盖人口：基线 {opt["baseline_population"]:g} → 优化后 {opt["optimized_population"]:g}；新增 {opt["newly_covered_population"]:g}'
        fig.text(.045,.09,note,fontsize=10,color='#52677c')
        fig.text(.045,.049,f'数据版本：{result["version"]}  |  空间分析 D03–D06  |  '+('抽象测试面，不对应实际行政区' if result['mode']=='synthetic' else 'CGCS2000 / EPSG:4547'),fontsize=9,color='#52677c')
        fig.savefig(out/filename,dpi=180,facecolor='white');plt.close(fig)
    page('图09  昼夜儿科医疗可达性对比',[('day_status','14:00 日间',False),('night_status','21:00 夜间',False)],'map09_day_night.png',['covered','uncovered','unknown'])
    # Map10 expresses confirmed gap population quantitatively, while retaining unknown.
    fig,ax=plt.subplots(figsize=(11,8));fig.subplots_adjust(left=.06,right=.96,top=.80,bottom=.21)
    panel(ax,'night_status','21:00 夜间状态及未覆盖人口')
    if result.get('gap_analysis'):
        from matplotlib.collections import LineCollection
        groups=result['gap_analysis'];lines=[]
        for geom in groups['geometries'].values():
            polygons=[geom] if geom.geom_type=='Polygon' else list(geom.geoms)
            lines.extend(list(r.coords) for p in polygons for r in [p.exterior,*p.interiors])
        if lines:ax.add_collection(LineCollection(lines,colors='#935b3d',linewidths=1.3,linestyles='--',zorder=4))
    gaps=[r for r in result['rows'] if r['night_status']=='uncovered' and r['pop_0_14']>0]
    maxpop=max([r['pop_0_14'] for r in gaps] or [1.])
    for row in gaps:
        q=geoms[row['grid_id']].representative_point();ax.scatter(q.x,q.y,s=500*row['pop_0_14']/maxpop,facecolor='#6d2437',alpha=.65,edgecolor='white',zorder=3)
    fig.text(.06,.94,'图10  夜间未覆盖儿童人口',fontsize=22,fontweight='bold',color='#19334f');fig.text(.06,.885,watermark+f' | 阈值 {result["threshold"]:g} m | 圆面积与未覆盖人口成正比',fontsize=11,color='#8b562a')
    handles=[Patch(facecolor=palette[key],label=names[key]) for key in ['covered','uncovered','unknown']]
    if result.get('gap_analysis',{}).get('regions'):
        from matplotlib.lines import Line2D
        handles.append(Line2D([],[],color='#935b3d',ls='--',label='相邻缺口网格组'))
    if gaps:
        from matplotlib.lines import Line2D
        handles.append(Line2D([],[],linestyle='',marker='o',markersize=math.sqrt(500),markerfacecolor='#6d2437',markeredgecolor='white',alpha=.65,label=f'{maxpop:g} 人（面积参照）'))
    fig.legend(handles=handles,loc='lower left',bbox_to_anchor=(.06,.125),ncol=4,frameon=False)
    ns=result['coverage_summary']['21:00'];fig.text(.06,.085,f'确认未覆盖人口 {ns["uncovered_population"]:g}；未知人口 {ns["unknown_population"]:g}。未知与未接入结果不计入确认缺口。',fontsize=10)
    fig.text(.06,.043,f'版本：{result["version"]} | '+('抽象合成测试面' if result['mode']=='synthetic' else 'CGCS2000 / EPSG:4547'),fontsize=9,color='#52677c');fig.savefig(out/'map10_night_gap.png',dpi=180,facecolor='white');plt.close(fig)
    if result['k'] is not None:page('图11  夜间优化前后对比',[('night_status','K=0 夜间基线',False),('optimization_class',f'K={result["k"]} 优化覆盖分组',True)],'map11_optimization.png',['baseline','gained','still_uncovered','unknown'])

def run(config_path,out,make_maps=True):
    from shapely.geometry import mapping
    from pyproj import Transformer,CRS
    import shapefile
    result=validate(config_path);out=Path(out)
    from gap_regions import analyze, export as export_regions
    gap_analysis=analyze(result)
    result['gap_analysis']=gap_analysis
    require(not out.exists() or not any(out.iterdir()),'输出目录已有文件，请使用新目录，避免覆盖成果')
    out.mkdir(parents=True,exist_ok=True)
    rows=result['rows'];writecsv(out/'grid_analysis_join.csv',rows)
    writecsv(out/'night_gap_register.csv',[{key:r[key] for key in ['grid_id','pop_0_14','night_status','confirmed_night_gap_population','unknown_night_population','dataset_version','data_label']} for r in rows])
    tf=Transformer.from_crs(result['crs'],4326,always_xy=True)
    features=[{'type':'Feature','geometry':mapping(transform(tf.transform,result['geometries'][r['grid_id']])),'properties':r} for r in rows]
    writejson(out/'analysis_grid_4326.geojson',{'type':'FeatureCollection','data_label':result['label'],'dataset_version':result['version'],'output_kind':result['mode'],'features':features})
    projected=result['crs'] if result['mode']=='synthetic' else CRS.from_epsg(4547)
    tf=Transformer.from_crs(result['crs'],projected,always_xy=True)
    w=shapefile.Writer(str(out/'analysis_grid.shp'),shapeType=shapefile.POLYGON,encoding='utf-8')
    for n,t,s,d in [('GRID_ID','C',40,0),('POP_0_14','N',20,6),('DAY_STAT','C',16,0),('NIGHT_STAT','C',16,0),('CHANGE','C',24,0),('OPT_CLASS','C',24,0),('DATA_LABEL','C',40,0)]:w.field(n,t,s,d)
    from shapely.geometry.polygon import orient
    for row in rows:
        require(len(row['grid_id'].encode('utf-8'))<=40,'GRID_ID超出Shapefile字段长度，请用GeoJSON')
        g=transform(tf.transform,result['geometries'][row['grid_id']]);parts=[g] if g.geom_type=='Polygon' else list(g.geoms);rings=[]
        for polygon in parts:
            polygon=orient(polygon,sign=-1.);rings.append(list(polygon.exterior.coords));rings.extend(list(r.coords) for r in polygon.interiors)
        w.poly(rings);w.record(row['grid_id'],row['pop_0_14'],row['day_status'],row['night_status'],row['day_night_change'],row['optimization_class'],result['label'])
    w.close();(out/'analysis_grid.prj').write_text(CRS.from_user_input(projected).to_wkt(),encoding='utf-8');(out/'analysis_grid.cpg').write_text('UTF-8',encoding='ascii')
    if result['k'] is not None:
        writecsv(out/'optimization_join.csv',[{key:r[key] for key in ['grid_id','pop_0_14','baseline_covered','optimized_covered','gained_coverage','optimization_class','k','threshold_m','data_label']} for r in rows])
        ft=Transformer.from_crs(result['config']['facilities']['crs'],4326,always_xy=True) if result['selected_ids'] else None
        writejson(out/'selected_facilities_4326.geojson',{'type':'FeatureCollection','data_label':result['label'],'features':[{'type':'Feature','geometry':mapping(transform(ft.transform,result['facility_geometries'][fid])),'properties':{'facility_id':fid,'k':result['k'],'data_label':result['label']}} for fid in result['selected_ids']]})
    stats={'dataset_version':result['version'],'data_label':result['label'],'output_kind':result['mode'],'grid_count':len(rows),'coverage':result['coverage_summary'],'optimization':result['optimization_summary'],'selected_facility_ids':result['selected_ids'],'threshold_m':result['threshold'],'k':result['k'],'transitions':dict(Counter(r['day_night_change'] for r in rows)),'optimization_status':'received' if result['k'] is not None else 'pending_input','validation_passed':True,'validation_scope':'ID, context, populations, status consistency and exported result reconciliation; upstream model/OD acceptance is not performed.'}
    writejson(out/'analysis_summary.json',stats)
    if result['metadata'].get('scenario_scope'):
        writejson(out/'scenario_method.json',result['metadata'])
    inputs={**result['paths'],'config':Path(config_path).resolve()}
    writejson(out/'input_provenance.json',[{'role':role,'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for role,p in inputs.items()])
    export_regions(result,gap_analysis,out)
    stats['night_gap_regions']=gap_analysis['summary']
    writejson(out/'analysis_summary.json',stats)
    if make_maps:render_maps(result,out)
    return stats

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--config',type=Path,required=True);parser.add_argument('--out',type=Path,required=True);parser.add_argument('--no-maps',action='store_true');args=parser.parse_args()
    try:print(json.dumps(run(args.config,args.out,not args.no_maps),ensure_ascii=False,indent=2))
    except (InputError,OSError,KeyError,TypeError,ValueError) as exc:print(f'输入/输出检查未通过：{exc}',file=sys.stderr);sys.exit(2)
