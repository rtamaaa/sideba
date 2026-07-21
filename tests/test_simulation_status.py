import unittest

from src.engine.predictor import classify_manual_status


class SimulationStatusTests(unittest.TestCase):
    def test_manual_simulation_status_matches_preset_thresholds(self):
        self.assertEqual(classify_manual_status({"tma_jas": 2.5, "tma_cik": 5.3}), "SIAGA")
        self.assertEqual(classify_manual_status({"tma_jas": 4.5, "tma_cik": 6.4}), "WASPADA")
        self.assertEqual(classify_manual_status({"tma_jas": 6.5, "tma_cik": 7.2}), "AWAS")


if __name__ == "__main__":
    unittest.main()
