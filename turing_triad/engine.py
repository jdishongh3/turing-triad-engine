#!/usr/bin/env python3
"""Three-Regime Biomimetic Turing Architecture Engine."""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import sys
from typing import Any


class PufferfishGraphMesh:
    def __init__(self, node_loads: dict[str, float], edges: list[tuple[str, str]]) -> None:
        self.loads = dict(node_loads)
        self.edges: set[tuple[str, str]] = set()
        for u, v in edges:
            if u != v:
                self.edges.add((min(u, v), max(u, v)))

    def sever_node_and_heal(self, failed_node: str) -> int:
        neighbors = [
            (v if u == failed_node else u)
            for (u, v) in list(self.edges)
            if u == failed_node or v == failed_node
        ]
        orphan_load = self.loads.pop(failed_node, 0.0)
        self.edges = {(u, v) for (u, v) in self.edges if u != failed_node and v != failed_node}
        healed_links = 0
        if neighbors:
            share = orphan_load / len(neighbors)
            for nb in neighbors:
                self.loads[nb] += share
            for i in range(len(neighbors)):
                a, b = neighbors[i], neighbors[(i + 1) % len(neighbors)]
                if a != b:
                    pair = (min(a, b), max(a, b))
                    if pair not in self.edges:
                        self.edges.add(pair)
                        healed_links += 1
        return healed_links

    def diffuse_step(self, kappa: float = 0.18) -> float:
        deltas = {k: 0.0 for k in self.loads}
        for u, v in self.edges:
            flow = kappa * (self.loads[u] - self.loads[v])
            deltas[u] -= flow
            deltas[v] += flow
        for k in self.loads:
            self.loads[k] += deltas[k]
        vals = list(self.loads.values())
        return round(max(vals) - min(vals), 6) if vals else 0.0


@dataclass
class FrontierRecord:
    seq: int
    frontier_state: list[int]
    hormone_level: float
    prev_hash: str
    entry_hash: str


class ConeSnailFrontierLedger:
    def __init__(self, width: int = 16, hormone_quench_ceiling: float = 0.72) -> None:
        self.width = width
        self.quench_ceiling = hormone_quench_ceiling
        self.frontier = [0] * width
        self.inhibitor = [0.0] * width
        self.records: list[FrontierRecord] = []

    def append_wave_step(self, ingress_spikes: list[int]) -> tuple[bool, FrontierRecord]:
        if len(ingress_spikes) != self.width:
            raise ValueError("Spike vector must match frontier width")
        active_density = sum(1 for x in self.frontier if x > 0) / self.width
        hormone = round(0.55 * active_density + 0.45 * (sum(ingress_spikes) / max(1, self.width)), 4)

        quenched = hormone >= self.quench_ceiling
        next_f = [0] * self.width
        for i in range(self.width):
            left = self.frontier[(i - 1) % self.width]
            right = self.frontier[(i + 1) % self.width]
            drive = ingress_spikes[i] + left + right
            if quenched or self.inhibitor[i] > 0.65:
                next_f[i] = 0
                self.inhibitor[i] = max(0.0, self.inhibitor[i] * 0.55)
            elif drive in (1, 2):
                next_f[i] = 1
                self.inhibitor[i] = min(1.0, self.inhibitor[i] + 0.42)
            else:
                next_f[i] = 0
                self.inhibitor[i] = max(0.0, self.inhibitor[i] - 0.18)

        self.frontier = next_f
        prev_h = self.records[-1].entry_hash if self.records else ("0" * 64)
        seq = len(self.records) + 1
        payload = json.dumps({"seq": seq, "frontier": next_f, "hormone": hormone, "prev": prev_h}, sort_keys=True)
        eh = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        rec = FrontierRecord(seq=seq, frontier_state=list(next_f), hormone_level=hormone, prev_hash=prev_h, entry_hash=eh)
        self.records.append(rec)
        return quenched, rec

    def verify_chain(self) -> bool:
        prev = "0" * 64
        for r in self.records:
            if r.prev_hash != prev:
                return False
            payload = json.dumps({"seq": r.seq, "frontier": r.frontier_state, "hormone": r.hormone_level, "prev": prev}, sort_keys=True)
            if hashlib.sha256(payload.encode("utf-8")).hexdigest() != r.entry_hash:
                return False
            prev = r.entry_hash
        return True


@dataclass
class JaguarRosetteEnclave:
    enclave_id: str
    load: float
    split_threshold: float = 10.0
    mode: str = "JUVENILE_SPOT_MONOLITH"
    zones: dict[str, list[str]] = field(default_factory=dict)

    def evaluate_bifurcation(self, workers: list[str]) -> dict[str, Any]:
        if self.load < self.split_threshold or len(workers) < 3:
            self.mode = "JUVENILE_SPOT_MONOLITH"
            self.zones = {"MONOLITH": list(workers)}
        else:
            self.mode = "ADULT_JAGUAR_ROSETTE"
            self.zones = {
                "PERIMETER_GATE_RING": workers[2:],
                "ANNULAR_MOAT": [workers[1]],
                "CENTRAL_SENTINEL_FLECK": [workers[0]],
            }
        return {"enclave_id": self.enclave_id, "mode": self.mode, "zones": self.zones}


def export_visualizer_html(out_path: Path) -> None:
    html = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>Turing Triad Engine Visualizer</title>
<style>
  body { background:#0b0f17; color:#e2e8f0; font-family:system-ui,sans-serif; margin:24px; }
  canvas { border:1px solid #334155; border-radius:8px; background:#020617; }
</style>
</head>
<body>
<h2>Turing Triad Engine — Cone Snail 1D Frontier &amp; Rosette Field</h2>
<canvas id="c" width="480" height="240"></canvas>
<script>
const ctx = document.getElementById('c').getContext('2d');
let row = Array.from({length: 60}, (_, i) => (i === 30 ? 1 : 0));
for (let y = 0; y < 30; y++) {
  row.forEach((v, x) => {
    ctx.fillStyle = v ? '#38bdf8' : '#0f172a';
    ctx.fillRect(x * 8, y * 8, 7, 7);
  });
  row = row.map((v, i) => ((row[(i+59)%60] ^ (v | row[(i+1)%60]))));
}
</script>
</body>
</html>
"""
    out_path.write_text(html, encoding="utf-8")


def run_self_test() -> dict[str, Any]:
    mesh = PufferfishGraphMesh(
        {"n0": 40.0, "n1": 10.0, "n2": 10.0, "n3": 10.0},
        [("n0", "n1"), ("n0", "n2"), ("n0", "n3"), ("n1", "n2")],
    )
    initial_total = sum(mesh.loads.values())
    healed = mesh.sever_node_and_heal("n2")
    spread = 0.0
    for _ in range(25):
        spread = mesh.diffuse_step(kappa=0.22)
    assert abs(sum(mesh.loads.values()) - initial_total) < 1e-9
    assert spread < 1.0

    ledger = ConeSnailFrontierLedger(width=12, hormone_quench_ceiling=0.55)
    quench_seen = False
    for step in range(8):
        spikes = [1] * 12 if step in (3, 4) else [1 if i == 0 else 0 for i in range(12)]
        q, _ = ledger.append_wave_step(spikes)
        quench_seen = quench_seen or q
    assert quench_seen and ledger.verify_chain()

    enclave = JaguarRosetteEnclave("core-alpha", load=18.5, split_threshold=10.0)
    rosette = enclave.evaluate_bifurcation(["w_audit", "w_quarantine", "w_api1", "w_api2", "w_api3"])
    assert rosette["mode"] == "ADULT_JAGUAR_ROSETTE"
    assert len(rosette["zones"]["CENTRAL_SENTINEL_FLECK"]) == 1

    return {
        "pufferfish_load_spread_after_healing": spread,
        "pufferfish_healed_edges": healed,
        "cone_snail_chain_verified": ledger.verify_chain(),
        "cone_snail_quench_triggered": quench_seen,
        "jaguar_enclave_mode": rosette["mode"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Turing Triad Engine CLI")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--export-html", default=None)
    args = parser.parse_args(argv)
    if args.export_html:
        export_visualizer_html(Path(args.export_html))
    print(json.dumps(run_self_test(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
