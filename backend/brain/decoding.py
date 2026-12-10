"""Brain -> move: read 7 groups of descending neurons and pick a column.

Groups and baselines are built by ``python -m brain.experiments.decoding_eval build``.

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

import json
import random
from dataclasses import dataclass
from pathlib import Path
from typing import List, Sequence

import numpy as np

from game.logic import COLS

from brain import data

DECODER_FILE = data.ASSETS_DIR / "decoder_vpn_channels.json"


def decoder_file(variant: str = "real") -> Path:
    """Same readout groups for every variant; baselines are measured per variant."""
    return DECODER_FILE if variant == "real" else data.ASSETS_DIR / f"decoder_vpn_channels_{variant}.json"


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
