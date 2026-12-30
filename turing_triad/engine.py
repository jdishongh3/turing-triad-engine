#!/usr/bin/env python3
"""Three-Regime Biomimetic Turing Architecture Engine."""
from __future__ import annotations

import argparse
import base64
from dataclasses import dataclass, field
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import stat
import sys
import tempfile
from typing import Any, Sequence


MAX_DIFFUSION_SUBSTEPS = 10_000
MAX_TOTAL_DIFFUSION_SUBSTEPS = 1_000_000
GENESIS_HASH = "0" * 64
VALID_ENCLAVE_MODES = ("JUVENILE_SPOT_MONOLITH", "ADULT_JAGUAR_ROSETTE")
_HEX_LOWER_CHARS = frozenset("0123456789abcdef")


def _validate_finite_float(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    try:
        fval = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} overflows float range") from exc
    if not math.isfinite(fval):
        raise ValueError(f"{name} must be a finite number")
    return fval


def _validate_identifier(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a non-empty string")
    if value != value.strip() or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError(f"{name} must not contain leading/trailing whitespace or control characters")
    return value


def _is_sha256_hex(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(ch in _HEX_LOWER_CHARS for ch in value)
    )


class PufferfishGraphMesh:
    def __init__(self, node_loads: dict[str, float], edges: list[tuple[str, str]]) -> None:
        self.loads: dict[str, float] = {}
        for node, load in node_loads.items():
            node_id = _validate_identifier(node, "node_id")
            self.loads[node_id] = _validate_finite_float(load, f"node_loads[{node_id!r}]")
        self.edges: set[tuple[str, str]] = set()
        for u, v in edges:
            u_id = _validate_identifier(u, "edge endpoint")
            v_id = _validate_identifier(v, "edge endpoint")
            if u_id not in self.loads or v_id not in self.loads:
                raise ValueError(f"Edge ({u_id!r}, {v_id!r}) references unknown node")
            if u_id != v_id:
                self.edges.add((u_id, v_id) if u_id < v_id else (v_id, u_id))

    def sever_node_and_heal(self, failed_node: str) -> int:
        if failed_node not in self.loads:
            self.edges = {(u, v) for (u, v) in self.edges if u != failed_node and v != failed_node}
            return 0

        orphan_load = _validate_finite_float(self.loads[failed_node], f"loads[{failed_node!r}]")
        neighbors = sorted(
            {
                (v if u == failed_node else u)
                for (u, v) in self.edges
                if (u == failed_node or v == failed_node) and u != v
            }
        )

        # Compute and verify all load updates transactionally before mutating state.
        pending_updates: dict[str, float] = {}
        if neighbors:
            share = orphan_load / len(neighbors)
            for nb in neighbors:
                if nb not in self.loads:
                    raise ValueError(f"Incident edge references unknown neighbor {nb!r}")
                cur = _validate_finite_float(self.loads[nb], f"loads[{nb!r}]")
                updated = cur + share
                if not math.isfinite(updated):
                    raise ValueError(f"Load redistribution overflow on neighbor {nb!r}")
                pending_updates[nb] = updated
        elif len(self.loads) > 1 and orphan_load != 0.0:
            remaining = sorted(k for k in self.loads if k != failed_node)
            share = orphan_load / len(remaining)
            for node in remaining:
                cur = _validate_finite_float(self.loads[node], f"loads[{node!r}]")
                updated = cur + share
                if not math.isfinite(updated):
                    raise ValueError(f"Load redistribution overflow on node {node!r}")
                pending_updates[node] = updated

        del self.loads[failed_node]
        self.edges = {(u, v) for (u, v) in self.edges if u != failed_node and v != failed_node}
        self.loads.update(pending_updates)

        healed_links = 0
        if len(neighbors) >= 2:
            n_nb = len(neighbors)
            for i in range(n_nb):
                a, b = neighbors[i], neighbors[(i + 1) % n_nb]
                if a != b:
                    pair = (a, b) if a < b else (b, a)
                    if pair not in self.edges and (pair[1], pair[0]) not in self.edges:
                        self.edges.add(pair)
                        healed_links += 1
        return healed_links

    def diffuse(self, steps: int = 1, kappa: float = 0.18) -> float:
        if isinstance(steps, bool) or not isinstance(steps, int) or steps < 0:
            raise ValueError("steps must be a non-negative integer")
        kappa_val = _validate_finite_float(kappa, "kappa")
        if kappa_val < 0.0:
            raise ValueError("kappa must be non-negative")

        loads = self.loads
        n = len(loads)
        if n == 0:
            if self.edges:
                raise ValueError("Edges reference unknown nodes in empty mesh")
            return 0.0

        isfinite = math.isfinite
        nodes = list(loads.keys())
        idx_map: dict[str, int] = {}
        vals: list[float] = [0.0] * n
        max_abs = 0.0
        for i, k in enumerate(nodes):
            _validate_identifier(k, "node_id")
            raw = loads[k]
            if type(raw) is float:
                if not isfinite(raw):
                    raise ValueError(f"loads[{k!r}] must be a finite number")
                fval = raw
            else:
                fval = _validate_finite_float(raw, f"loads[{k!r}]")
            idx_map[k] = i
            vals[i] = fval
            abs_v = -fval if fval < 0.0 else fval
            if abs_v > max_abs:
                max_abs = abs_v

        canonical_edges: set[tuple[str, str]] = set()
        for u, v in self.edges:
            if u not in idx_map or v not in idx_map:
                raise ValueError(f"Edge ({u!r}, {v!r}) references unknown node")
            if u != v:
                canonical_edges.add((u, v) if u < v else (v, u))

        if steps > 0 and kappa_val > 0.0 and canonical_edges:
            sorted_edges = sorted(canonical_edges)
            idx_edges: list[tuple[int, int]] = []
            degrees = [0] * n
            for u, v in sorted_edges:
                ui = idx_map[u]
                vi = idx_map[v]
                idx_edges.append((ui, vi))
                degrees[ui] += 1
                degrees[vi] += 1

            # Anderson-Morley bound: lambda_max(L) <= max_{(u,v) in E} (deg(u) + deg(v)).
            # Sub-stepping when kappa * B > 1 guarantees CFL stability & discrete max principle.
            max_edge_deg_sum = max(degrees[ui] + degrees[vi] for ui, vi in idx_edges)
            stability_ratio = kappa_val * max_edge_deg_sum
            if stability_ratio > 1.0:
                substeps = math.ceil(stability_ratio)
                if substeps > MAX_DIFFUSION_SUBSTEPS:
                    raise ValueError(
                        f"kappa={kappa_val} requires {substeps} substeps exceeding stability cap ({MAX_DIFFUSION_SUBSTEPS})"
                    )
            else:
                substeps = 1

            sub_kappa = kappa_val / substeps
            total_substeps = steps * substeps
            if total_substeps > MAX_TOTAL_DIFFUSION_SUBSTEPS:
                raise ValueError(
                    f"Total diffusion substeps ({total_substeps}) exceeds cap ({MAX_TOTAL_DIFFUSION_SUBSTEPS})"
                )
            if max_abs < 1e300:
                for _ in range(total_substeps):
                    deltas = [0.0] * n
                    for ui, vi in idx_edges:
                        flow = sub_kappa * (vals[ui] - vals[vi])
                        deltas[ui] -= flow
                        deltas[vi] += flow
                    for i in range(n):
                        vals[i] += deltas[i]
            else:
                for _ in range(total_substeps):
                    deltas = [0.0] * n
                    for ui, vi in idx_edges:
                        vu = vals[ui]
                        vv = vals[vi]
                        diff = vu - vv
                        flow = sub_kappa * diff if isfinite(diff) else (sub_kappa * vu - sub_kappa * vv)
                        deltas[ui] -= flow
                        deltas[vi] += flow
                    for i in range(n):
                        updated = vals[i] + deltas[i]
                        if not isfinite(updated):
                            raise ValueError(f"Non-finite load encountered on node {nodes[i]!r}")
                        vals[i] = updated

        spread = max(vals) - min(vals)
        if not isfinite(spread):
            raise ValueError("Non-finite load spread")

        # Commit updated loads atomically only after full validation succeeds.
        for i, k in enumerate(nodes):
            loads[k] = vals[i]
        return round(spread, 6)

    def diffuse_step(self, kappa: float = 0.18) -> float:
        return self.diffuse(steps=1, kappa=kappa)


@dataclass
class FrontierRecord:
    seq: int
    frontier_state: list[int]
    hormone_level: float
    prev_hash: str
    entry_hash: str


class ConeSnailFrontierLedger:
    def __init__(self, width: int = 16, hormone_quench_ceiling: float = 0.72) -> None:
        if isinstance(width, bool) or not isinstance(width, int) or width < 1:
            raise ValueError("width must be a positive integer")
        ceiling = _validate_finite_float(hormone_quench_ceiling, "hormone_quench_ceiling")
        if not (0.0 < ceiling <= 1.0):
            raise ValueError("hormone_quench_ceiling must be in (0.0, 1.0]")
        self.width = width
        self.quench_ceiling = ceiling
        self.frontier = [0] * width
        self.inhibitor = [0.0] * width
        self.records: list[FrontierRecord] = []

    @staticmethod
    def _compute_entry_hash(
        seq: int,
        frontier_state: list[int],
        hormone_level: float,
        prev_hash: str,
    ) -> str:
        payload = json.dumps(
            {
                "frontier": frontier_state,
                "hormone": hormone_level,
                "prev": prev_hash,
                "seq": seq,
            },
            sort_keys=True,
            allow_nan=False,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def append_wave_step(self, ingress_spikes: Sequence[int]) -> tuple[bool, FrontierRecord]:
        if isinstance(ingress_spikes, (str, bytes)):
            raise ValueError("ingress_spikes must be a sequence of binary ints (0 or 1)")
        width = self.width
        if isinstance(width, bool) or not isinstance(width, int) or width < 1:
            raise ValueError("width must be a positive integer")

        spikes = list(ingress_spikes)
        if len(spikes) != width:
            raise ValueError("Spike vector must match frontier width")
        spike_sum = 0
        for spike in spikes:
            if type(spike) is not int or (spike != 0 and spike != 1):
                raise ValueError("Each ingress spike must be 0 or 1")
            spike_sum += spike

        ceiling = _validate_finite_float(self.quench_ceiling, "quench_ceiling")
        if not (0.0 < ceiling <= 1.0):
            raise ValueError("quench_ceiling must be in (0.0, 1.0]")

        frontier = self.frontier
        inhibitor = self.inhibitor
        if not isinstance(frontier, list) or len(frontier) != width:
            raise ValueError("Internal frontier state length does not match width")
        if not isinstance(inhibitor, list) or len(inhibitor) != width:
            raise ValueError("Internal inhibitor state length does not match width")

        active_count = 0
        for cell in frontier:
            if type(cell) is not int or (cell != 0 and cell != 1):
                raise ValueError("Internal frontier state must contain only 0 or 1")
            active_count += cell

        clean_inhibitor = [0.0] * width
        for i, inh in enumerate(inhibitor):
            if type(inh) is float:
                if not (0.0 <= inh <= 1.0):
                    raise ValueError("Internal inhibitor state must be finite in [0.0, 1.0]")
                clean_inhibitor[i] = inh
            else:
                inh_f = _validate_finite_float(inh, f"inhibitor[{i}]")
                if not (0.0 <= inh_f <= 1.0):
                    raise ValueError("Internal inhibitor state must be finite in [0.0, 1.0]")
                clean_inhibitor[i] = inh_f

        if self.records:
            tip = self.records[-1]
            if (
                not isinstance(tip, FrontierRecord)
                or type(tip.seq) is not int
                or tip.seq != len(self.records)
                or not _is_sha256_hex(tip.entry_hash)
            ):
                raise ValueError("Cannot append to corrupted ledger tip")
            prev_h = tip.entry_hash
        else:
            prev_h = GENESIS_HASH

        active_density = active_count / width
        hormone = round(0.55 * active_density + 0.45 * (spike_sum / width), 4)
        if hormone == 0.0:
            hormone = 0.0

        quenched = hormone >= ceiling
        next_f = [0] * width
        next_inh = clean_inhibitor

        if width == 1:
            drive = spikes[0]
            inh0 = next_inh[0]
            if quenched or inh0 > 0.65:
                next_f[0] = 0
                next_inh[0] = max(0.0, inh0 * 0.55)
            elif drive in (1, 2):
                next_f[0] = 1
                next_inh[0] = min(1.0, inh0 + 0.42)
            else:
                next_f[0] = 0
                next_inh[0] = max(0.0, inh0 - 0.18)
        elif width == 2:
            for i in range(2):
                drive = spikes[i] + frontier[1 - i]
                inh_i = next_inh[i]
                if quenched or inh_i > 0.65:
                    next_f[i] = 0
                    next_inh[i] = max(0.0, inh_i * 0.55)
                elif drive == 1 or drive == 2:
                    next_f[i] = 1
                    next_inh[i] = min(1.0, inh_i + 0.42)
                else:
                    next_f[i] = 0
                    next_inh[i] = max(0.0, inh_i - 0.18)
        else:
            padded = [frontier[-1], *frontier, frontier[0]]
            for i in range(width):
                drive = spikes[i] + padded[i] + padded[i + 2]
                inh_i = next_inh[i]
                if quenched or inh_i > 0.65:
                    next_f[i] = 0
                    next_inh[i] = max(0.0, inh_i * 0.55)
                elif drive == 1 or drive == 2:
                    next_f[i] = 1
                    next_inh[i] = min(1.0, inh_i + 0.42)
                else:
                    next_f[i] = 0
                    next_inh[i] = max(0.0, inh_i - 0.18)

        seq = len(self.records) + 1
        eh = self._compute_entry_hash(seq, next_f, hormone, prev_h)
        stored = FrontierRecord(
            seq=seq,
            frontier_state=list(next_f),
            hormone_level=hormone,
            prev_hash=prev_h,
            entry_hash=eh,
        )
        self.frontier = next_f
        self.inhibitor = next_inh
        self.records.append(stored)
        returned = FrontierRecord(
            seq=stored.seq,
            frontier_state=list(stored.frontier_state),
            hormone_level=stored.hormone_level,
            prev_hash=stored.prev_hash,
            entry_hash=stored.entry_hash,
        )
        return quenched, returned

    def verify_chain(self) -> bool:
        width = self.width
        if isinstance(width, bool) or not isinstance(width, int) or width < 1:
            return False
        prev = GENESIS_HASH
        for expected_seq, r in enumerate(self.records, start=1):
            if not isinstance(r, FrontierRecord):
                return False
            if type(r.seq) is not int or r.seq != expected_seq:
                return False
            if not _is_sha256_hex(r.prev_hash) or not _is_sha256_hex(r.entry_hash):
                return False
            if not hmac.compare_digest(r.prev_hash, prev):
                return False
            fstate = r.frontier_state
            if not isinstance(fstate, list) or len(fstate) != width:
                return False
            for cell in fstate:
                if type(cell) is not int or (cell != 0 and cell != 1):
                    return False
            hormone = r.hormone_level
            if type(hormone) is not float or not (0.0 <= hormone <= 1.0) or math.copysign(1.0, hormone) < 0.0:
                return False
            expected_hash = self._compute_entry_hash(r.seq, fstate, hormone, prev)
            if not hmac.compare_digest(expected_hash, r.entry_hash):
                return False
            prev = r.entry_hash
        return True

    def checkpoint_digest(self) -> str:
        if not self.verify_chain():
            raise ValueError("Cannot emit checkpoint digest for invalid ledger chain")
        return self.records[-1].entry_hash if self.records else GENESIS_HASH


@dataclass
class JaguarRosetteEnclave:
    enclave_id: str
    load: float
    split_threshold: float = 10.0
    mode: str = "JUVENILE_SPOT_MONOLITH"
    zones: dict[str, list[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.enclave_id = _validate_identifier(self.enclave_id, "enclave_id")
        self.load = _validate_finite_float(self.load, "load")
        if self.load < 0.0:
            raise ValueError("load must be non-negative")
        self.split_threshold = _validate_finite_float(self.split_threshold, "split_threshold")
        if self.split_threshold <= 0.0:
            raise ValueError("split_threshold must be positive")
        if self.mode not in VALID_ENCLAVE_MODES:
            raise ValueError(f"mode must be one of {VALID_ENCLAVE_MODES}")
        if not isinstance(self.zones, dict):
            raise ValueError("zones must be a dict mapping zone names to worker lists")
        copied_zones: dict[str, list[str]] = {}
        for zone_name, members in self.zones.items():
            z_id = _validate_identifier(zone_name, "zone name")
            if isinstance(members, (str, bytes)) or not isinstance(members, Sequence):
                raise ValueError(f"zones[{z_id!r}] must be a sequence of worker IDs")
            copied_zones[z_id] = [_validate_identifier(w, "worker ID") for w in members]
        self.zones = copied_zones

    def evaluate_bifurcation(self, workers: Sequence[str]) -> dict[str, Any]:
        enclave_id = _validate_identifier(self.enclave_id, "enclave_id")
        load_val = _validate_finite_float(self.load, "load")
        if load_val < 0.0:
            raise ValueError("load must be non-negative")
        threshold_val = _validate_finite_float(self.split_threshold, "split_threshold")
        if threshold_val <= 0.0:
            raise ValueError("split_threshold must be positive")

        if isinstance(workers, (str, bytes)):
            raise ValueError("workers must be a sequence of unique non-empty worker IDs")
        worker_list = [_validate_identifier(worker, "worker ID") for worker in workers]
        if len(set(worker_list)) != len(worker_list):
            raise ValueError("Worker IDs must be unique to preserve enclave zone isolation")

        if load_val < threshold_val or len(worker_list) < 3:
            self.mode = "JUVENILE_SPOT_MONOLITH"
            self.zones = {"MONOLITH": list(worker_list)}
        else:
            self.mode = "ADULT_JAGUAR_ROSETTE"
            self.zones = {
                "PERIMETER_GATE_RING": list(worker_list[2:]),
                "ANNULAR_MOAT": [worker_list[1]],
                "CENTRAL_SENTINEL_FLECK": [worker_list[0]],
            }
        return {
            "enclave_id": enclave_id,
            "mode": self.mode,
            "zones": {zone: list(members) for zone, members in self.zones.items()},
        }

    def verify_isolation(self) -> bool:
        try:
            _validate_identifier(self.enclave_id, "enclave_id")
        except ValueError:
            return False
        if not isinstance(self.zones, dict):
            return False
        if self.mode == "JUVENILE_SPOT_MONOLITH":
            if set(self.zones.keys()) != {"MONOLITH"}:
                return False
            members = self.zones["MONOLITH"]
            if not isinstance(members, list):
                return False
            seen: set[str] = set()
            for w in members:
                try:
                    wid = _validate_identifier(w, "worker ID")
                except ValueError:
                    return False
                if wid in seen:
                    return False
                seen.add(wid)
            return True
        if self.mode == "ADULT_JAGUAR_ROSETTE":
            required = {"PERIMETER_GATE_RING", "ANNULAR_MOAT", "CENTRAL_SENTINEL_FLECK"}
            if set(self.zones.keys()) != required:
                return False
            seen = set()
            for zone in required:
                members = self.zones[zone]
                if not isinstance(members, list) or not members:
                    return False
                for w in members:
                    try:
                        wid = _validate_identifier(w, "worker ID")
                    except ValueError:
                        return False
                    if wid in seen:
                        return False
                    seen.add(wid)
            return True
        return False


def _build_visualizer_html() -> str:
    style_body = (
        "\n"
        "  body { background:#0b0f17; color:#e2e8f0; font-family:system-ui,sans-serif; margin:24px; }\n"
        "  canvas { border:1px solid #334155; border-radius:8px; background:#020617; }\n"
    )
    script_body = (
        "\n"
        "const canvas = document.getElementById('c');\n"
        "const ctx = canvas && canvas.getContext('2d');\n"
        "if (ctx) {\n"
        "  let row = Array.from({length: 60}, (_, i) => (i === 30 ? 1 : 0));\n"
        "  for (let y = 0; y < 30; y++) {\n"
        "    row.forEach((v, x) => {\n"
        "      ctx.fillStyle = v ? '#38bdf8' : '#0f172a';\n"
        "      ctx.fillRect(x * 8, y * 8, 7, 7);\n"
        "    });\n"
        "    row = row.map((v, i) => ((row[(i+59)%60] ^ (v | row[(i+1)%60]))));\n"
        "  }\n"
        "}\n"
    )
    style_hash = base64.b64encode(hashlib.sha256(style_body.encode("utf-8")).digest()).decode("ascii")
    script_hash = base64.b64encode(hashlib.sha256(script_body.encode("utf-8")).digest()).decode("ascii")
    csp = (
        f"default-src 'none'; "
        f"style-src 'sha256-{style_hash}'; "
        f"script-src 'sha256-{script_hash}'; "
        f"base-uri 'none'; "
        f"form-action 'none'; "
        f"object-src 'none'"
    )
    return (
        "<!DOCTYPE html>\n"
        "<html lang=\"en\">\n"
        "<head>\n"
        "<meta charset=\"utf-8\"/>\n"
        f"<meta http-equiv=\"Content-Security-Policy\" content=\"{csp}\"/>\n"
        "<title>Turing Triad Engine Visualizer</title>\n"
        f"<style>{style_body}</style>\n"
        "</head>\n"
        "<body>\n"
        "<h2>Turing Triad Engine — Cone Snail 1D Frontier &amp; Rosette Field</h2>\n"
        "<canvas id=\"c\" width=\"480\" height=\"240\"></canvas>\n"
        f"<script>{script_body}</script>\n"
        "</body>\n"
        "</html>\n"
    )


_VISUALIZER_HTML: str = _build_visualizer_html()


def _check_safe_output_target(target: Path) -> None:
    try:
        st = target.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISLNK(st.st_mode):
        raise ValueError(f"Refusing to write visualizer HTML to symlink: {target}")
    if stat.S_ISDIR(st.st_mode):
        raise IsADirectoryError(f"Target path is a directory: {target}")
    if not stat.S_ISREG(st.st_mode):
        raise ValueError(f"Refusing to overwrite non-regular file target: {target}")


def export_visualizer_html(out_path: Path | str) -> None:
    if not isinstance(out_path, (Path, str)) or not str(out_path).strip():
        raise ValueError("out_path must be a non-empty Path or string")
    target = Path(out_path)
    _check_safe_output_target(target)

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target.parent,
            prefix=".triad_viz_",
            suffix=".tmp",
            delete=False,
        ) as tmp:
            tmp.write(_VISUALIZER_HTML)
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp_path = Path(tmp.name)
        _check_safe_output_target(target)
        os.replace(tmp_path, target)
        tmp_path = None
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def run_self_test() -> dict[str, Any]:
    mesh = PufferfishGraphMesh(
        {"n0": 40.0, "n1": 10.0, "n2": 10.0, "n3": 10.0},
        [("n0", "n1"), ("n0", "n2"), ("n0", "n3"), ("n1", "n2")],
    )
    initial_total = sum(mesh.loads.values())
    healed = mesh.sever_node_and_heal("n2")
    spread = mesh.diffuse(steps=25, kappa=0.22)
    if abs(sum(mesh.loads.values()) - initial_total) >= 1e-9:
        raise RuntimeError("Pufferfish mesh violated total load conservation invariant")
    if not (spread < 1.0):
        raise RuntimeError(f"Pufferfish mesh failed to converge load spread: {spread}")

    ledger = ConeSnailFrontierLedger(width=12, hormone_quench_ceiling=0.55)
    quench_seen = False
    for step in range(8):
        spikes = [1] * 12 if step in (3, 4) else [1 if i == 0 else 0 for i in range(12)]
        q, _ = ledger.append_wave_step(spikes)
        quench_seen = quench_seen or q
    chain_ok = ledger.verify_chain()
    if not (quench_seen and chain_ok):
        raise RuntimeError("Cone Snail ledger failed wave-quench or chain-verification invariant")

    enclave = JaguarRosetteEnclave("core-alpha", load=18.5, split_threshold=10.0)
    rosette = enclave.evaluate_bifurcation(["w_audit", "w_quarantine", "w_api1", "w_api2", "w_api3"])
    if rosette["mode"] != "ADULT_JAGUAR_ROSETTE":
        raise RuntimeError(f"Jaguar enclave failed to bifurcate into rosette mode: {rosette['mode']}")
    if len(rosette["zones"]["CENTRAL_SENTINEL_FLECK"]) != 1:
        raise RuntimeError("Jaguar enclave central sentinel fleck size invariant violated")
    if not enclave.verify_isolation():
        raise RuntimeError("Jaguar enclave zone isolation invariant violated")

    return {
        "pufferfish_load_spread_after_healing": spread,
        "pufferfish_healed_edges": healed,
        "cone_snail_chain_verified": chain_ok,
        "cone_snail_quench_triggered": quench_seen,
        "jaguar_enclave_mode": rosette["mode"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Turing Triad Engine CLI")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--export-html", default=None)
    args = parser.parse_args(argv)
    if args.export_html is not None:
        try:
            export_visualizer_html(args.export_html)
        except (ValueError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
    print(json.dumps(run_self_test(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
