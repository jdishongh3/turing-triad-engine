import tempfile
import unittest
from pathlib import Path
from turing_triad.engine import export_visualizer_html, run_self_test


class TestTuringTriadEngine(unittest.TestCase):
    def test_all_three_regimes(self) -> None:
        res = run_self_test()
        self.assertTrue(res["cone_snail_chain_verified"])
        self.assertTrue(res["cone_snail_quench_triggered"])
        self.assertEqual(res["jaguar_enclave_mode"], "ADULT_JAGUAR_ROSETTE")
        self.assertLess(res["pufferfish_load_spread_after_healing"], 1.0)

    def test_html_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "triad.html"
            export_visualizer_html(p)
            self.assertTrue(p.exists())
            self.assertIn("<canvas", p.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
