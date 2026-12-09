"""M2: evaluate board encoders on the whole-brain model.

    cd backend
    python -m brain.encoding_eval sweep --encoder vpn-channels --rates 10 25 50 100
    python -m brain.encoding_eval eval pn=50 visual=200 vpn-channels=50
    python -m brain.encoding_eval figure vpn-channels=50

Distance metric: correlation distance (1 - Pearson r) between sqrt spike-count
vectors over all *non-input* neurons (the inputs differ by construction, so they
are excluded). "Board signal" = mean distance between different boards divided
by mean distance between two runs of the same board with different seeds
(the noise floor). > 1 means boards are distinguishable above noise.
"""

from __future__ import annotations

import argparse
import itertools
import json
import random
import time
from pathlib import Path

import numpy as np
import pandas as pd

from game.logic import FLY, HUMAN, check_winner, create_board, drop_piece, get_legal_moves

from brain import data, encoding
from brain.sim import BrainSim

OUT = Path(__file__).resolve().parent / "output"
RESULTS = data.REPO_ROOT / "docs" / "results"
FIGS = data.REPO_ROOT / "docs" / "figures"
DURATION_MS = 150.0


def random_position(rng: random.Random, max_pieces: int = 35):
    """A legal, unfinished position with the fly to move (human moved first)."""
    while True:
        n = rng.randrange(1, max_pieces + 1, 2)  # odd: fly to move
        board, player, ok = create_board(), HUMAN, True
        for _ in range(n):
            board = drop_piece(board, rng.choice(get_legal_moves(board)), player)
            player = -player
            if check_winner(board) is not None:
                ok = False
                break
        if ok and get_legal_moves(board):
            return board


INPUT_REFRACTORY_MS = 2.2  # inputs keep the normal refractory period (reference: 0); see build log M2


class Bench:
    """One built brain that serves several encoders (input pool = union of their pools)."""

    def __init__(self, rates: dict):
        t = time.perf_counter()
        self.conn = data.load_connectome()
        self.enc = {name: encoding.build(name, self.conn, r) for name, r in rates.items()}
        self.pool = np.unique(np.concatenate([e.pool for e in self.enc.values()]))
        self.where = {k: np.searchsorted(self.pool, e.pool) for k, e in self.enc.items()}
        self.sim = BrainSim(self.conn.n_neurons, self.conn.pre, self.conn.post, self.conn.weight,
                            input_idx=self.pool, duration_ms=DURATION_MS, mode="runtime", seed=0,
                            input_refractory_ms=INPUT_REFRACTORY_MS)
        self.nonpool = np.ones(self.conn.n_neurons, bool)
        self.nonpool[self.pool] = False
        a = data.load_annotations().reindex(pd.Index(self.conn.root_ids))
        self.ann = a
        self.groups = {
            "descending": (a.super_class == "descending").to_numpy(),
            "MBON": (a.cell_class == "MBON").to_numpy(),
            "central": (a.super_class == "central").to_numpy(),
            "optic": (a.super_class == "optic").to_numpy(),
        }
        print(f"built in {time.perf_counter() - t:.1f}s; input pool {len(self.pool)}", flush=True)

    def run(self, name, board, seed, rate=None):
        r = np.zeros(len(self.pool))
        r[self.where[name]] = self.enc[name].rates(board, FLY, rate)
        res = self.sim.run(r, seed=seed)
        return res, res.counts(self.conn.n_neurons)


def corr_dist(a, b):
    a, b = np.sqrt(a), np.sqrt(b)
    if a.std() == 0 and b.std() == 0:
        return np.nan  # both silent: no information either way
    if a.std() == 0 or b.std() == 0:
        return np.nan
    return 1.0 - float(np.corrcoef(a, b)[0, 1])


def signal(counts_by_board, repeat_counts, mask):
    """Mean between-board distance / mean same-board (different seed) distance."""
    between = [corr_dist(x[mask], y[mask]) for x, y in itertools.combinations(counts_by_board, 2)]
    within = [corr_dist(x[mask], y[mask]) for x, y in repeat_counts]
    db, dw = np.nanmean(between), np.nanmean(within)
    ratio = float(db / dw) if dw > 0 else float("nan")
    return {"between": float(db), "within": float(dw), "ratio": ratio}


def summarize(bench, counts_list, results):
    c = np.mean(counts_list, axis=0)
    act = np.array([(x[bench.nonpool] > 0).sum() for x in counts_list])
    sat = np.array([((x[bench.nonpool] / (DURATION_MS / 1000)) > 200).sum() for x in counts_list])
    out = {"active_non_input": float(act.mean()), "saturating_gt200Hz": float(sat.mean()),
           "spikes": float(np.mean([r.n_spikes for r in results])),
           "wall_s": float(np.mean([r.wall_s for r in results]))}
    for g, m in bench.groups.items():
        mm = m & bench.nonpool
        out[f"{g}_active"] = float(np.mean([(x[mm] > 0).sum() for x in counts_list]))
        out[f"{g}_spikes"] = float(c[mm].sum())
    return out


def evaluate(bench, name, rate, n_boards, n_repeat, seed=0):
    rng = random.Random(seed)
    boards = [random_position(rng) for _ in range(n_boards)]
    counts, results = [], []
    for k, b in enumerate(boards):
        res, c = bench.run(name, b, seed=1000 + k, rate=rate)
        counts.append(c); results.append(res)
    repeats = []
    for k, b in enumerate(boards[:n_repeat]):
        _, c2 = bench.run(name, b, seed=5000 + k, rate=rate)
        repeats.append((counts[k], c2))
    row = {"encoder": name, "rate_hz": rate, "n_boards": n_boards, **summarize(bench, counts, results)}
    for g, m in [("all", bench.nonpool)] + [(g, m & bench.nonpool) for g, m in bench.groups.items()
                                             if g in ("descending", "MBON")]:
        s = signal(counts, repeats, m)
        row[f"signal_{g}"] = s["ratio"]
        row[f"dist_{g}_between"] = s["between"]
        row[f"dist_{g}_within"] = s["within"]
    return row, boards, counts


def cmd_sweep(args):
    bench = Bench({args.encoder: None})
    rows = []
    for name, rates in ((args.encoder, args.rates),):
        for rate in rates:
            row, _, _ = evaluate(bench, name, rate, args.boards, args.repeats)
            rows.append(row)
            print(f"{name:6s} {rate:5.0f} Hz | active {row['active_non_input']:7.0f} | sat {row['saturating_gt200Hz']:5.0f} "
                  f"| DN act {row['descending_active']:5.0f} MBON act {row['MBON_active']:4.0f} "
                  f"| signal all {row['signal_all']:.2f} DN {row['signal_descending']:.2f} MBON {row['signal_MBON']:.2f} "
                  f"| {row['wall_s']:.2f}s/run", flush=True)
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / "m2_rate_sweep.json"
    old = [r for r in (json.loads(path.read_text()) if path.exists() else []) if r["encoder"] != args.encoder]
    path.write_text(json.dumps(old + rows, indent=2))


def agg_by_type_side(bench, counts):
    a = bench.ann
    key = a.cell_type.fillna("").astype(str) + "|" + a.side.fillna("").astype(str)
    m = bench.nonpool & a.cell_type.notna().to_numpy() & a.side.isin(["left", "right"]).to_numpy()
    return pd.Series(counts[m], index=key[m].to_numpy()).groupby(level=0).sum()


def swap_sides(s):
    return s.rename(index=lambda k: k.replace("|left", "|R").replace("|right", "|left").replace("|R", "|right"))


def cmd_eval(args):
    bench = Bench(args.rates)
    out = {}
    for name, rate in args.rates.items():
        t = time.perf_counter()
        row, boards, counts = evaluate(bench, name, rate, args.boards, args.repeats, seed=1)
        # reproducibility: same board + same seed -> identical spikes
        r1, _ = bench.run(name, boards[0], seed=42, rate=rate)
        r2, _ = bench.run(name, boards[0], seed=42, rate=rate)
        row["reproducible_same_seed"] = bool(np.array_equal(r1.spike_i, r2.spike_i)
                                             and np.array_equal(r1.spike_t_ms, r2.spike_t_ms))
        # mirror: activity(mirror(b)) vs side-swapped activity(b), aggregated by (cell type, side)
        mir, ctrl, noise = [], [], []
        for k, b in enumerate(boards[: args.mirror]):
            _, c_m = bench.run(name, encoding.mirror(b), seed=9000 + k, rate=rate)
            A, M = agg_by_type_side(bench, counts[k]), agg_by_type_side(bench, c_m)
            A2 = agg_by_type_side(bench, counts[k + 1])
            idx = A.index.union(M.index)
            f = lambda s: np.sqrt(s.reindex(idx, fill_value=0).to_numpy())
            mir.append(np.corrcoef(f(swap_sides(A)), f(M))[0, 1])
            ctrl.append(np.corrcoef(f(A), f(M))[0, 1])
            noise.append(np.corrcoef(f(A), f(A2))[0, 1])
        row["mirror_corr_swapped"] = float(np.nanmean(mir))
        row["mirror_corr_unswapped"] = float(np.nanmean(ctrl))
        row["corr_other_board"] = float(np.nanmean(noise))
        row["eval_wall_s"] = time.perf_counter() - t
        out[name] = row
        np.savez_compressed(OUT / f"m2_counts_{name}.npz", counts=np.array(counts, dtype=np.int32),
                            boards=np.array(boards))
        print(json.dumps(row, indent=1), flush=True)
    (RESULTS / "m2_encoder_eval.json").write_text(json.dumps(out, indent=2))


def cmd_mirror(args):
    """Does the *board-specific* part of the response mirror with the board?

    Residual = counts - mean counts over the saved 100-position eval run, then
    aggregated by (cell type, side). For each board b we compare the residual of
    mirror(b) with the side-swapped residual of b (should match if the brain
    responds mirror-symmetrically), the unswapped residual (control), and the
    residual of an unrelated board (chance level).
    """
    bench = Bench(args.rates)
    out = {}
    for name, rate in args.rates.items():
        saved = np.load(OUT / f"m2_counts_{name}.npz")
        mean = saved["counts"].mean(axis=0)
        boards = [b.tolist() for b in saved["boards"][: args.boards + 1]]
        res = {"swapped": [], "unswapped": [], "other_board": []}
        resid = lambda c: agg_by_type_side(bench, c - mean)
        for k in range(args.boards):
            _, c = bench.run(name, boards[k], seed=7000 + k, rate=rate)
            _, cm = bench.run(name, encoding.mirror(boards[k]), seed=8000 + k, rate=rate)
            _, co = bench.run(name, boards[k + 1], seed=9000 + k, rate=rate)
            A, M, O = resid(c), resid(cm), resid(co)
            idx = A.index.union(M.index).union(O.index)
            f = lambda x: x.reindex(idx, fill_value=0).to_numpy()
            res["swapped"].append(np.corrcoef(f(swap_sides(A)), f(M))[0, 1])
            res["unswapped"].append(np.corrcoef(f(A), f(M))[0, 1])
            res["other_board"].append(np.corrcoef(f(A), f(O))[0, 1])
        out[name] = {k: {"mean": float(np.mean(v)), "sd": float(np.std(v))} for k, v in res.items()}
        print(name, json.dumps(out[name]), flush=True)
    (RESULTS / "m2_mirror.json").write_text(json.dumps(out, indent=2))


def cmd_figure(args):
    from brain.plots import activity_on_positions
    bench = Bench(args.rates)
    rng = random.Random(7)
    boards = [random_position(rng, 21) for _ in range(2)]
    panels = []
    for name in args.rates:
        for b in boards:
            res, c = bench.run(name, b, seed=11)
            panels.append((name, b, c, res))
    path = activity_on_positions(panels, bench, FIGS / "m2_activity_two_boards.png")
    print("figure ->", path.relative_to(data.REPO_ROOT))


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("sweep")
    s.add_argument("--encoder", required=True)
    s.add_argument("--rates", type=float, nargs="+", default=[10, 25, 50, 100])
    s.add_argument("--boards", type=int, default=20)
    s.add_argument("--repeats", type=int, default=10)
    e = sp.add_parser("eval")
    e.add_argument("rates", nargs="+", help="encoder=rate_hz ...")
    e.add_argument("--boards", type=int, default=100)
    e.add_argument("--repeats", type=int, default=20)
    e.add_argument("--mirror", type=int, default=20)
    m = sp.add_parser("mirror")
    m.add_argument("rates", nargs="+", help="encoder=rate_hz ...")
    m.add_argument("--boards", type=int, default=20)
    f = sp.add_parser("figure")
    f.add_argument("rates", nargs="+", help="encoder=rate_hz ...")
    args = ap.parse_args()
    if args.cmd in ("eval", "figure", "mirror"):
        args.rates = {k: float(v) for k, v in (x.split("=") for x in args.rates)}
    OUT.mkdir(parents=True, exist_ok=True)
    {"sweep": cmd_sweep, "eval": cmd_eval, "mirror": cmd_mirror, "figure": cmd_figure}[args.cmd](args)


if __name__ == "__main__":
    main()
