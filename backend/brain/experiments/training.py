"""M6: train the fly brain from wins and losses, and evaluate it.

    cd backend
    python -m brain.experiments.training train --variant real --games 600 --tag main
    python -m brain.experiments.training eval brain/assets/trained/weights_real_main.npz
    python -m brain.experiments.training report       # learning-curve figure

The rule and exactly which synapses change: ``brain.plasticity``. During
training the fly samples its move from the softmax (exploration); evaluation
games use the normal argmax readout, exactly as in the app and M5, on the M5
game seeds.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from game.logic import (FLY, HUMAN, board_is_full, check_winner, create_board, drop_piece,
                        get_legal_moves)

from brain import data
from brain.plasticity import SCALE_MAX, Plasticity, scale_stats, softmax, weights_file

RESULTS, FIGS = data.RESULTS_DIR, data.FIGURES_DIR
DEFAULTS = {"eta": 0.05, "gamma": 0.85, "tau": 0.3, "baseline_alpha": 0.05}
TRAIN_GAME_OFFSET = 100_000  # training games never reuse an evaluation game's seeds


def make_opponent(kind: str):
    from brain.experiments.tournament import make_player
    if kind.startswith("mixed:"):  # heuristic with probability q, else random
        q = float(kind.split(":")[1])
        heur, rnd = make_player("heuristic"), make_player("random")
        return lambda b, p, g: (heur if random.Random(f"mix|{g}|{b}").random() < q else rnd)(b, p, g)
    return make_player(kind)


def fly_greedy(pol):
    from brain.policy import board_seed
    # identical to the M5 tournament player, so step 0 reproduces M5 exactly
    return lambda b, p, g: pol.decide(b, p, seed=board_seed(b, salt=7919 * (g + 1))).column


def evaluate(pol, opponent: str, game_ids: List[int], n_total: int = 100) -> dict:
    """Greedy (app) play. Game g: the fly moves first if g < n_total // 2, as in M5."""
    from brain.experiments.tournament import play_game
    fly, opp = fly_greedy(pol), make_opponent(opponent)
    w = d = 0
    for g in game_ids:
        first = g < n_total // 2
        result, _ = play_game(fly, opp, g) if first else play_game(opp, fly, g)
        if result == "draw":
            d += 1
        elif (result == "first") == first:
            w += 1
    return {"opponent": opponent, "games": len(game_ids), "wins": w, "draws": d}


@dataclass
class Trainer:
    variant: str
    opponent: str = "random"
    eta: float = DEFAULTS["eta"]
    gamma: float = DEFAULTS["gamma"]
    tau: float = DEFAULTS["tau"]
    baseline_alpha: float = DEFAULTS["baseline_alpha"]
    init: Optional[str] = None  # continue from these weights (a weights_*.npz)
    eval_opponent: str = "random"
    game_offset: int = TRAIN_GAME_OFFSET  # distinct per stage, so stages never replay a game
    log: List[dict] = field(default_factory=list)

    def __post_init__(self):
        from brain.policy import ConnectomePolicy
        self.pol = ConnectomePolicy(variant=self.variant)
        self.plastic = Plasticity(self.pol.conn, self.pol.decoder)
        self.init_meta = None
        if self.init:
            self.init_meta = self.plastic.load(Path(self.init))
            self.pol.sim.set_weights(self.plastic.idx, self.plastic.weights())
        self.baseline = 0.0
        self.opp = make_opponent(self.opponent)

    def play_training_game(self, g: int):
        from brain.policy import board_seed
        gid = self.game_offset + g
        fly_side = HUMAN if g % 2 == 0 else FLY  # alternate who moves first
        rng = random.Random(f"train|{self.variant}|{g}")
        board, turn, elig, moves = create_board(), HUMAN, [], []
        while True:
            legal = get_legal_moves(board)
            if turn == fly_side:
                _, counts = self.pol.simulate(board, turn, seed=board_seed(board, salt=104729 * (gid + 1)))
                z = self.pol.decoder.z(counts)
                p = softmax(z, legal, self.tau)
                col = rng.choices(range(7), weights=p)[0]
                elig.append(self.plastic.eligibility(counts, legal, col, p))
            else:
                col = self.opp(board, turn, gid)
            board = drop_piece(board, col, turn)
            moves.append(col)
            w = check_winner(board)
            if w is not None or board_is_full(board):
                reward = 0.0 if w is None else (1.0 if w == fly_side else -1.0)
                return reward, elig, moves
            turn = -turn

    def train(self, games: int, eval_every: int, eval_ids: List[int], out_tag: str) -> dict:
        t0 = time.perf_counter()
        curve = [{"after_games": 0, **evaluate(self.pol, self.eval_opponent, eval_ids)}]
        print(f"[{self.variant}] eval @0: {curve[-1]}", flush=True)
        for g in range(games):
            reward, elig, moves = self.play_training_game(g)
            T = len(elig)
            direction = sum(self.gamma ** (T - 1 - t) * e for t, e in enumerate(elig))
            adv = reward - self.baseline
            max_step = self.plastic.update(direction, adv, self.eta)
            self.baseline += self.baseline_alpha * (reward - self.baseline)
            self.pol.sim.set_weights(self.plastic.idx, self.plastic.weights())
            self.log.append({"game": g, "reward": reward, "advantage": round(adv, 4),
                             "fly_moves": T, "max_step": round(max_step, 4)})
            if (g + 1) % 25 == 0:
                recent = self.log[-50:]
                wr = sum(r["reward"] > 0 for r in recent) / len(recent)
                s = self.plastic.scale
                print(f"[{self.variant}] {g + 1}/{games} train win rate (last {len(recent)}) {wr:.2f} | "
                      f"scale mean {s.mean():.3f} min {s.min():.2f} max {s.max():.2f} | "
                      f"{time.perf_counter() - t0:.0f}s", flush=True)
            if (g + 1) % eval_every == 0 or g + 1 == games:
                curve.append({"after_games": g + 1, **evaluate(self.pol, self.eval_opponent, eval_ids)})
                print(f"[{self.variant}] eval @{g + 1}: {curve[-1]}", flush=True)
                self.save(out_tag, curve, games_done=g + 1)
        return self.save(out_tag, curve, games_done=games, wall_s=time.perf_counter() - t0)

    def save(self, out_tag: str, curve: list, games_done: int, wall_s: Optional[float] = None) -> dict:
        meta = {"variant": self.variant, "opponent": self.opponent, "games": games_done,
                "eta": self.eta, "gamma": self.gamma, "tau": self.tau,
                "baseline_alpha": self.baseline_alpha, "scale_max": SCALE_MAX,
                "plastic_connections": int(len(self.plastic.idx)),
                "init": Path(self.init).name if self.init else None,
                "init_meta": self.init_meta, "eval_opponent": self.eval_opponent,
                "game_offset": self.game_offset,
                "connectome": self.plastic.version}
        self.plastic.save(weights_file(self.variant, out_tag), meta)
        res = {"meta": meta, "curve": curve, "log": self.log, "wall_s": wall_s,
               "scale_stats": scale_stats(self.plastic)}
        RESULTS.mkdir(parents=True, exist_ok=True)
        (RESULTS / f"m6_{self.variant}_{out_tag}.json").write_text(json.dumps(res))
        return res


def _policy_with(weights: str, variant: str):
    from brain.policy import ConnectomePolicy
    pol = ConnectomePolicy(variant=variant)
    if weights != "none":
        pl = Plasticity(pol.conn, pol.decoder)
        pl.load(Path(weights))
        pol.sim.set_weights(pl.idx, pl.weights())
    return pol


def tactics(weights: str, variant: str) -> dict:
    """Same 50 + 50 positions as M3 (seeds 4 and 5): can win now / must block now."""
    import numpy as np
    from brain.experiments.decoding_eval import tactical_positions
    pol = _policy_with(weights, variant)
    out = {"weights": Path(weights).name, "variant": variant}
    for kind in ("win", "block"):
        hits, chance = [], []
        for b, good in tactical_positions(random.Random(4 if kind == "win" else 5), 50, kind):
            hits.append(pol.decide(b).column in good)
            chance.append(len(good) / len(get_legal_moves(b)))
        out[kind] = {"hits": int(sum(hits)), "n": len(hits), "chance": round(float(np.mean(chance)), 3)}
    print(json.dumps(out))
    tag = Path(weights).stem if weights != "none" else f"untrained_{variant}"
    (RESULTS / f"m6_tactics_{tag}.json").write_text(json.dumps(out))
    return out


def report(tag: str = "main") -> Path:
    """Learning curves (real vs shuffled) and the learned strength factors."""
    import numpy as np
    from brain.experiments.plots import m6_learning

    runs, scales = {}, {}
    for v in ("real", "shuffled"):
        f = RESULTS / f"m6_{v}_{tag}.json"
        if f.exists():
            runs[v] = json.loads(f.read_text())["curve"]
            scales[v] = np.load(weights_file(v, tag))["scale"]
    if not runs:
        raise SystemExit(f"no m6_*_{tag}.json results yet")
    end = {v: c[-1] for v, c in runs.items()}
    start = {v: c[0] for v, c in runs.items()}
    title = "M6: reward learning on the synapses onto the readout. " + "; ".join(
        f"{v} {start[v]['wins']}->{end[v]['wins']}/{end[v]['games']}" for v in runs)
    path = m6_learning(runs, scales, FIGS / f"m6_learning_{tag}.png", title)
    print("figure ->", path.relative_to(data.REPO_ROOT))
    return path


def main() -> None:
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    t = sp.add_parser("train")
    t.add_argument("--variant", choices=["real", "shuffled"], default="real")
    t.add_argument("--games", type=int, default=600)
    t.add_argument("--opponent", default="random")
    t.add_argument("--eval-every", type=int, default=100)
    t.add_argument("--eval-games", type=int, default=50, help="evaluation games, split first/second like M5")
    t.add_argument("--tag", default="main")
    t.add_argument("--init", help="continue from a weights_*.npz instead of the connectome's strengths")
    t.add_argument("--eval-opponent", default="random")
    t.add_argument("--game-offset", type=int, default=TRAIN_GAME_OFFSET)
    for k, v in DEFAULTS.items():
        t.add_argument(f"--{k.replace('_', '-')}", type=float, default=v)
    ev = sp.add_parser("eval", help="greedy tournament with saved weights (M5 game seeds)")
    ev.add_argument("weights", help="path to a weights_*.npz, or 'none' for the untrained brain")
    ev.add_argument("--variant", choices=["real", "shuffled"], default="real")
    ev.add_argument("--opponent", default="random")
    ev.add_argument("--games", type=int, default=100)
    tc = sp.add_parser("tactics", help="M3 take-the-win / must-block positions with saved weights")
    tc.add_argument("weights", help="path to a weights_*.npz, or 'none' for the untrained brain")
    tc.add_argument("--variant", choices=["real", "shuffled"], default="real")
    rp = sp.add_parser("report", help="learning-curve figure from saved runs")
    rp.add_argument("--tag", default="main")
    args = ap.parse_args()
    if args.cmd == "report":
        report(args.tag)
    elif args.cmd == "tactics":
        tactics(args.weights, args.variant)
    elif args.cmd == "eval":
        from brain.policy import ConnectomePolicy
        pol = ConnectomePolicy(variant=args.variant)
        meta = None
        if args.weights != "none":
            pl = Plasticity(pol.conn, pol.decoder)
            meta = pl.load(Path(args.weights))
            pol.sim.set_weights(pl.idx, pl.weights())
        t0 = time.perf_counter()
        r = evaluate(pol, args.opponent, list(range(args.games)), n_total=args.games)
        out = {"weights": Path(args.weights).name, "variant": args.variant, "train_meta": meta, **r,
               "wall_s": round(time.perf_counter() - t0)}
        print(json.dumps(out))
        RESULTS.mkdir(parents=True, exist_ok=True)
        tag = Path(args.weights).stem if args.weights != "none" else f"untrained_{args.variant}"
        (RESULTS / f"m6_eval_{tag}_vs_{args.opponent.replace(':', '')}.json").write_text(json.dumps(out))
    elif args.cmd == "train":
        half = args.eval_games // 2
        eval_ids = list(range(half)) + list(range(50, 50 + half))  # same game seeds as M5
        tr = Trainer(args.variant, args.opponent, args.eta, args.gamma, args.tau, args.baseline_alpha,
                     init=args.init, eval_opponent=args.eval_opponent, game_offset=args.game_offset)
        res = tr.train(args.games, args.eval_every, eval_ids, args.tag)
        print(json.dumps({"curve": res["curve"], "scale_stats": res["scale_stats"]}, indent=1))


if __name__ == "__main__":
    main()
