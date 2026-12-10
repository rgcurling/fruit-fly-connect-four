"""The whole loop: board -> encoder -> 150 ms whole-brain simulation -> decoder -> column."""

from __future__ import annotations

import os
import random
import threading
from pathlib import Path
from dataclasses import dataclass
from typing import List, Optional, Sequence

import numpy as np

from game.logic import FLY, get_legal_moves

from brain import data, encoding
from brain.sim import BrainSim, SimResult

VARIANTS = ("real", "shuffled")  # shuffled = degree-preserving shuffle (brain/shuffle.py)
ENCODER = "vpn-channels"
RATE_HZ = 150.0
DURATION_MS = 150.0
INPUT_REFRACTORY_MS = 2.2


def board_seed(board: Sequence[Sequence[int]], salt: int = 0) -> int:
    """Stable seed from the position: the same board always gets the same run."""
    flat = "".join(str(int(v) + 1) for row in board for v in row)
    return (int(flat, 3) + salt) % (2**31 - 1)


@dataclass
class Decision:
    column: int
    scores: List[float]
    z: np.ndarray
    result: SimResult
    counts: np.ndarray
    motor_spikes: int  # spikes in the 7 readout groups


class ConnectomePolicy:
    """Builds the brain once (~3 s) and decides moves (~0.6 s each). Thread-safe."""

    def __init__(self, decoder=None, connectome: Optional[data.Connectome] = None,
                 encoder_name: str = ENCODER, rate_hz: float = RATE_HZ,
                 variant: str = "real", trained: bool = False) -> None:
        from brain.decoding import Decoder, decoder_file

        if variant not in VARIANTS:
            raise ValueError(f"variant must be one of {VARIANTS}")
        self.variant = variant
        real = data.load_connectome()
        if connectome is None:
            if variant == "shuffled":
                from brain.shuffle import load_shuffled
                connectome = load_shuffled()
            else:
                connectome = real
        self.conn = connectome
        # Same input and readout neurons for every variant: they are chosen on
        # (and the retinotopy is derived from) the real wiring, so the shuffled
        # control differs only in the connections in between.
        self.encoder = encoding.build(encoder_name, real, rate_hz)
        self.decoder = decoder or Decoder.load(self.conn, decoder_file(variant))
        self.sim = BrainSim(self.conn.n_neurons, self.conn.pre, self.conn.post, self.conn.weight,
                            input_idx=self.encoder.pool, duration_ms=DURATION_MS, mode="runtime",
                            seed=0, input_refractory_ms=INPUT_REFRACTORY_MS)
        self._lock = threading.Lock()
        self.trained_meta: Optional[dict] = None
        if trained:  # M6: reapply the learned strengths of the synapses onto the readout
            from brain.plasticity import Plasticity, weights_file
            plastic = Plasticity(self.conn, self.decoder)
            # FLY_TRAINED_WEIGHTS: serve another saved brain (e.g. a training snapshot, for filming)
            path = os.getenv("FLY_TRAINED_WEIGHTS") or weights_file(variant)
            self.trained_meta = plastic.load(Path(path))
            self.sim.set_weights(plastic.idx, plastic.weights())

    def simulate(self, board, player: int = FLY, seed: Optional[int] = None):
        with self._lock:
            res = self.sim.run(self.encoder.rates(board, player),
                               seed=board_seed(board) if seed is None else seed)
        return res, res.counts(self.conn.n_neurons)

    def decide(self, board, player: int = FLY, seed: Optional[int] = None) -> Decision:
        seed = board_seed(board) if seed is None else seed
        res, counts = self.simulate(board, player, seed)
        column, scores, z = self.decoder.choose(counts, get_legal_moves(board), random.Random(seed))
        motor = int(counts[self.decoder.neurons].sum())
        return Decision(column, scores, z, res, counts, motor)
