"""The display atlas: 10,000 real FlyWire neurons for the frontend's brain panel.

    cd backend && python -m brain.atlas      # writes both files below

* ``frontend/public/brain/atlas.json``: positions (front view, real FlyWire
  coordinates, quantised 0..1000), region, readout column per neuron.
* ``backend/brain/atlas_v783_10k.json``: the root IDs in the same order, so the
  backend can report spikes as atlas indices.

Which 10,000 (of 138,639): every descending neuron the decoder reads, a
sample of the board-input neurons (LC/LPLC), the neurons that typically fire
during play (>= 10% of M2 positions), and a region-proportional random fill.
So the panel shows the neurons that matter plus a fair picture of the rest.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from brain import data

ATLAS_ID = "flywire-v783-10k-v1"
N_ATLAS = 10_000
N_INPUT_SAMPLE = 1_500
SEED = 783
FRONTEND_FILE = data.REPO_ROOT / "frontend" / "public" / "brain" / "atlas.json"
BACKEND_FILE = Path(__file__).resolve().parent / "atlas_v783_10k.json"

REGIONS = ["optic", "central", "other", "motor"]  # index = region code


def region_codes(a: pd.DataFrame) -> np.ndarray:
    sc = a.super_class.fillna("").to_numpy()
    cc = a.cell_class.fillna("").to_numpy()
    code = np.full(len(a), 2)  # other: non-visual sensory, ascending, endocrine, unknown
    code[np.isin(sc, ["optic", "visual_projection", "visual_centrifugal"]) | ((sc == "sensory") & (cc == "visual"))] = 0
    code[sc == "central"] = 1
    code[np.isin(sc, ["descending", "motor"])] = 3
    return code


def build() -> dict:
    from brain.decoding import Decoder
    from brain import encoding

    conn = data.load_connectome()
    a = data.load_annotations().reindex(pd.Index(conn.root_ids))
    pos = data.load_positions().reindex(conn.root_ids)
    ok = pos.pos_x.notna().to_numpy()
    region = region_codes(a)
    rng = np.random.default_rng(SEED)

    dec = Decoder.load(conn)
    readout = np.full(conn.n_neurons, -1)
    for col, g in enumerate(dec.groups):
        readout[g] = col

    pool = encoding.build("vpn-channels", conn).pool
    m2 = np.load(Path(__file__).resolve().parent / "output" / "m2_counts_vpn-channels.npz")["counts"]
    typical = np.flatnonzero(((m2 > 0).mean(axis=0) >= 0.10) & ok)

    chosen = set(int(i) for i in np.flatnonzero(readout >= 0))
    chosen |= set(int(i) for i in rng.choice(pool[ok[pool]], N_INPUT_SAMPLE, replace=False))
    chosen |= set(int(i) for i in typical)
    n_core = len(chosen)
    rest = np.array([i for i in np.flatnonzero(ok) if i not in chosen])
    need = N_ATLAS - len(chosen)
    if need < 0:
        raise RuntimeError(f"core selection {len(chosen)} exceeds atlas size {N_ATLAS}")
    # region-proportional fill so the picture's anatomy stays honest
    share = np.bincount(region[rest], minlength=4) / len(rest)
    for r in range(4):
        cand = rest[region[rest] == r]
        k = min(len(cand), int(round(need * share[r])))
        chosen |= set(int(i) for i in rng.choice(cand, k, replace=False))
    leftover = np.array([i for i in rest if i not in chosen])
    if len(chosen) < N_ATLAS:
        chosen |= set(int(i) for i in rng.choice(leftover, N_ATLAS - len(chosen), replace=False))
    idx = np.array(sorted(chosen))[:N_ATLAS]

    x = pos.pos_x.to_numpy()[idx] * data.VOXEL_NM[0]
    y = pos.pos_y.to_numpy()[idx] * data.VOXEL_NM[1]
    span = max(np.ptp(x), np.ptp(y))
    q = lambda v: np.round((v - v.min()) / span * 1000).astype(int).tolist()
    frontend = {
        "id": ATLAS_ID,
        "source": "FlyWire v783 (Dorkenwald et al. 2024; annotations Schlegel et al. 2024); "
                  "front view of each neuron's representative point",
        "n_total": conn.n_neurons,
        "regions": REGIONS,
        "aspect": float(np.ptp(x) / np.ptp(y)),
        "x": q(x), "y": q(y),
        "region": region[idx].tolist(),
        "readout": readout[idx].tolist(),
    }
    FRONTEND_FILE.parent.mkdir(parents=True, exist_ok=True)
    FRONTEND_FILE.write_text(json.dumps(frontend, separators=(",", ":")))
    BACKEND_FILE.write_text(json.dumps({"id": ATLAS_ID, "root_ids": [int(conn.root_ids[i]) for i in idx]}))
    stats = {"core": n_core, "readout": int((readout[idx] >= 0).sum()),
             "inputs": int(np.isin(idx, pool).sum()), "typical": len(typical),
             "by_region": dict(zip(REGIONS, np.bincount(region[idx], minlength=4).tolist())),
             "frontend_kb": round(FRONTEND_FILE.stat().st_size / 1024)}
    return stats


class AtlasMap:
    """Simulation index -> atlas index (-1 if not in the atlas)."""

    def __init__(self, conn: data.Connectome, path: Path = BACKEND_FILE) -> None:
        d = json.loads(path.read_text())
        self.id = d["id"]
        self.of = np.full(conn.n_neurons, -1, dtype=np.int64)
        sim_idx = pd.Index(conn.root_ids).get_indexer(d["root_ids"])
        keep = sim_idx >= 0
        self.of[sim_idx[keep]] = np.flatnonzero(keep)

    def activity(self, spike_i: np.ndarray, spike_t: np.ndarray, driven: np.ndarray,
                 sim_time_ms: float) -> dict:
        """Per atlas neuron that fired: spike count, first and last spike time."""
        a = self.of[spike_i]
        m = a >= 0
        a, t = a[m], spike_t[m]
        if len(a):
            order = np.lexsort((t, a))
            a, t = a[order], t[order]
            neurons, start, counts = np.unique(a, return_index=True, return_counts=True)
            first, last = t[start], t[start + counts - 1]
        else:
            neurons = counts = first = last = np.array([], dtype=int)
        drv = self.of[driven]
        return {
            "atlas": self.id,
            "sim_time_ms": float(sim_time_ms),
            "neurons": neurons.astype(int).tolist(),
            "spike_counts": counts.astype(int).tolist(),
            "first_spike_ms": np.round(first, 1).tolist(),
            "last_spike_ms": np.round(last, 1).tolist(),
            "driven": sorted(int(x) for x in drv[drv >= 0]),
        }


if __name__ == "__main__":
    print(build())
