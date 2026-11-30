"""Behavior checks: refuse misleading joins and retain genuine unknown states."""
import copy,json,tempfile,unittest
from pathlib import Path
from analysis_pipeline import validate,run,InputError

PACKAGE=Path(__file__).resolve().parents[1]
class PipelineChecks(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.config=json.loads((PACKAGE/'demo_config.json').read_text(encoding='utf-8'))
        self.data=json.loads((PACKAGE/'demo_input/comparison.json').read_text(encoding='utf-8'))
        self.grid=json.loads((PACKAGE/'demo_input/abstract_grids.geojson').read_text(encoding='utf-8'))
        self.fac=json.loads((PACKAGE/'demo_input/abstract_facilities.geojson').read_text(encoding='utf-8'))
        self.meta=json.loads((PACKAGE/'demo_input/metadata.json').read_text(encoding='utf-8'))
        self.config['comparison']='comparison.json';self.config['metadata']='metadata.json';self.config['grid']['file']='grids.geojson';self.config['facilities']['file']='facilities.geojson'
    def tearDown(self):self.tmp.cleanup()
    def save(self):
        for name,obj in [('comparison.json',self.data),('metadata.json',self.meta),('grids.geojson',self.grid),('facilities.geojson',self.fac),('config.json',self.config)]:
            (self.root/name).write_text(json.dumps(obj,ensure_ascii=False),encoding='utf-8')
        return self.root/'config.json'
    def scenario(self,analysis='coverage',time='21:00',k=None):
        return next(s for s in self.data['scenarios'] if s['analysis']==analysis and s['time']==time and s['threshold_m']==3000 and (analysis!='optimization' or s['k']==k))
    def rejected(self):
        with self.assertRaises(InputError):run(self.save(),self.root/'result',False)
        self.assertFalse((self.root/'result').exists(),'Validation failure must not produce result maps or layers')
    def test_reordered_features_join_by_id(self):
        self.grid['features'].reverse();result=validate(self.save());rows={r['grid_id']:r for r in result['rows']}
        self.assertEqual(rows['G001']['pop_0_14'],100)
        self.assertEqual(rows['G003']['optimization_class'],'gained')
        self.assertEqual(sum(r['confirmed_night_gap_population'] for r in rows.values()),120)
    def test_both_threshold_exports_work(self):
        for threshold in [3000,5000]:
            self.config['threshold_m']=threshold;result=validate(self.save());self.assertEqual(len(result['rows']),5)
    def test_missing_grid_rejected(self):self.grid['features'].pop();self.rejected()
    def test_duplicate_grid_rejected(self):self.grid['features'].append(copy.deepcopy(self.grid['features'][0]));self.rejected()
    def test_extra_result_id_rejected(self):self.scenario()['by_grid'][-1]['grid_id']='G999';self.rejected()
    def test_duplicate_scenario_rejected(self):self.data['scenarios'].append(copy.deepcopy(self.scenario()));self.rejected()
    def test_population_drift_rejected(self):self.grid['features'][0]['properties']['pop_0_14']+=1;self.rejected()
    def test_wrong_population_summary_rejected(self):self.scenario()['summary']['uncovered_population']+=1;self.rejected()
    def test_result_version_mismatch_rejected(self):self.meta['source_version']='another-version';self.rejected()
    def test_grid_version_mismatch_rejected(self):self.config['grid']['dataset_version']='another-version';self.rejected()
    def test_mixed_threshold_rejected(self):self.scenario()['by_grid'][0]['threshold_m']=5000;self.rejected()
    def test_wrong_time_rejected(self):self.scenario()['by_grid'][0]['scenario_time']='14:00';self.rejected()
    def test_blank_coverage_status_rejected(self):self.scenario()['by_grid'][0]['coverage_status']='';self.rejected()
    def test_inconsistent_boolean_rejected(self):self.scenario()['by_grid'][0]['covered']=False;self.rejected()
    def test_unknown_is_retained_and_not_gap(self):
        self.config['k']=None;s=self.scenario();r=s['by_grid'][-1];r['coverage_status']='unknown';r['covered']=None
        s['status']='incomplete';s['summary']['is_complete']=False;s['summary']['unknown_population']=20;s['summary']['uncovered_population']=100
        result=validate(self.save());last=next(row for row in result['rows'] if row['grid_id']=='G005')
        self.assertEqual(last['unknown_night_population'],20);self.assertEqual(last['confirmed_night_gap_population'],0);self.assertEqual(last['day_night_change'],'unknown');self.assertEqual(last['optimization_class'],'pending_input')
        output=run(self.save(),self.root/'unknown',False);self.assertEqual(output['coverage']['21:00']['unknown_population'],20)
    def test_unknown_cannot_be_complete(self):
        self.config['k']=None;s=self.scenario();s['by_grid'][-1]['coverage_status']='unknown';s['by_grid'][-1]['covered']=None;s['summary']['unknown_population']=20;s['summary']['uncovered_population']=100;self.rejected()
    def test_unknown_optimization_not_coerced_to_false(self):self.scenario('optimization',k=1)['by_grid'][0]['optimized_covered']=None;self.rejected()
    def test_gain_double_count_rejected(self):self.scenario('optimization',k=1)['by_grid'][0]['gained_coverage']=True;self.rejected()
    def test_k_zero_baseline_inconsistent_rejected(self):self.scenario('optimization',k=0)['by_grid'][-1]['optimized_covered']=True;self.scenario('optimization',k=0)['by_grid'][-1]['gained_coverage']=True;self.rejected()
    def test_selected_facility_must_have_geometry(self):self.fac['features']=[f for f in self.fac['features'] if f['properties']['facility_id']!='H002'];self.rejected()
    def test_synthetic_cannot_be_formal(self):self.config['output_kind']='formal';self.rejected()
    def test_infeasible_k_is_not_empty_success(self):self.config['k']=3;self.rejected()
    def test_export_preserves_polygon_hole(self):
        from shapely.geometry import shape
        import shapefile
        self.grid['features'][0]['geometry']['coordinates'].append([[200,1600],[200,1800],[400,1800],[400,1600],[200,1600]])
        run(self.save(),self.root/'holes',False)
        with shapefile.Reader(str(self.root/'holes/analysis_grid.shp'),encoding='utf-8') as exported:
            features={sr.record['GRID_ID']:shape(sr.shape.__geo_interface__) for sr in exported.iterShapeRecords()}
        self.assertAlmostEqual(features['G001'].area,960000)
        self.assertEqual(len(features['G001'].interiors),1)
if __name__=='__main__':unittest.main(verbosity=2)
