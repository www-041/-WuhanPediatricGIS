import unittest
from shapely.geometry import box, Polygon
from pyproj import CRS
from gap_regions import analyze


def fixture(items, adjacency='rook'):
    rows = [{'grid_id': gid, 'pop_0_14': pop, 'night_status': status,
             'day_night_change': 'night_lost' if status == 'uncovered' else 'unknown' if status == 'unknown' else 'both_covered'}
            for gid, _, pop, status in items]
    return {'config': {'gap_regions': {'adjacency': adjacency}}, 'crs': CRS.from_epsg(3857),
            'mode': 'synthetic', 'label': 'SYNTHETIC_TEST_ONLY', 'version': 'test-v1', 'threshold': 3000,
            'rows': rows, 'geometries': {gid: g for gid, g, _, _ in items}}


class GapRegionsTests(unittest.TestCase):
    def test_shared_edge_groups_population_without_double_count(self):
        r = analyze(fixture([('A', box(0, 0, 1000, 1000), 10.5, 'uncovered'),
                             ('B', box(1000, 0, 2000, 1000), 20.25, 'uncovered')]))
        self.assertEqual(len(r['regions']), 1)
        self.assertEqual(r['regions'][0]['uncovered_population'], 30.75)
        self.assertEqual(r['regions'][0]['area_km2'], 2)

    def test_corner_contact_depends_on_explicit_method(self):
        items = [('A', box(0, 0, 1, 1), 10, 'uncovered'), ('B', box(1, 1, 2, 2), 20, 'uncovered')]
        self.assertEqual(len(analyze(fixture(items))['regions']), 2)
        self.assertEqual(len(analyze(fixture(items, 'queen'))['regions']), 1)

    def test_unknown_breaks_a_group_and_stays_out_of_gap_total(self):
        r = analyze(fixture([('A', box(0, 0, 1, 1), 10, 'uncovered'),
                             ('B', box(1, 0, 2, 1), 100, 'unknown'), ('C', box(2, 0, 3, 1), 20, 'uncovered')]))
        self.assertEqual(r['summary']['region_count'], 2)
        self.assertEqual(r['summary']['uncovered_population'], 30)
        self.assertEqual(r['summary']['unknown_population'], 100)
        self.assertNotIn('B', r['membership'])

    def test_rank_and_id_are_stable_when_input_reordered(self):
        items = [('A', box(0, 0, 1, 1), 10, 'uncovered'), ('B', box(3, 0, 4, 1), 20, 'uncovered')]
        a, b = analyze(fixture(items)), analyze(fixture(items[::-1]))
        self.assertEqual(a['regions'], b['regions'])
        self.assertEqual(a['regions'][0]['region_id'], 'NG002')

    def test_overlap_is_rejected_even_for_covered_grid(self):
        with self.assertRaisesRegex(ValueError, '重叠'):
            analyze(fixture([('A', box(0, 0, 2, 2), 10, 'uncovered'), ('B', box(1, 1, 3, 3), 20, 'covered')]))

    def test_hole_is_preserved_and_not_counted_as_area(self):
        p = Polygon([(0, 0), (3, 0), (3, 3), (0, 3)], [[(1, 1), (1, 2), (2, 2), (2, 1)]])
        r = analyze(fixture([('A', p, 10, 'uncovered')]))
        self.assertEqual(r['regions'][0]['area_km2'], 8e-6)

    def test_zero_gap_is_valid_empty_result(self):
        r = analyze(fixture([('A', box(0, 0, 1, 1), 10, 'covered')]))
        self.assertEqual(r['regions'], [])

    def test_zero_population_gap_has_no_percentage(self):
        r = analyze(fixture([('A', box(0, 0, 1, 1), 0, 'uncovered')]))
        self.assertIsNone(r['regions'][0]['share_of_gap_pct'])

    def test_small_geometric_gap_is_not_silently_snapped(self):
        r = analyze(fixture([('A', box(0, 0, 1, 1), 1, 'uncovered'), ('B', box(1.001, 0, 2, 1), 2, 'uncovered')]))
        self.assertEqual(len(r['regions']), 2)


if __name__ == '__main__':
    unittest.main()
