"""Brain -> move: read 7 groups of descending neurons and pick a column.

    cd backend
    python -m brain.decoding build     # choose groups + measure baselines -> decoder_vpn_channels.json
    python -m brain.decoding eval      # 200 positions: legality, column use, mirror, tactics
    python -m brain.decoding first     # first moves on an empty board

Design (rationale in docs/BUILD_LOG.md, M3):

* Pool: descending neurons (the brain's output to the body) that respond to
  the board, i.e. fire on >= 10% of the M2 evaluation positions.
* 7 mirror-paired groups. Responsive DN cell types are split into 4 sets,
  balanced by mean activity. Set k < 3: its LEFT members vote for column k,
  its RIGHT members for column 6 - k. Set 3: both sides vote for column 3.
  Which set gets which column is arbitrary; mirror pairing is not.
* Each group's spike count is z-scored against its own mean / SD over 100
  reference positions, so no group wins just by being bigger.
* Column = argmax z over legal columns, ties broken by a seeded RNG.
  ``scores`` = sigmoid(z) for legal columns, 0 for full ones.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence

import numpy as np
import pandas as pd

from game.logic import COLS, FLY, get_legal_moves

from brain import data

HERE = Path(__file__).resolve().parent
DECODER_FILE = HERE / "decoder_vpn_channels.json"


def decoder_file(variant: str = "real") -> Path:
    """Same readout groups for every variant; baselines are measured per variant."""
    return DECODER_FILE if variant == "real" else HERE / f"decoder_vpn_channels_{variant}.json"
M2_COUNTS = HERE / "output" / "m2_counts_vpn-channels.npz"
RESPONSIVE_FRACTION = 0.10
SET_TARGET = (1.0, 1.0, 1.0, 0.5)  # set 3 counts both sides, so half the load per side


@dataclass
class Decoder:
    groups: List[np.ndarray]  # 7 arrays of simulation indices
    mu: np.ndarray  # (7,) baseline mean spikes per group
    sd: np.ndarray  # (7,) baseline SD per group
    meta: dict

    @property
    def neurons(self) -> np.ndarray:
        return np.concatenate(self.groups)

    def group_counts(self, counts: np.ndarray) -> np.ndarray:
        return np.array([counts[g].sum() for g in self.groups], dtype=float)

    def z(self, counts: np.ndarray) -> np.ndarray:
        return (self.group_counts(counts) - self.mu) / np.maximum(self.sd, 1e-9)

    def choose(self, counts: np.ndarray, legal: Sequence[int], rng: random.Random):
        """Return (column, scores, z) for spike ``counts`` over all neurons."""
        if not legal:
            raise ValueError("no legal moves")
        z = self.z(counts)
        best = max(z[c] for c in legal)
        column = rng.choice([c for c in legal if z[c] >= best - 1e-9])
        scores = [round(float(1 / (1 + np.exp(-z[c]))), 4) if c in legal else 0.0 for c in range(COLS)]
        return column, scores, z

    # --- persistence (root IDs, so the file survives index changes) ----------
    def save(self, path: Path, conn: data.Connectome) -> None:
        path.write_text(json.dumps({
            "groups_root_ids": [[int(conn.root_ids[i]) for i in g] for g in self.groups],
            "mu": self.mu.tolist(), "sd": self.sd.tolist(), "meta": self.meta,
        }, indent=1))

    @classmethod
    def load(cls, conn: data.Connectome, path: Path = DECODER_FILE) -> "Decoder":
        d = json.loads(path.read_text())
        groups = [conn.index_of(g) for g in d["groups_root_ids"]]
        return cls(groups, np.array(d["mu"]), np.array(d["sd"]), d["meta"])


def choose_groups(conn: data.Connectome, ref_counts: np.ndarray) -> tuple[List[np.ndarray], dict]:
    """Mirror-paired, activity-balanced DN groups from reference spike counts."""
    a = data.load_annotations().reindex(pd.Index(conn.root_ids))
    dn = (a.super_class == "descending").to_numpy()
    responsive = dn & ((ref_counts > 0).mean(axis=0) >= RESPONSIVE_FRACTION)
    mean = ref_counts.mean(axis=0)
    df = pd.DataFrame({"idx": np.flatnonzero(responsive),
                       "type": a.cell_type.fillna("untyped").to_numpy()[responsive],
                       "side": a.side.fillna("center").to_numpy()[responsive],
                       "mean": mean[responsive]})
    load = df.groupby("type")["mean"].sum().sort_values(ascending=False)
    sets, totals = {}, np.zeros(4)
    for t, l in load.items():  # greedy: heaviest type to the set furthest below its target
        k = int(np.argmin(totals / np.array(SET_TARGET)))
        sets[t] = k
        totals[k] += l
    df["set"] = df["type"].map(sets)
    groups: List[np.ndarray] = [np.array([], dtype=np.int64)] * COLS
    for k in range(3):
        s = df[df.set == k]
        groups[k] = s[s.side == "left"].idx.to_numpy()
        groups[COLS - 1 - k] = s[s.side == "right"].idx.to_numpy()
    groups[3] = df[df.set == 3].idx.to_numpy()
    # unpaired lateral members (left without right or vice versa) stay in their side's group;
    # 'center'-side DNs in sets 0-2 are dropped (no side to vote for)
    meta = {"pool": "descending neurons firing on >= 10% of M2 vpn-channels positions",
            "n_responsive": int(responsive.sum()),
            "set_of_type": {str(t): int(k) for t, k in sets.items()},
            "group_sizes": [int(len(g)) for g in groups]}
    return groups, meta


def cmd_build(args) -> None:
    from brain.policy import ConnectomePolicy
    from brain.encoding_eval import random_position

    conn = data.load_connectome()
    if args.variant == "real":
        ref = np.load(M2_COUNTS)["counts"].astype(float)
        groups, meta = choose_groups(conn, ref)
    else:  # keep the real readout groups; only re-measure baselines on this brain
        real = Decoder.load(conn, DECODER_FILE)
        groups, meta = real.groups, {k: v for k, v in real.meta.items() if not k.startswith("baseline")}
        meta["variant"] = args.variant
    print("group sizes", [len(g) for g in groups], flush=True)
    dec = Decoder(groups, np.zeros(COLS), np.ones(COLS), meta)
    pol = ConnectomePolicy(decoder=dec, variant=args.variant)
    rng = random.Random(2)  # baseline positions: not the M2 set (seed 1) or the M3 test set (seed 3)
    G, act = [], []
    t = time.perf_counter()
    for k in range(args.boards):
        res, counts = pol.simulate(random_position(rng), seed=20_000 + k)
        G.append(dec.group_counts(counts))
        act.append(res)
    G = np.array(G)
    dec.mu, dec.sd = G.mean(axis=0), G.std(axis=0, ddof=1)
    dec.meta.update({"baseline_positions": args.boards, "baseline_seed": 2,
                     "baseline_mu": dec.mu.round(2).tolist(), "baseline_sd": dec.sd.round(2).tolist()})
    dec.save(decoder_file(args.variant), conn)
    rates = [r.n_active for r in act]
    print(f"activity on this brain: {np.mean(rates):.0f} neurons active per decision (min {min(rates)}, max {max(rates)})")
    print(f"baselines from {args.boards} positions in {time.perf_counter() - t:.0f}s: "
          f"mu {dec.mu.round(1).tolist()} sd {dec.sd.round(1).tolist()} -> {decoder_file(args.variant).name}")


def main() -> None:
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    b = sp.add_parser("build")
    b.add_argument("--boards", type=int, default=100)
    b.add_argument("--variant", choices=["real", "shuffled"], default="real")
    e = sp.add_parser("eval")
    e.add_argument("--positions", type=int, default=200)
    sp.add_parser("first")
    args = ap.parse_args()
    if args.cmd == "build":
        cmd_build(args)
    else:
        from brain.decoding_eval import run_eval, run_first
        (run_eval if args.cmd == "eval" else run_first)(args)


if __name__ == "__main__":
    main()
