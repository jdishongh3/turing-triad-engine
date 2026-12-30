import base64
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import turing_triad
from turing_triad.engine import (
    GENESIS_HASH,
    ConeSnailFrontierLedger,
    FrontierRecord,
    JaguarRosetteEnclave,
    PufferfishGraphMesh,
    export_visualizer_html,
    main,
    run_self_test,
)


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

    def test_public_package_exports(self) -> None:
        for name in (
            "PufferfishGraphMesh",
            "FrontierRecord",
            "ConeSnailFrontierLedger",
            "JaguarRosetteEnclave",
            "export_visualizer_html",
            "run_self_test",
            "main",
        ):
            self.assertTrue(hasattr(turing_triad, name), f"Missing top-level export: {name}")

    def test_pufferfish_rejects_dangling_edges_and_nonfinite_loads(self) -> None:
        with self.assertRaises(ValueError):
            PufferfishGraphMesh({"n0": 10.0, "n1": 5.0}, [("n0", "n_missing")])
        with self.assertRaises(ValueError):
            PufferfishGraphMesh({"n0": 10.0}, [("ghost", "ghost")])
        for bad_load in (float("nan"), float("inf"), float("-inf"), True):
            with self.assertRaises(ValueError):
                PufferfishGraphMesh({"n0": bad_load}, [])

    def test_pufferfish_rejects_post_init_nan_masking(self) -> None:
        mesh = PufferfishGraphMesh({"n0": 10.0, "n1": 10.0}, [("n0", "n1")])
        mesh.loads["n1"] = float("nan")
        with self.assertRaises(ValueError):
            mesh.diffuse_step()

    def test_pufferfish_cfl_stability_high_degree_hub(self) -> None:
        loads = {"hub": 100.0, **{f"leaf{i}": 0.0 for i in range(12)}}
        edges = [("hub", f"leaf{i}") for i in range(12)]
        mesh = PufferfishGraphMesh(loads, edges)
        initial_total = sum(mesh.loads.values())
        prev_spread = max(mesh.loads.values()) - min(mesh.loads.values())
        for _ in range(25):
            spread = mesh.diffuse_step(kappa=0.18)
            self.assertLessEqual(spread, prev_spread + 1e-6)
            self.assertGreaterEqual(min(mesh.loads.values()), -1e-12)
            self.assertLessEqual(max(mesh.loads.values()), 100.0 + 1e-12)
            self.assertAlmostEqual(sum(mesh.loads.values()), initial_total, places=9)
            prev_spread = spread
        self.assertLess(prev_spread, 0.5)

    def test_pufferfish_rejects_invalid_kappa_and_excessive_substeps(self) -> None:
        mesh = PufferfishGraphMesh({"n0": 10.0, "n1": 0.0}, [("n0", "n1")])
        self.assertEqual(mesh.diffuse_step(kappa=0.0), 10.0)
        for bad_kappa in (-0.1, float("nan"), float("inf"), True, 1e6):
            with self.assertRaises(ValueError):
                mesh.diffuse_step(kappa=bad_kappa)  # type: ignore[arg-type]

    def test_pufferfish_deterministic_ring_healing_across_hash_seeds(self) -> None:
        repo_root = str(Path(__file__).resolve().parents[1])
        snippet = (
            "import json\n"
            "from turing_triad.engine import PufferfishGraphMesh\n"
            "m = PufferfishGraphMesh(\n"
            "    {'hub': 10.0, 'a': 1.0, 'b': 1.0, 'c': 1.0, 'd': 1.0, 'e': 1.0},\n"
            "    [('hub','a'),('hub','b'),('hub','c'),('hub','d'),('hub','e'),('a','b')],\n"
            ")\n"
            "healed = m.sever_node_and_heal('hub')\n"
            "print(json.dumps({'healed': healed, 'edges': sorted(m.edges)}))\n"
        )
        outputs = []
        for seed in ("1", "2", "3", "4", "5"):
            env = dict(os.environ)
            env["PYTHONHASHSEED"] = seed
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            env["PYTHONPATH"] = repo_root
            proc = subprocess.run(
                [sys.executable, "-c", snippet],
                capture_output=True,
                text=True,
                check=True,
                env=env,
            )
            outputs.append(json.loads(proc.stdout))
        for out in outputs[1:]:
            self.assertEqual(out, outputs[0])

    def test_pufferfish_isolated_and_unknown_node_sever(self) -> None:
        mesh = PufferfishGraphMesh({"n0": 50.0, "n1": 10.0, "n2": 20.0}, [("n1", "n2")])
        initial_total = sum(mesh.loads.values())
        self.assertEqual(mesh.sever_node_and_heal("nonexistent"), 0)
        self.assertEqual(mesh.sever_node_and_heal("n0"), 0)
        self.assertAlmostEqual(sum(mesh.loads.values()), initial_total, places=9)
        self.assertEqual(mesh.sever_node_and_heal("n1"), 0)
        self.assertAlmostEqual(sum(mesh.loads.values()), initial_total, places=9)
        self.assertEqual(mesh.sever_node_and_heal("n2"), 0)
        self.assertEqual(mesh.loads, {})
        self.assertEqual(mesh.diffuse_step(), 0.0)

    def test_conesnail_rejects_invalid_init_params(self) -> None:
        for bad_width in (0, -4, True, 3.5):
            with self.assertRaises(ValueError):
                ConeSnailFrontierLedger(width=bad_width)  # type: ignore[arg-type]
        for bad_ceiling in (0.0, -0.5, 1.01, float("nan"), float("inf"), True):
            with self.assertRaises(ValueError):
                ConeSnailFrontierLedger(width=4, hormone_quench_ceiling=bad_ceiling)  # type: ignore[arg-type]

    def test_conesnail_rejects_negative_nonbinary_and_nan_spikes(self) -> None:
        ledger = ConeSnailFrontierLedger(width=4, hormone_quench_ceiling=0.5)
        for bad_spikes in (
            [1, 1, 1, -10],
            [2, 0, 0, 0],
            [True, 0, 0, 0],
            [float("nan"), 0, 0, 0],
            [1, 0],
            "1010",
        ):
            with self.assertRaises(ValueError):
                ledger.append_wave_step(bad_spikes)  # type: ignore[arg-type]

    def test_conesnail_verify_chain_catches_forged_records(self) -> None:
        # 1. Forged sequence gap (seq=999) with matching hash
        ledger = ConeSnailFrontierLedger(width=4, hormone_quench_ceiling=0.5)
        h_seq = ConeSnailFrontierLedger._compute_entry_hash(999, [0, 0, 0, 0], 0.0, GENESIS_HASH)
        ledger.records.append(FrontierRecord(999, [0, 0, 0, 0], 0.0, GENESIS_HASH, h_seq))
        self.assertFalse(ledger.verify_chain())

        # 2. Forged frontier width / non-binary state with matching hash
        ledger = ConeSnailFrontierLedger(width=4, hormone_quench_ceiling=0.5)
        h_w = ConeSnailFrontierLedger._compute_entry_hash(1, [9, -5], 0.0, GENESIS_HASH)
        ledger.records.append(FrontierRecord(1, [9, -5], 0.0, GENESIS_HASH, h_w))
        self.assertFalse(ledger.verify_chain())

        # 3. Forged NaN hormone level (serialized via allow_nan=True)
        ledger = ConeSnailFrontierLedger(width=4, hormone_quench_ceiling=0.5)
        raw_nan = json.dumps({"seq": 1, "frontier": [0, 0, 0, 0], "hormone": float("nan"), "prev": GENESIS_HASH}, sort_keys=True)
        h_nan = hashlib.sha256(raw_nan.encode("utf-8")).hexdigest()
        ledger.records.append(FrontierRecord(1, [0, 0, 0, 0], float("nan"), GENESIS_HASH, h_nan))
        self.assertFalse(ledger.verify_chain())

        # 4. Non-string hash tampering must return False cleanly (no TypeError)
        ledger = ConeSnailFrontierLedger(width=4, hormone_quench_ceiling=0.5)
        ledger.append_wave_step([1, 0, 0, 0])
        ledger.records[0].entry_hash = None  # type: ignore[assignment]
        self.assertFalse(ledger.verify_chain())

        # 5. Historical payload mutation is caught
        ledger = ConeSnailFrontierLedger(width=4, hormone_quench_ceiling=0.5)
        ledger.append_wave_step([1, 0, 0, 0])
        ledger.append_wave_step([0, 1, 0, 0])
        self.assertTrue(ledger.verify_chain())
        ledger.records[0].frontier_state[0] ^= 1
        self.assertFalse(ledger.verify_chain())

    def test_conesnail_returned_record_is_defensive_copy(self) -> None:
        ledger = ConeSnailFrontierLedger(width=4, hormone_quench_ceiling=0.72)
        _, rec = ledger.append_wave_step([1, 0, 0, 0])
        rec.frontier_state[0] = 99
        rec.hormone_level = -1.0
        self.assertTrue(ledger.verify_chain())
        self.assertEqual(ledger.records[0].frontier_state[0], 1)

    def test_conesnail_small_widths_1_and_2(self) -> None:
        for width in (1, 2):
            ledger = ConeSnailFrontierLedger(width=width, hormone_quench_ceiling=0.9)
            ledger.append_wave_step([1] + [0] * (width - 1))
            ledger.append_wave_step([0] * width)
            self.assertTrue(ledger.verify_chain())

    def test_jaguar_rejects_invalid_inputs_and_duplicate_workers(self) -> None:
        with self.assertRaises(ValueError):
            JaguarRosetteEnclave("", load=10.0)
        with self.assertRaises(ValueError):
            JaguarRosetteEnclave("enc", load=float("nan"))
        with self.assertRaises(ValueError):
            JaguarRosetteEnclave("enc", load=-1.0)
        with self.assertRaises(ValueError):
            JaguarRosetteEnclave("enc", load=10.0, split_threshold=0.0)

        enclave = JaguarRosetteEnclave("enc-1", load=20.0, split_threshold=10.0)
        with self.assertRaises(ValueError):
            enclave.evaluate_bifurcation(["w0", "w0", "w0"])
        with self.assertRaises(ValueError):
            enclave.evaluate_bifurcation(["w0", "w1", ""])
        with self.assertRaises(ValueError):
            enclave.evaluate_bifurcation("worker")  # type: ignore[arg-type]

        enclave.load = float("nan")
        with self.assertRaises(ValueError):
            enclave.evaluate_bifurcation(["w0", "w1", "w2"])

    def test_jaguar_monolith_rosette_isolation_and_defensive_copy(self) -> None:
        monolith = JaguarRosetteEnclave("enc-low", load=5.0, split_threshold=10.0)
        res_m = monolith.evaluate_bifurcation(["w0", "w1", "w2"])
        self.assertEqual(res_m["mode"], "JUVENILE_SPOT_MONOLITH")
        self.assertTrue(monolith.verify_isolation())

        rosette_enc = JaguarRosetteEnclave("enc-high", load=25.0, split_threshold=10.0)
        res_r = rosette_enc.evaluate_bifurcation(["w_vault", "w_moat", "w_edge1", "w_edge2"])
        self.assertEqual(res_r["mode"], "ADULT_JAGUAR_ROSETTE")
        self.assertTrue(rosette_enc.verify_isolation())

        # External mutation of returned dict must not corrupt internal enclave zones
        res_r["zones"]["CENTRAL_SENTINEL_FLECK"].append("rogue")
        self.assertEqual(rosette_enc.zones["CENTRAL_SENTINEL_FLECK"], ["w_vault"])
        self.assertTrue(rosette_enc.verify_isolation())

        # Direct overlap tampering is caught by verify_isolation()
        rosette_enc.zones["PERIMETER_GATE_RING"].append("w_vault")
        self.assertFalse(rosette_enc.verify_isolation())

    def test_html_export_csp_hashes_and_symlink_protection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            nested = Path(tmp) / "sub" / "triad.html"
            export_visualizer_html(str(nested))
            content = nested.read_text(encoding="utf-8")

            style_match = re.search(r"<style>(.*?)</style>", content, re.DOTALL)
            script_match = re.search(r"<script>(.*?)</script>", content, re.DOTALL)
            self.assertIsNotNone(style_match)
            self.assertIsNotNone(script_match)
            assert style_match is not None and script_match is not None

            expected_style_hash = base64.b64encode(
                hashlib.sha256(style_match.group(1).encode("utf-8")).digest()
            ).decode("ascii")
            expected_script_hash = base64.b64encode(
                hashlib.sha256(script_match.group(1).encode("utf-8")).digest()
            ).decode("ascii")

            self.assertIn("http-equiv=\"Content-Security-Policy\"", content)
            self.assertIn("default-src 'none'", content)
            self.assertIn("base-uri 'none'", content)
            self.assertIn("form-action 'none'", content)
            self.assertIn("object-src 'none'", content)
            self.assertNotIn("unsafe-inline", content)
            self.assertIn(f"style-src 'sha256-{expected_style_hash}'", content)
            self.assertIn(f"script-src 'sha256-{expected_script_hash}'", content)

            # Symlink target must be rejected without clobbering target file
            victim = Path(tmp) / "victim.txt"
            victim.write_text("DO_NOT_OVERWRITE", encoding="utf-8")
            link = Path(tmp) / "evil.html"
            link.symlink_to(victim)
            with self.assertRaises(ValueError):
                export_visualizer_html(link)
            self.assertEqual(victim.read_text(encoding="utf-8"), "DO_NOT_OVERWRITE")

            # CLI returns non-zero exit code on symlink target
            err_buf = io.StringIO()
            with redirect_stderr(err_buf):
                rc = main(["--export-html", str(link)])
            self.assertEqual(rc, 1)
            self.assertIn("symlink", err_buf.getvalue().lower())

    def test_cli_self_test_works_under_python_optimized_mode(self) -> None:
        repo_root = str(Path(__file__).resolve().parents[1])
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONPATH"] = repo_root
        proc = subprocess.run(
            [sys.executable, "-O", "-m", "turing_triad.engine", "--self-test"],
            capture_output=True,
            text=True,
            check=True,
            env=env,
        )
        data = json.loads(proc.stdout)
        self.assertTrue(data["cone_snail_chain_verified"])
        self.assertTrue(data["cone_snail_quench_triggered"])
        self.assertEqual(data["jaguar_enclave_mode"], "ADULT_JAGUAR_ROSETTE")

        out_buf = io.StringIO()
        with redirect_stdout(out_buf):
            rc = main(["--self-test"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out_buf.getvalue()), data)

    def test_huge_int_overflow_raises_value_error(self) -> None:
        huge = 10**400
        with self.assertRaises(ValueError):
            PufferfishGraphMesh({"n0": huge}, [])  # type: ignore[dict-item]
        mesh = PufferfishGraphMesh({"n0": 1.0, "n1": 2.0}, [("n0", "n1")])
        with self.assertRaises(ValueError):
            mesh.diffuse_step(kappa=huge)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            JaguarRosetteEnclave("enc", load=huge)  # type: ignore[arg-type]

    def test_pufferfish_second_order_invariants_and_batch_diffuse_parity(self) -> None:
        # Reject whitespace/control-char node IDs
        for bad_id in ("", " n0", "n0 ", "n0\n", "n0\x00"):
            with self.assertRaises(ValueError):
                PufferfishGraphMesh({bad_id: 1.0}, [])

        # Batch diffuse(steps=N) must be bit-identical to N calls to diffuse_step()
        loads = {"n0": 45.0, "n1": 15.0, "n2": 10.0, "n3": 30.0}
        edges = [("n0", "n1"), ("n0", "n2"), ("n1", "n3"), ("n2", "n3")]
        m_step = PufferfishGraphMesh(loads, edges)
        m_batch = PufferfishGraphMesh(loads, edges)
        sp_step = 0.0
        for _ in range(30):
            sp_step = m_step.diffuse_step(kappa=0.22)
        sp_batch = m_batch.diffuse(steps=30, kappa=0.22)
        self.assertEqual(sp_step, sp_batch)
        self.assertEqual(m_step.loads, m_batch.loads)

        # Duplicate reversed edge manually added to mesh.edges must not double-count
        m_clean = PufferfishGraphMesh({"a": 10.0, "b": 0.0}, [("a", "b")])
        m_dup = PufferfishGraphMesh({"a": 10.0, "b": 0.0}, [("a", "b")])
        m_dup.edges.add(("b", "a"))
        self.assertEqual(m_clean.diffuse_step(0.2), m_dup.diffuse_step(0.2))
        self.assertEqual(m_clean.loads, m_dup.loads)

        # Transactional rollback on sever_node_and_heal float overflow
        m_ovf = PufferfishGraphMesh({"a": 1e308, "b": 1e308}, [("a", "b")])
        with self.assertRaises(ValueError):
            m_ovf.sever_node_and_heal("a")
        self.assertEqual(set(m_ovf.loads.keys()), {"a", "b"})
        self.assertEqual(m_ovf.loads["b"], 1e308)

        # Extreme opposite-sign diffusion avoids premature (u - v) overflow
        m_ext_ok = PufferfishGraphMesh({"a": 1e308, "b": -1e308}, [("a", "b")])
        sp_ext = m_ext_ok.diffuse_step(kappa=0.1)
        self.assertAlmostEqual(m_ext_ok.loads["a"], 8e307, delta=1e295)
        self.assertAlmostEqual(m_ext_ok.loads["b"], -8e307, delta=1e295)
        self.assertAlmostEqual(sp_ext, 1.6e308, delta=1e295)

        # When post-step spread itself exceeds float range, fail closed atomically without mutating loads
        m_ext_fail = PufferfishGraphMesh({"a": 1e308, "b": -1e308}, [("a", "b")])
        with self.assertRaises(ValueError):
            m_ext_fail.diffuse_step(kappa=0.01)
        self.assertEqual(m_ext_fail.loads["a"], 1e308)
        self.assertEqual(m_ext_fail.loads["b"], -1e308)

        # Invalid steps & total substep cap
        with self.assertRaises(ValueError):
            m_clean.diffuse(steps=-1)
        with self.assertRaises(ValueError):
            m_clean.diffuse(steps=True)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            m_clean.diffuse(steps=2_000_000, kappa=0.1)

    def test_conesnail_second_order_tampering_and_checkpoint_digest(self) -> None:
        ledger = ConeSnailFrontierLedger(width=4, hormone_quench_ceiling=0.72)
        self.assertEqual(ledger.checkpoint_digest(), GENESIS_HASH)
        _, rec1 = ledger.append_wave_step([1, 0, 0, 0])
        self.assertEqual(ledger.checkpoint_digest(), rec1.entry_hash)

        # Post-init NaN inhibitor corruption must raise ValueError (not fail-open)
        ledger.inhibitor[0] = float("nan")
        with self.assertRaises(ValueError):
            ledger.append_wave_step([1, 0, 0, 0])
        ledger.inhibitor[0] = 0.0

        # Post-init corrupted frontier cell must raise ValueError
        ledger.frontier[0] = 7
        with self.assertRaises(ValueError):
            ledger.append_wave_step([0, 0, 0, 0])
        ledger.frontier[0] = 1

        # Corrupted ledger tip must block append_wave_step and checkpoint_digest
        orig_hash = ledger.records[-1].entry_hash
        ledger.records[-1].entry_hash = "NOT_A_VALID_SHA256"
        with self.assertRaises(ValueError):
            ledger.append_wave_step([0, 1, 0, 0])
        with self.assertRaises(ValueError):
            ledger.checkpoint_digest()
        ledger.records[-1].entry_hash = orig_hash
        self.assertEqual(ledger.checkpoint_digest(), orig_hash)

        # Canonical int-vs-float and -0.0 hormone tampering rejected by verify_chain
        l_int = ConeSnailFrontierLedger(width=4, hormone_quench_ceiling=0.72)
        h_int = ConeSnailFrontierLedger._compute_entry_hash(1, [0, 0, 0, 0], 0, GENESIS_HASH)  # type: ignore[arg-type]
        l_int.records.append(FrontierRecord(1, [0, 0, 0, 0], 0, GENESIS_HASH, h_int))  # type: ignore[arg-type]
        self.assertFalse(l_int.verify_chain())

        l_neg0 = ConeSnailFrontierLedger(width=4, hormone_quench_ceiling=0.72)
        h_neg0 = ConeSnailFrontierLedger._compute_entry_hash(1, [0, 0, 0, 0], -0.0, GENESIS_HASH)
        l_neg0.records.append(FrontierRecord(1, [0, 0, 0, 0], -0.0, GENESIS_HASH, h_neg0))
        self.assertFalse(l_neg0.verify_chain())

        # Corrupted width causes verify_chain to fail closed
        ledger.width = -1
        self.assertFalse(ledger.verify_chain())

    def test_jaguar_whitespace_differential_and_init_zones_aliasing(self) -> None:
        # Whitespace/control-char normalization differential must be rejected
        enclave = JaguarRosetteEnclave("enc-norm", load=20.0, split_threshold=10.0)
        for bad_workers in (
            ["w0", " w0 ", "w1"],
            ["w0", "w0\t", "w1"],
            ["w0", "w1\n", "w2"],
            ["w0", "w1\x00", "w2"],
        ):
            with self.assertRaises(ValueError):
                enclave.evaluate_bifurcation(bad_workers)

        with self.assertRaises(ValueError):
            JaguarRosetteEnclave(" enc-space ", load=10.0)

        # Init zones dict must be defensively copied (no external aliasing)
        shared_zones = {"MONOLITH": ["w0", "w1"]}
        enc_init = JaguarRosetteEnclave("enc-copy", load=5.0, zones=shared_zones)
        shared_zones["MONOLITH"].append("rogue")
        self.assertEqual(enc_init.zones["MONOLITH"], ["w0", "w1"])
        self.assertTrue(enc_init.verify_isolation())

    def test_export_html_rejects_empty_cli_arg_and_non_regular_files(self) -> None:
        err_buf = io.StringIO()
        with redirect_stderr(err_buf):
            rc = main(["--export-html", ""])
        self.assertEqual(rc, 1)
        self.assertIn("non-empty", err_buf.getvalue().lower())

        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(IsADirectoryError):
                export_visualizer_html(Path(tmp))
            if hasattr(os, "mkfifo"):
                fifo = Path(tmp) / "pipe.html"
                os.mkfifo(fifo)
                with self.assertRaises(ValueError):
                    export_visualizer_html(fifo)


if __name__ == "__main__":
    unittest.main()
