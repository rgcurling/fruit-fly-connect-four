"""M1 feasibility benchmark: one whole-brain LIF network, 150 ms per decision.

    cd backend
    python -m brain.benchmark                   # both modes, report + raster
    python -m brain.benchmark --mode runtime    # one mode only

Two stimuli are run on the *same* built network (only the Poisson rates change):

* ``olfactory50``: 50 olfactory receptor neurons, sampled with a fixed seed.
  The "~50 sensory neurons" of the plan; previews the olfactory input option of M2.
* ``sugar``: the paper's sugar GRNs (20 of 21 exist in v783). Correctness check:
  Shiu et al. show these drive MN9, the proboscis motor neuron.

Each mode runs in its own subprocess because Brian2's device is process-global.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from brain import data

OUT_DIR = Path(__file__).resolve().parent / "output"  # gitignored: spikes, C++ build
RESULTS_DIR = data.REPO_ROOT / "docs" / "results"
FIG_DIR = data.REPO_ROOT / "docs" / "figures"

RATE_HZ = 150.0  # Shiu et al. default r_poi
INPUT_SEED = 783


def choose_inputs(conn: data.Connectome, ann) -> dict[str, np.ndarray]:
    olf_ids = ann.index[(ann.super_class == "sensory") & (ann.cell_class == "olfactory")]
    olf_idx = conn.index_of(olf_ids)
    rng = np.random.default_rng(INPUT_SEED)
    olfactory50 = np.sort(rng.choice(olf_idx, size=50, replace=False))
    sugar = conn.index_of(data.SHIU_SUGAR_GRNS)
    return {"olfactory50": olfactory50, "sugar": sugar}


def run_mode(mode: str, duration_ms: float, repeats: int) -> dict:
    """Build once, run each stimulus ``repeats`` times. Executed in a subprocess."""
    from brain.sim import BrainSim

    t0 = time.perf_counter()
    conn = data.load_connectome()
    ann = data.load_annotations()
    load_s = time.perf_counter() - t0

    stimuli = choose_inputs(conn, ann)
    pool = np.unique(np.concatenate(list(stimuli.values())))

    t1 = time.perf_counter()
    sim = BrainSim(conn.n_neurons, conn.pre, conn.post, conn.weight, input_idx=pool,
                   duration_ms=duration_ms, mode=mode,
                   build_dir=OUT_DIR / "cpp_standalone", seed=0)
    build_s = time.perf_counter() - t1

    out = {"mode": mode, "duration_ms": duration_ms, "n_neurons": conn.n_neurons,
           "n_connections": conn.n_connections, "load_data_s": load_s,
           "build_s": build_s, "build_breakdown_s": sim.timings, "stimuli": {}}

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, idx in stimuli.items():
        rates = np.where(np.isin(pool, idx), RATE_HZ, 0.0)
        runs = []
        for k in range(repeats):
            res = sim.run(rates)
            runs.append({"wall_s": res.wall_s, "n_spikes": res.n_spikes, "n_active": res.n_active})
            if k == 0:
                np.savez_compressed(OUT_DIR / f"spikes_{mode}_{name}.npz", i=res.spike_i,
                                    t=res.spike_t_ms, inputs=idx, duration_ms=duration_ms)
        out["stimuli"][name] = {"n_inputs": int(len(idx)), "rate_hz": RATE_HZ, "runs": runs}
        print(f"[{mode}] {name}: " + ", ".join(
            f"{r['wall_s']:.2f}s/{r['n_active']} neurons/{r['n_spikes']} spikes" for r in runs),
            flush=True)
    return out


def top_active(spikes: dict, conn: data.Connectome, ann, n: int = 20) -> list[dict]:
    counts = np.bincount(spikes["i"], minlength=conn.n_neurons)
    counts[spikes["inputs"]] = 0  # driven neurons fire by construction; rank the rest
    order = np.argsort(counts)[::-1][:n]
    rows = []
    for i in order:
        rid = int(conn.root_ids[i])
        a = ann.loc[rid] if rid in ann.index else {}
        rows.append({"root_id": rid, "spikes": int(counts[i]),
                     "rate_hz": round(counts[i] / (float(spikes["duration_ms"]) / 1000), 1),
                     "cell_type": data.label(ann, rid),
                     "super_class": a.get("super_class", "") if len(a) else "",
                     "side": a.get("side", "") if len(a) else ""})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mode", choices=["runtime", "standalone", "both"], default="both")
    ap.add_argument("--duration-ms", type=float, default=150.0)
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    modes = ["runtime", "standalone"] if args.mode == "both" else [args.mode]

    if args.worker:
        res = run_mode(modes[0], args.duration_ms, args.repeats)
        (RESULTS_DIR / f"m1_benchmark_{modes[0]}.json").write_text(json.dumps(res, indent=2))
        return

    for mode in modes:
        t = time.perf_counter()
        subprocess.run([sys.executable, "-m", "brain.benchmark", "--worker", "--mode", mode,
                        "--duration-ms", str(args.duration_ms), "--repeats", str(args.repeats)],
                       check=True, cwd=Path(__file__).resolve().parents[1],
                       env={**os.environ, "PYTHONWARNINGS": "ignore"})
        print(f"[{mode}] total process wall-clock {time.perf_counter() - t:.1f}s", flush=True)

    report(modes)


def report(modes: list[str]) -> None:
    from brain.plots import raster

    conn = data.load_connectome()
    ann = data.load_annotations()
    summary = {}
    for mode in modes:
        r = json.loads((RESULTS_DIR / f"m1_benchmark_{mode}.json").read_text())
        print(f"\n== {mode} ==  load data {r['load_data_s']:.1f}s | build {r['build_s']:.1f}s "
              f"{ {k: round(v, 1) for k, v in r['build_breakdown_s'].items()} }")
        for name, s in r["stimuli"].items():
            walls = [x["wall_s"] for x in s["runs"]]
            steady = walls[1:] or walls
            print(f"   {name:12s} first run {walls[0]:.2f}s | later runs mean {np.mean(steady):.2f}s "
                  f"| {s['runs'][0]['n_active']} neurons spiked, {s['runs'][0]['n_spikes']} spikes")
            summary.setdefault(name, {})[mode] = float(np.mean(steady))

    mode = modes[0]
    for name in ("olfactory50", "sugar"):
        spikes = dict(np.load(OUT_DIR / f"spikes_{mode}_{name}.npz"))
        rows = top_active(spikes, conn, ann)
        (RESULTS_DIR / f"m1_top20_{name}.json").write_text(json.dumps(rows, indent=2))
        print(f"\nTop 20 most active non-input neurons ({name}, {mode}):")
        for k, row in enumerate(rows, 1):
            print(f"  {k:2d}. {row['cell_type']:<22s} {row['super_class']:<20s} {row['side']:<6s} "
                  f"{row['spikes']:3d} spikes ({row['rate_hz']} Hz)  {row['root_id']}")
        if name == "sugar":
            mn9 = conn.index_of([data.MN9])[0]
            n = int((spikes["i"] == mn9).sum())
            print(f"  Correctness check: MN9 fired {n} spikes in {float(spikes['duration_ms']):.0f} ms")
        path = raster(spikes, conn, ann, FIG_DIR / f"m1_raster_{name}.png", stimulus=name)
        print(f"  raster -> {path.relative_to(data.REPO_ROOT)}")


if __name__ == "__main__":
    main()
