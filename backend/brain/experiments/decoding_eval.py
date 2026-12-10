"""M3: build the descending-neuron readout and evaluate the board -> brain -> move loop.

    cd backend
    python -m brain.experiments.decoding_eval build    # choose groups + baselines -> brain/assets/decoder_*.json
    python -m brain.experiments.decoding_eval eval     # 200 positions + tactics + figure
    python -m brain.experiments.decoding_eval first    # first moves on an empty board (quick, for filming)

Readout design (rationale in docs/BUILD_LOG.md, M3): see ``brain.decoding``.

Every rate is reported next to what a uniformly random legal move would score.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from collections import Counter
from typing import List

import numpy as np
import pandas as pd

from game.logic import COLS, FLY, HUMAN, check_winner, create_board, drop_piece, get_legal_moves

from brain import data
from brain.encoding import mirror
from brain.decoding import DECODER_FILE, Decoder, decoder_file
from brain.experiments.positions import random_position
from brain.policy import ConnectomePolicy

RESULTS, FIGS = data.RESULTS_DIR, data.FIGURES_DIR
M2_COUNTS = data.OUTPUT_DIR / "m2_counts_vpn-channels.npz"  # written by encoding_eval eval
RESPONSIVE_FRACTION = 0.10
SET_TARGET = (1.0, 1.0, 1.0, 0.5)  # set 3 counts both sides, so half the load per side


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
    from brain.experiments.plots import m3_summary
    print("figure ->", m3_summary(out, FIGS / "m3_moves.png").relative_to(data.REPO_ROOT))


def run_first(args):
    pol = ConnectomePolicy()
    print(json.dumps(first_moves(pol), indent=1))


def choose_groups(conn: data.Connectome, ref_counts: np.ndarray) -> tuple[List[np.ndarray], dict]:
    """Mirror-paired, activity-balanced DN groups from reference spike counts."""
    a = data.load_annotations().reindex(pd.Index(conn.root_ids))
    dn = (a.super_class == "descending").to_numpy()
    responsive = dn & ((ref_counts > 0).mean(axis=0) >= RESPONSIVE_FRACTION)
    mean = ref_counts.mean(axis=0)
    df = pd.DataFrame({"idx": np.flatnonzero(responsive),
                       "type": a.cell_type.fillna("untyped").to_numpy()[responsive],
                       "side": a.side.fillna("center").to_numpy()[responsive],
                       "mean": mean[responsive]})
    load = df.groupby("type")["mean"].sum().sort_values(ascending=False)
    sets, totals = {}, np.zeros(4)
    for t, l in load.items():  # greedy: heaviest type to the set furthest below its target
        k = int(np.argmin(totals / np.array(SET_TARGET)))
        sets[t] = k
        totals[k] += l
    df["set"] = df["type"].map(sets)
    groups: List[np.ndarray] = [np.array([], dtype=np.int64)] * COLS
    for k in range(3):
        s = df[df.set == k]
        groups[k] = s[s.side == "left"].idx.to_numpy()
        groups[COLS - 1 - k] = s[s.side == "right"].idx.to_numpy()
    groups[3] = df[df.set == 3].idx.to_numpy()
    # unpaired lateral members (left without right or vice versa) stay in their side's group;
    # 'center'-side DNs in sets 0-2 are dropped (no side to vote for)
    meta = {"pool": "descending neurons firing on >= 10% of M2 vpn-channels positions",
            "n_responsive": int(responsive.sum()),
            "set_of_type": {str(t): int(k) for t, k in sets.items()},
            "group_sizes": [int(len(g)) for g in groups]}
    return groups, meta


def cmd_build(args) -> None:
    
    conn = data.load_connectome()
    if args.variant == "real":
        ref = np.load(M2_COUNTS)["counts"].astype(float)
        groups, meta = choose_groups(conn, ref)
    else:  # keep the real readout groups; only re-measure baselines on this brain
        real = Decoder.load(conn, DECODER_FILE)
        groups, meta = real.groups, {k: v for k, v in real.meta.items() if not k.startswith("baseline")}
        meta["variant"] = args.variant
    print("group sizes", [len(g) for g in groups], flush=True)
    dec = Decoder(groups, np.zeros(COLS), np.ones(COLS), meta)
    pol = ConnectomePolicy(decoder=dec, variant=args.variant)
    rng = random.Random(2)  # baseline positions: not the M2 set (seed 1) or the M3 test set (seed 3)
    G, act = [], []
    t = time.perf_counter()
    for k in range(args.boards):
        res, counts = pol.simulate(random_position(rng), seed=20_000 + k)
        G.append(dec.group_counts(counts))
        act.append(res)
    G = np.array(G)
    dec.mu, dec.sd = G.mean(axis=0), G.std(axis=0, ddof=1)
    dec.meta.update({"baseline_positions": args.boards, "baseline_seed": 2,
                     "baseline_mu": dec.mu.round(2).tolist(), "baseline_sd": dec.sd.round(2).tolist()})
    dec.save(decoder_file(args.variant), conn)
    rates = [r.n_active for r in act]
    print(f"activity on this brain: {np.mean(rates):.0f} neurons active per decision (min {min(rates)}, max {max(rates)})")
    print(f"baselines from {args.boards} positions in {time.perf_counter() - t:.0f}s: "
          f"mu {dec.mu.round(1).tolist()} sd {dec.sd.round(1).tolist()} -> {decoder_file(args.variant).name}")


def main() -> None:
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    b = sp.add_parser("build")
    b.add_argument("--boards", type=int, default=100)
    b.add_argument("--variant", choices=["real", "shuffled"], default="real")
    e = sp.add_parser("eval")
    e.add_argument("--positions", type=int, default=200)
    sp.add_parser("first")
    args = ap.parse_args()
    if args.cmd == "build":
        cmd_build(args)
    else:
        (run_eval if args.cmd == "eval" else run_first)(args)


if __name__ == "__main__":
    main()
