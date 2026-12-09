"""M5: how well does the fly brain play, and does the real wiring matter?

    cd backend
    python -m brain.tournament run connectome-vs-random      # one match-up, 100 games
    python -m brain.tournament report                         # table + figure from saved runs

Each match-up is 100 games: the subject moves first in games 0-49 and second in
50-99. Every game has its own seed, so games differ even between (nearly)
deterministic players: the brain's simulation seed is the board's hash salted
with the game number; random and heuristic opponents get per-game RNGs.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from math import comb, sqrt
from pathlib import Path

from game.bot import choose_move as heuristic_move
from game.logic import HUMAN, FLY, check_winner, drop_piece, create_board, get_legal_moves, board_is_full

from brain import data

RESULTS = data.REPO_ROOT / "docs" / "results"
FIGS = data.REPO_ROOT / "docs" / "figures"

MATCHUPS = {  # name: (subject, opponent)
    "connectome-vs-random": ("connectome", "random"),
    "connectome-vs-heuristic": ("connectome", "heuristic"),
    "shuffled-vs-random": ("shuffled", "random"),
    "random-vs-random": ("random", "random"),
    "heuristic-vs-random": ("heuristic", "random"),
    # Control for the fly's column habit: picks columns with the real fly's own
    # tournament frequencies (from connectome-vs-random), never looking at the board.
    "habit-vs-random": ("habit", "random"),
}


def column_habit(name: str = "connectome-vs-random") -> list[float]:
    """Relative frequency of each column among the subject's moves in a saved match-up."""
    res = json.loads((RESULTS / f"m5_{name}.json").read_text())
    counts = [0] * 7
    for r in res["records"]:
        own = r["moves"][0::2] if r["subject_first"] else r["moves"][1::2]
        for c in own:
            counts[c] += 1
    total = sum(counts)
    return [c / total for c in counts]


def make_player(kind: str):
    """Return f(board, player, game_id) -> column."""
    if kind == "random":
        # str seeds are hashed deterministically by random.Random (unlike hash(), which is salted per process)
        return lambda b, p, g: random.Random(f"{g}|{p}|{b}").choice(get_legal_moves(b))
    if kind == "heuristic":
        return lambda b, p, g: heuristic_move(b, p, rng=random.Random(g * 31 + (p > 0)))
    if kind == "habit":
        w = column_habit()
        def habit(b, p, g):
            legal = get_legal_moves(b)
            return random.Random(f"habit|{g}|{p}|{b}").choices(legal, weights=[w[c] for c in legal])[0]
        return habit
    if kind in ("connectome", "shuffled"):
        from brain.policy import ConnectomePolicy, board_seed
        pol = ConnectomePolicy(variant="real" if kind == "connectome" else "shuffled")
        return lambda b, p, g: pol.decide(b, p, seed=board_seed(b, salt=7919 * (g + 1))).column
    raise ValueError(kind)


def play_game(first, second, game_id: int):
    """Returns ('first' | 'second' | 'draw', moves)."""
    board, moves = create_board(), []
    players = {HUMAN: first, FLY: second}  # HUMAN (1) always moves first
    turn = HUMAN
    while True:
        col = players[turn](board, turn, game_id)
        if col not in get_legal_moves(board):
            raise RuntimeError(f"illegal move {col} in game {game_id}")
        board = drop_piece(board, col, turn)
        moves.append(col)
        w = check_winner(board)
        if w is not None:
            return ("first" if w == HUMAN else "second"), moves
        if board_is_full(board):
            return "draw", moves
        turn = -turn


def run(name: str, games: int) -> dict:
    subject_kind, opponent_kind = MATCHUPS[name]
    t0 = time.perf_counter()
    subject = make_player(subject_kind)
    opponent = subject if opponent_kind == subject_kind and subject_kind == "random" else make_player(opponent_kind)
    setup_s = time.perf_counter() - t0
    records = []
    for g in range(games):
        subject_first = g < games // 2
        result, moves = (play_game(subject, opponent, g) if subject_first else play_game(opponent, subject, g))
        if result == "draw":
            outcome = "draw"
        else:
            outcome = "win" if (result == "first") == subject_first else "loss"
        records.append({"game": g, "subject_first": subject_first, "outcome": outcome,
                        "length": len(moves), "moves": moves})
        if (g + 1) % 10 == 0:
            w = sum(r["outcome"] == "win" for r in records)
            print(f"[{name}] {g + 1}/{games} games, subject wins {w} "
                  f"({time.perf_counter() - t0:.0f}s)", flush=True)
    out = {"matchup": name, "subject": subject_kind, "opponent": opponent_kind, "games": games,
           "setup_s": setup_s, "wall_s": time.perf_counter() - t0, "records": records}
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"m5_{name}.json").write_text(json.dumps(out))
    return out


def wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def fisher_two_sided(a: int, b: int, c: int, d: int) -> float:
    """Exact test on the 2x2 table [[a, b], [c, d]]."""
    n1, n2, k = a + b, c + d, a + c
    pmf = lambda x: comb(n1, x) * comb(n2, k - x) / comb(n1 + n2, k)
    lo, hi = max(0, k - n2), min(k, n1)
    p0 = pmf(a)
    return min(1.0, sum(pmf(x) for x in range(lo, hi + 1) if pmf(x) <= p0 * (1 + 1e-9)))


def win_lines(rec) -> dict:
    """How the subject's wins were made: vertical / horizontal / diagonal."""
    from game.logic import winning_line
    kinds = {"vertical": 0, "horizontal": 0, "diagonal": 0}
    for r in rec:
        if r["outcome"] != "win":
            continue
        b, p = create_board(), HUMAN
        for c in r["moves"]:
            b = drop_piece(b, c, p)
            p = -p
        (r0, c0), (r1, c1) = winning_line(b)[:2]
        kinds["vertical" if c0 == c1 else "horizontal" if r0 == r1 else "diagonal"] += 1
    return kinds


def summarize(res: dict) -> dict:
    rec = res["records"]
    n = len(rec)
    out = {"matchup": res["matchup"], "games": n}
    for o in ("win", "draw", "loss"):
        k = sum(r["outcome"] == o for r in rec)
        out[o] = k
        out[f"{o}_ci95"] = [round(x, 3) for x in wilson(k, n)]
    for first in (True, False):
        sub = [r for r in rec if r["subject_first"] == first]
        out["wins_moving_" + ("first" if first else "second")] = f"{sum(r['outcome'] == 'win' for r in sub)}/{len(sub)}"
    out["mean_length"] = round(sum(r["length"] for r in rec) / n, 1)
    out["subject_wins_by_line"] = win_lines(rec)
    own = [c for r in rec for c in (r["moves"][0::2] if r["subject_first"] else r["moves"][1::2])]
    out["subject_column_share"] = [round(own.count(c) / len(own), 3) for c in range(7)]
    rep = tot = 0
    for r in rec:  # how often the subject replays the column of its own previous move
        mine = r["moves"][0::2] if r["subject_first"] else r["moves"][1::2]
        rep += sum(x == y for x, y in zip(mine, mine[1:]))
        tot += max(0, len(mine) - 1)
    out["repeats_own_previous_column"] = round(rep / tot, 3) if tot else None
    out["wall_s"] = round(res["wall_s"], 1)
    return out


def report() -> dict:
    rows = {}
    for name in MATCHUPS:
        f = RESULTS / f"m5_{name}.json"
        if f.exists():
            rows[name] = summarize(json.loads(f.read_text()))
    def compare(a, b):
        if a in rows and b in rows:
            x, y = rows[a], rows[b]
            rows[f"_{a}_vs_{b}"] = {"wins": [x["win"], y["win"]], "fisher_p": round(
                fisher_two_sided(x["win"], x["games"] - x["win"], y["win"], y["games"] - y["win"]), 4)}
    compare("connectome-vs-random", "shuffled-vs-random")
    compare("connectome-vs-random", "habit-vs-random")
    compare("connectome-vs-random", "random-vs-random")
    compare("shuffled-vs-random", "random-vs-random")
    (RESULTS / "m5_summary.json").write_text(json.dumps(rows, indent=2))
    print(json.dumps(rows, indent=1))
    from brain.plots import m5_results
    print("figure ->", m5_results(rows, FIGS / "m5_tournament.png").relative_to(data.REPO_ROOT))
    return rows


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("run")
    r.add_argument("matchup", choices=list(MATCHUPS))
    r.add_argument("--games", type=int, default=100)
    sp.add_parser("report")
    args = ap.parse_args()
    if args.cmd == "run":
        print(json.dumps(summarize(run(args.matchup, args.games))))
    else:
        report()


if __name__ == "__main__":
    main()
