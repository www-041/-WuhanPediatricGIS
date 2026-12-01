import unittest
from shapely.geometry import LineString
from network_preview import SourceRoadGraph
from build_real_scenarios import scenario_facilities


class NetworkScenarioTests(unittest.TestCase):
    def test_direction_and_partial_edge_costs(self):
        graph = SourceRoadGraph([LineString([(0, 0), (100, 0)]), LineString([(100, 0), (200, 0)])], [(100, -1), (100, 100)])
        graph.attach({'a': (25, 10), 'b': (175, 5), 'c': (75, 0)})
        self.assertEqual(graph.distances('a')['b'], 150)
        self.assertEqual(graph.distances('a')['c'], 50)
        self.assertIsNone(graph.distances('b')['a'])
        self.assertEqual(graph.attachments['a']['gap_m'], 10)
        self.assertEqual(graph.attachments['a']['source_y'], 10)

    def test_crossing_interiors_are_not_assumed_connected(self):
        graph = SourceRoadGraph([LineString([(0, 0), (100, 0)]), LineString([(50, -50), (50, 50)])], [(100, 100)] * 2)
        graph.attach({'a': (10, 0), 'b': (50, 40)})
        self.assertIsNone(graph.distances('a')['b'])

    def test_colocated_projection_is_zero_and_endpoint_connection_works(self):
        graph = SourceRoadGraph([LineString([(0, 0), (100, 0)]), LineString([(100, 0), (100, 100)])], [(100, 100)] * 2)
        graph.attach({'a': (20, 1), 'same': (20, -1), 'end': (100, 100)})
        self.assertEqual(graph.distances('a')['same'], 0)
        self.assertEqual(graph.distances('a')['end'], 180)

    def test_unknown_opening_is_excluded_without_mutating_source(self):
        rows = [{'facility_id': 'A', 'name': 'A', 'out14': '1', 'out21': ''},
                {'facility_id': 'B', 'name': 'B', 'out14': '1', 'out21': '0'}]
        included, excluded = scenario_facilities(rows)
        self.assertEqual([r['facility_id'] for r in included], ['B'])
        self.assertEqual(included[0]['eligible_extension'], '1')
        self.assertEqual(excluded[0]['out21'], '')
        self.assertNotIn('eligible_extension', rows[1])

    def test_invalid_negative_weights_are_rejected(self):
        with self.assertRaises(ValueError):
            SourceRoadGraph([LineString([(0, 0), (100, 0)])], [(100, -2)])


if __name__ == '__main__':
    unittest.main()
