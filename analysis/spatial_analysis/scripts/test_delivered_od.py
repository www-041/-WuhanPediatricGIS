import tempfile
import unittest
from pathlib import Path

from build_real_scenarios import delivered_inputs


class DeliveredODTests(unittest.TestCase):
    def test_review_retains_supplied_candidate_and_distances(self):
        hospitals = [{"facility_id": "H1", "out14": "0", "out21": "0", "eligible_extension": "1"}]
        population = [{"grid_id": "G1"}]
        metadata = {
            "distance_unit": "m", "analysis_crs": "EPSG:4547", "network_method": "test",
            "network_source": "test", "network_version": "test", "sample_routes_reference": "test",
            "max_supported_distance_m": 5000,
        }
        with tempfile.TemporaryDirectory() as tmp:
            matrix = Path(tmp) / "distance_matrix.csv"
            matrix.write_text("grid_id,facility_id,distance_m,route_status\nG1,H1,123.40,reachable\n", encoding="utf-8")
            rows = delivered_inputs(hospitals, population, matrix, metadata)
            self.assertEqual(rows[0]["distance_m"], "123.40")
            self.assertEqual(hospitals[0]["eligible_extension"], "1")
            with self.assertRaisesRegex(ValueError, "review input"):
                delivered_inputs(hospitals, [{"grid_id": "G2"}], matrix, metadata)
            hospitals[0]["out21"] = "1"
            with self.assertRaisesRegex(ValueError, "cannot be an extension candidate"):
                delivered_inputs(hospitals, population, matrix, metadata)
