"""M3 evaluation of the full board -> brain -> move loop.

    python -m brain.decoding eval     # 200 positions + tactics + figure
    python -m brain.decoding first    # first moves on an empty board (quick, for filming)

Every rate is reported next to what a uniformly random legal move would score.
"""

from __future__ import annotations

import json
import random
import time
from collections import Counter

import numpy as np

from game.logic import COLS, FLY, HUMAN, check_winner, create_board, drop_piece, get_legal_moves

from brain import data
from brain.encoding import mirror
from brain.encoding_eval import random_position
from brain.policy import ConnectomePolicy

RESULTS = data.REPO_ROOT / "docs" / "results"
FIGS = data.REPO_ROOT / "docs" / "figures"


def wins_for(board, player):
    return [c for c in get_legal_moves(board) if check_winner(drop_piece(board, c, player)) == player]


def tactical_positions(rng, n, kind):
    """Positions (fly to move) where the fly can win now ('win'), or must block ('block')."""
    out = []
    while len(out) < n:
        b = random_position(rng)
        win, block = wins_for(b, FLY), wins_for(b, HUMAN)
        if kind == "win" and win:
            out.append((b, win))
        elif kind == "block" and block and not win:
            out.append((b, block))
    return out


def first_moves(pol, n=10):
    empty = create_board()
    by_seed = [pol.decide(empty, seed=s).column for s in range(n)]
    default = pol.decide(empty).column  # the app's deterministic seed
    # a game: fly (second player) vs random human, first n fly moves
    rng, b, game = random.Random(0), create_board(), []
    while len(game) < n and get_legal_moves(b) and check_winner(b) is None:
        b = drop_piece(b, rng.choice(get_legal_moves(b)), HUMAN)
        if check_winner(b) is not None or not get_legal_moves(b):
            break
        d = pol.decide(b)
        game.append(d.column)
        b = drop_piece(b, d.column, FLY)
    return {"empty_board_default_seed": default, "empty_board_seeds_0_9": by_seed,
            "game_vs_random_first_fly_moves": game}


def run_eval(args):
    t0 = time.perf_counter()
    pol = ConnectomePolicy()
    print(f"policy ready in {time.perf_counter() - t0:.1f}s", flush=True)
    rng = random.Random(3)  # test positions: not used for groups (seed 1) or baselines (seed 2)
    boards = [random_position(rng) for _ in range(args.positions)]

    cols, illegal, walls, chance_same, agree, mir, chance_mir = [], 0, [], [], [], [], []
    zs = []
    for k, b in enumerate(boards):
        t = time.perf_counter()
        d = pol.decide(b)
        walls.append(time.perf_counter() - t)
        legal = get_legal_moves(b)
        illegal += d.column not in legal
        cols.append(d.column); zs.append(d.z)
        if k < 50:  # consistency: same board, another seed
            agree.append(pol.decide(b, seed=777_000 + k).column == d.column)
            chance_same.append(1 / len(legal))
            m = pol.decide(mirror(b))  # mirror: mirrored board -> mirrored move?
            mir.append(m.column == COLS - 1 - d.column)
            chance_mir.append(1 / len(legal))
        if (k + 1) % 50 == 0:
            print(f"  {k + 1} positions, {illegal} illegal", flush=True)

    tac = {}
    for kind in ("win", "block"):
        hits, chance = [], []
        for b, good in tactical_positions(random.Random(4 if kind == "win" else 5), 50, kind):
            hits.append(pol.decide(b).column in good)
            chance.append(len(good) / len(get_legal_moves(b)))
        tac[kind] = {"rate": float(np.mean(hits)), "chance": float(np.mean(chance)), "n": len(hits)}

    hist = Counter(cols)
    legal_counts = Counter(c for b in boards for c in get_legal_moves(b))
    out = {
        "positions": args.positions,
        "illegal_moves": illegal,
        "column_counts": [hist.get(c, 0) for c in range(COLS)],
        "column_counts_random_expected": [round(sum(1 / len(get_legal_moves(b)) for b in boards
                                                    if c in get_legal_moves(b)), 1) for c in range(COLS)],
        "mean_z_by_column": np.mean(zs, axis=0).round(3).tolist(),
        "consistency_other_seed": {"rate": float(np.mean(agree)), "chance": float(np.mean(chance_same)), "n": len(agree)},
        "mirror_equivariance": {"rate": float(np.mean(mir)), "chance": float(np.mean(chance_mir)), "n": len(mir)},
        "take_win": tac["win"], "block_loss": tac["block"],
        "wall_s_per_decision": {"mean": float(np.mean(walls)), "max": float(np.max(walls))},
        "first_moves": first_moves(pol),
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "m3_decoding_eval.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=1))
    from brain.plots import m3_summary
    print("figure ->", m3_summary(out, FIGS / "m3_moves.png").relative_to(data.REPO_ROOT))


def run_first(args):
    pol = ConnectomePolicy()
    print(json.dumps(first_moves(pol), indent=1))
