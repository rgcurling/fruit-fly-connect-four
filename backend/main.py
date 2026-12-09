"""FastAPI surface for the fly opponent.

Deliberately thin: the routes validate input, delegate to the game rules and
the current fly model, and shape the response. All game intelligence lives in
``game/`` and ``models/``.
"""

from __future__ import annotations

import logging
import os
import threading
from contextlib import asynccontextmanager
from typing import Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from game.logic import (
    COLS,
    ROWS,
    check_winner,
    create_board,
    get_legal_moves,
    is_draw,
    validate_board,
)
from models.placeholder import get_fly_model

API_VERSION = "0.2.0"

log = logging.getLogger("fly")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Choose the model at startup (fails fast on a bad FLY_MODEL) and warm the
    connectome model in the background so the first move is not slow."""
    model = get_fly_model()
    prepare = getattr(model, "prepare_main_thread", None)
    if prepare is not None:
        prepare()
    warm = getattr(model, "warm_up", None)
    if warm is not None:
        threading.Thread(target=warm, name="fly-warm-up", daemon=True).start()
        log.info("warming up %s in the background", getattr(model, "name", model))
    yield


app = FastAPI(
    lifespan=lifespan,
    title="Connect Four vs. a Fruit Fly",
    version=API_VERSION,
    description=(
        "Move selection for the fruit-fly opponent. FLY_MODEL picks the policy: "
        "'placeholder' (hand-written heuristic, synthetic telemetry; the default) or "
        "'connectome' (whole-brain spiking simulation of the FlyWire v783 connectome)."
    ),
)

# The frontend dev server runs on a different origin.
_default_origins = "http://localhost:3000,http://127.0.0.1:3000"
_origins = [
    o.strip() for o in os.getenv("CORS_ORIGINS", _default_origins).split(",") if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


# --- Schemas -----------------------------------------------------------------


class Activity(BaseModel):
    """Telemetry for one fly "thought". Synthetic for the placeholder model,
    counted from the simulation for the connectome model (see ``model``)."""

    neurons_fired: int = Field(..., ge=0, examples=[2418])
    spikes: int = Field(..., ge=0, examples=[9821])
    motor_spikes: int = Field(..., ge=0, examples=[412])
    sim_time_ms: int = Field(..., ge=0, examples=[184])


class BrainActivity(BaseModel):
    """Which displayed neurons fired, for the brain panel (connectome models only).

    Indices refer to the static atlas served by the frontend
    (``/brain/atlas.json``, id given in ``atlas``): 10,000 of the 138,639 neurons.
    """

    atlas: str
    sim_time_ms: float
    neurons: List[int] = Field(..., description="Atlas indices of neurons that spiked.")
    spike_counts: List[int]
    first_spike_ms: List[float]
    last_spike_ms: List[float]
    driven: List[int] = Field(..., description="Atlas indices the board stimulated.")


class MoveRequest(BaseModel):
    board: List[List[int]] = Field(
        ...,
        description=f"{ROWS}x{COLS} grid. 0 empty, 1 human, -1 fly. Row 0 is the top.",
    )


class MoveResponse(BaseModel):
    column: int = Field(..., ge=0, lt=COLS)
    scores: List[float] = Field(
        ..., description="Per-column confidence in [0,1]; full columns report 0."
    )
    activity: Activity
    model: str = Field(..., description="Identifier of the policy that moved.")
    notes: str = Field(..., description="Human-readable caveat about the policy.")
    brain_activity: Optional[BrainActivity] = Field(
        None, description="Per-neuron spike summary; null for the placeholder model.")


class BoardState(BaseModel):
    board: List[List[int]]
    legal_moves: List[int]
    winner: int | None = Field(None, description="1 human, -1 fly, null for none.")
    is_draw: bool


class Health(BaseModel):
    status: str
    version: str
    model: str
    rows: int
    cols: int


# --- Routes ------------------------------------------------------------------


@app.get("/", include_in_schema=False)
def root() -> Dict[str, str]:
    return {
        "name": "Connect Four vs. a Fruit Fly",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health", response_model=Health)
def health() -> Health:
    """Liveness probe, also reports which policy is loaded."""
    model = get_fly_model()
    return Health(
        status="ok",
        version=API_VERSION,
        model=getattr(model, "name", type(model).__name__),
        rows=ROWS,
        cols=COLS,
    )


@app.post("/new-game", response_model=BoardState)
def new_game() -> BoardState:
    """Return a fresh empty board. The human moves first."""
    board = create_board()
    return BoardState(
        board=board, legal_moves=get_legal_moves(board), winner=None, is_draw=False
    )


@app.post("/move", response_model=MoveResponse)
def move(request: MoveRequest) -> MoveResponse:
    """Choose the fly's next move for the supplied position."""
    try:
        board = validate_board(request.board)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if check_winner(board) is not None:
        raise HTTPException(status_code=409, detail="game is already won")
    if is_draw(board):
        raise HTTPException(status_code=409, detail="game is already drawn")
    if not get_legal_moves(board):
        raise HTTPException(status_code=409, detail="board is full")

    result = get_fly_model().predict(board)
    return MoveResponse(
        column=result.column,
        scores=result.scores,
        activity=Activity(**result.activity.to_dict()),
        model=result.model,
        notes=result.notes,
        brain_activity=result.brain_activity,
    )
