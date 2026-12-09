"""The fly's move comes from a whole-brain spiking simulation of the FlyWire connectome.

Implements the :class:`~models.placeholder.FlyModel` seam. Heavy imports
(Brian2, the 15M-connection graph) happen on the first ``predict`` call, which
takes a few seconds; later calls take ~0.6 s. Requires
``requirements-brain.txt`` and the data described in ``docs/BUILD_LOG.md``.
"""

from __future__ import annotations

import threading
from typing import Optional, Sequence

from game.logic import COLS, FLY, get_legal_moves
from models.placeholder import ActivityTrace, PolicyOutput

MODEL_NAME = "connectome-flywire-v783"
NOTES = (
    "FlyWire v783 whole-brain leaky integrate-and-fire model (138,639 neurons, 15.1M connections; "
    "Shiu et al. 2024 parameters), fixed weights, no training. Input: the board drives LC/LPLC visual "
    "projection neurons in a retinotopic 6x7 grid per eye (empty / own / opponent each drive a different "
    "family of cell types) at 150 Hz for 150 ms. Readout: argmax over 7 mirror-paired groups of descending "
    "neurons, z-scored against 100 reference positions; full columns excluded. Activity numbers are counts "
    "from this simulation. The fly's body animation is authored, not driven by these neurons."
)


class ConnectomeFlyModel:
    name = MODEL_NAME

    def __init__(self, policy=None) -> None:
        self._policy = policy
        self._init_lock = threading.Lock()

    @property
    def policy(self):
        if self._policy is None:
            with self._init_lock:
                if self._policy is None:
                    from brain.policy import ConnectomePolicy
                    self._policy = ConnectomePolicy()
        return self._policy

    def predict(self, board: Sequence[Sequence[int]], player: int = FLY,
                seed: Optional[int] = None) -> PolicyOutput:
        if not get_legal_moves(board):
            raise ValueError("board is full; no move to make")
        d = self.policy.decide(board, player, seed)
        activity = ActivityTrace(
            neurons_fired=d.result.n_active,
            spikes=d.result.n_spikes,
            motor_spikes=d.motor_spikes,
            sim_time_ms=int(round(d.result.duration_ms)),
        )
        scores = list(d.scores) + [0.0] * (COLS - len(d.scores))
        return PolicyOutput(column=int(d.column), scores=scores[:COLS], activity=activity,
                            model=self.name, notes=NOTES)
