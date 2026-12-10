"""Fly "models": whatever decides the fly's move.

    base.py         PolicyOutput / ActivityTrace / the FlyModel protocol
    placeholder.py  heuristic bot with synthetic activity
    connectome.py   whole-brain FlyWire simulation (needs requirements-brain.txt)
    registry.py     FLY_MODEL env var -> model
"""

from .base import ActivityTrace, FlyModel, PolicyOutput
from .placeholder import PlaceholderFlyModel
from .registry import FLY_MODELS, get_fly_model

__all__ = ["ActivityTrace", "FlyModel", "PlaceholderFlyModel", "PolicyOutput", "FLY_MODELS", "get_fly_model"]
