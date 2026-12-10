"""The fly's move comes from a whole-brain spiking simulation of the FlyWire connectome.

Implements the :class:`~models.base.FlyModel` seam. Heavy imports
(Brian2, the 15M-connection graph) happen on the first ``predict`` call, which
takes a few seconds; later calls take ~0.6 s. Requires
``requirements-brain.txt`` and the data described in ``docs/BUILD_LOG.md``.
"""

from __future__ import annotations

import threading
from typing import Optional, Sequence

from game.logic import COLS, FLY, get_legal_moves
from models.base import ActivityTrace, PolicyOutput

MODEL_NAME = "connectome-flywire-v783"
SHUFFLED_NAME = "connectome-shuffled-flywire-v783"
TRAINED_NAME = "connectome-trained-flywire-v783"
SHUFFLED_NOTES = (
    "CONTROL: same simulation, encoder and readout as connectome-flywire-v783, but the brain's "
    "15.1M connections are randomly rewired (degree-preserving shuffle, seed 783: every neuron keeps "
    "its number of inputs and outputs and each connection keeps its synapse count and sign; only 0.6% "
    "of real connections survive by chance). Readout baselines re-measured on this brain. Fixed "
    "weights, no training. The fly's body animation is authored, not driven by these neurons."
)
NOTES = (
    "FlyWire v783 whole-brain leaky integrate-and-fire model (138,639 neurons, 15.1M connections; "
    "Shiu et al. 2024 parameters), fixed weights, no training. Input: the board drives LC/LPLC visual "
    "projection neurons in a retinotopic 6x7 grid per eye (empty / own / opponent each drive a different "
    "family of cell types) at 150 Hz for 150 ms. Readout: argmax over 7 mirror-paired groups of descending "
    "neurons, z-scored against 100 reference positions; full columns excluded. Activity numbers are counts "
    "from this simulation. The fly's body animation is authored, not driven by these neurons."
)

TRAINED_NOTES = (
    "FlyWire v783 whole-brain leaky integrate-and-fire model, same simulation, encoder and readout as "
    "connectome-flywire-v783, after M6 training: the strengths of the existing synapses onto the 270 "
    "readout descending neurons (140,413 connections; sign kept, nothing added or removed) were adjusted "
    "by a reward-modulated three-factor rule (pre x post coincidence x game outcome) over {games} games "
    "against {opponent} play. The other ~14.95M connections are unchanged. This is learning at the "
    "brain's output synapses, not in a known fly learning centre. Result (100-game tests, M6): vs random "
    "play 70 -> 76 wins (not significant); better moving first (35 -> 44 of 50) than second (35 -> 32); "
    "still 0/100 vs the heuristic bot; blocks less often than before training. It sharpened a habit, it "
    "did not learn tactics. The fly's body animation is authored, not driven by these neurons."
)


class ConnectomeFlyModel:
    name = MODEL_NAME

    def __init__(self, policy=None, variant: str = "real", trained: bool = False) -> None:
        self.variant = variant
        self.trained = trained
        if trained:
            self.name, self._notes = TRAINED_NAME, TRAINED_NOTES
        else:
            self.name = MODEL_NAME if variant == "real" else SHUFFLED_NAME
            self._notes = NOTES if variant == "real" else SHUFFLED_NOTES
        self._policy = policy
        self._atlas = None
        self._init_lock = threading.Lock()

    @property
    def policy(self):
        if self._policy is None:
            with self._init_lock:
                if self._policy is None:
                    from brain.atlas import AtlasMap
                    from brain.policy import ConnectomePolicy
                    pol = ConnectomePolicy(variant=self.variant, trained=self.trained)
                    if pol.trained_meta:
                        m = pol.trained_meta
                        self._notes = TRAINED_NOTES.format(games=m["games"], opponent=m["opponent"])
                    self._atlas = AtlasMap(pol.conn)
                    self._policy = pol
        return self._policy

    @staticmethod
    def prepare_main_thread() -> None:
        """Import Brian2 on the main thread. Its import installs a SIGINT handler,
        which Python only allows there; FastAPI runs requests (and our warm-up)
        in worker threads, where a first import would crash."""
        import brian2  # noqa: F401

    def warm_up(self) -> None:
        """Build the brain now (a few seconds) instead of on the first move."""
        _ = self.policy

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
        brain = None
        if self._atlas is not None:
            pol = self.policy
            driven = pol.encoder.driven(board, player)
            brain = self._atlas.activity(d.result.spike_i, d.result.spike_t_ms, driven,
                                         d.result.duration_ms)
        return PolicyOutput(column=int(d.column), scores=scores[:COLS], activity=activity,
                            model=self.name, notes=self._notes, brain_activity=brain)
