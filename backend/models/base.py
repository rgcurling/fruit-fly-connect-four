"""What every fly model returns, and the one method the API calls.

Everything upstream (the API, and therefore the frontend) talks to
:class:`FlyModel`. Swapping what decides the fly's move means writing one class
with ``predict`` and registering it in :mod:`models.registry`; no route handler
or frontend code changes.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Protocol, Sequence, runtime_checkable

from game.logic import FLY


@dataclass(frozen=True)
class ActivityTrace:
    """Summary telemetry for one "simulation" of the fly brain.

    A real connectome run will populate exactly these fields from the spiking
    simulation, which is why the schema is fixed now.
    """

    neurons_fired: int
    spikes: int
    motor_spikes: int
    sim_time_ms: int

    def to_dict(self) -> Dict[str, int]:
        return asdict(self)


@dataclass(frozen=True)
class PolicyOutput:
    """What any fly model returns for a board position."""

    column: int
    scores: List[float]
    activity: ActivityTrace
    model: str = "placeholder-heuristic"
    notes: str = field(
        default=(
            "Placeholder heuristic policy. Activity telemetry is synthetic and "
            "does not come from a connectome simulation."
        )
    )
    #: Optional per-neuron spike summary for the brain panel (connectome models
    #: only; see ``brain.atlas.AtlasMap.activity``). ``None`` for the placeholder.
    brain_activity: Optional[Dict[str, Any]] = None


@runtime_checkable
class FlyModel(Protocol):
    """The contract the API depends on.

    A model only has to implement this one method::

        def predict(self, board, player=FLY) -> PolicyOutput: ...
    """

    def predict(
        self, board: Sequence[Sequence[int]], player: int = FLY
    ) -> PolicyOutput: ...
