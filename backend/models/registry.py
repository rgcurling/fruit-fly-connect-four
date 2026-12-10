"""``FLY_MODEL`` env var -> the process-wide fly model.

    placeholder           heuristic bot, synthetic activity (default)
    connectome            FlyWire whole-brain simulation, fixed weights
    connectome-shuffled   same, with randomly rewired connections (control)
    connectome-trained    FlyWire brain after M6 reward learning
"""

from __future__ import annotations

import os
from typing import Optional

from models.base import FlyModel
from models.placeholder import PlaceholderFlyModel

_MODEL: Optional[FlyModel] = None

#: FLY_MODEL values and what they select. The default stays the placeholder.
FLY_MODELS = ("placeholder", "connectome", "connectome-shuffled", "connectome-trained")


def selected_model_name() -> str:
    name = os.getenv("FLY_MODEL", "placeholder").strip().lower() or "placeholder"
    if name not in FLY_MODELS:
        raise ValueError(f"FLY_MODEL={name!r}; expected one of {', '.join(FLY_MODELS)}")
    return name


def build_fly_model(name: str) -> FlyModel:
    if name == "placeholder":
        return PlaceholderFlyModel()
    if name in ("connectome", "connectome-shuffled", "connectome-trained"):
        from models.connectome import ConnectomeFlyModel  # heavy deps only when asked for
        return ConnectomeFlyModel(variant="shuffled" if name == "connectome-shuffled" else "real",
                                  trained=name == "connectome-trained")
    raise ValueError(name)


def get_fly_model() -> FlyModel:
    """Return the process-wide fly model, chosen by the ``FLY_MODEL`` env var."""
    global _MODEL
    if _MODEL is None:
        _MODEL = build_fly_model(selected_model_name())
    return _MODEL
