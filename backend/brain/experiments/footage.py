"""Video footage rendered straight from saved results (no screen capture).

    cd backend
    python -m brain.experiments.footage curve --out ~/channel/videos/001-fly-connect-four/raw/x.mp4

spikes + brain: one move's real spikes on the 10,000-neuron display atlas,
full screen, slowed 40x (``spikes`` simulates and saves; ``brain`` renders one
or two saved runs side by side, e.g. real vs scrambled wiring on the same board).

changes: where learning happened. For each training snapshot, every atlas
neuron's net change in the strength of its synapses onto the readout
(blue = strengthened, orange = weakened), animated across training.

curve: the M6 learning curves drawn game by game (1920x1080, 30 fps). Bold
line + dots: the 50-game checkpoint tests with the app's readout (how it really
plays). Faint line: practice-game win rate (rolling 50, from game 25 on; it
includes the fly's exploration moves, so it is not comparable to the tests).
The end card shows the 100-game verdict.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from brain import data
from brain.experiments.plots import GRID, INK, INK_2, INPUT, OTHER, SURFACE, _pyplot

LABELS = {"real": "Real fly wiring", "shuffled": "Scrambled wiring"}
COLORS = {"real": OTHER, "shuffled": INPUT}


def rolling_win_rate(log: list, window: int = 50) -> np.ndarray:
    w = np.array([r["reward"] > 0 for r in log], float)
    c = np.cumsum(np.insert(w, 0, 0))
    n = np.arange(1, len(w) + 1)
    lo = np.maximum(0, n - window)
    return 100 * (c[n] - c[lo]) / (n - lo)


def learning_curve_video(tag: str, out: Path, verdict: dict, seconds: float = 20, hold: float = 4) -> Path:
    plt = _pyplot()
    from matplotlib.animation import FFMpegWriter

    runs = {v: json.loads((data.RESULTS_DIR / f"m6_{v}_{tag}.json").read_text()) for v in ("real", "shuffled")}
    rates = {v: rolling_win_rate(r["log"]) for v, r in runs.items()}
    n_games = min(len(r) for r in rates.values())
    fps = 30
    frames = int(seconds * fps)

    plt.rcParams.update({"font.size": 22, "font.family": "DejaVu Sans"})
    fig = plt.figure(figsize=(19.2, 10.8), dpi=100, facecolor=SURFACE)
    ax = fig.add_axes([0.07, 0.12, 0.62, 0.68], facecolor=SURFACE)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=INK_2, labelsize=20)
    ax.set_xlim(-12, n_games + 12)
    ax.set_ylim(40, 100)
    ax.axhline(50, color=GRID, lw=1.5, zorder=0)
    ax.set_xlabel("Practice games played", color=INK_2, fontsize=22)
    ax.set_ylabel("Games won vs random play (%)", color=INK_2, fontsize=22)
    fig.text(0.07, 0.91, "Teaching a fruit-fly brain from wins and losses", color=INK, fontsize=38, weight="bold")
    fig.text(0.07, 0.855, "Bold: 50-game tests (how it really plays).   Faint: practice games.",
             color=INK_2, fontsize=21)

    lines, tests, dots, tags = {}, {}, {}, {}
    start = 25  # rolling rate is meaningless over the first few games
    for v in runs:
        (lines[v],) = ax.plot([], [], color=COLORS[v], lw=2, alpha=0.25)
        (tests[v],) = ax.plot([], [], color=COLORS[v], lw=5, label=LABELS[v], zorder=4)
        dots[v] = ax.scatter([], [], s=260, color=COLORS[v], edgecolor=SURFACE, linewidth=3, zorder=5)
        tags[v] = ax.text(0, 0, "", color=COLORS[v], fontsize=22, weight="bold", va="center")
    ax.legend(frameon=False, loc="lower right", fontsize=22, labelcolor=INK_2)

    side = fig.add_axes([0.73, 0.12, 0.25, 0.68]); side.axis("off")
    side_text = side.text(0, 1, "", va="top", color=INK, fontsize=26, linespacing=1.6)

    def draw(f):
        g = min(n_games, max(1, int(round((f + 1) / frames * n_games))))
        for v, r in runs.items():
            if g >= start:
                lines[v].set_data(np.arange(start, g + 1), rates[v][start - 1:g])
            cx = np.array([c["after_games"] for c in r["curve"]], float)
            cy = np.array([100 * c["wins"] / c["games"] for c in r["curve"]])
            seen = cx <= g
            # the bold line only ever connects tests that have happened (no peeking ahead)
            tests[v].set_data(cx[seen], cy[seen])
            dots[v].set_offsets(np.column_stack([cx[seen], cy[seen]]))
            tags[v].set_position((cx[seen][-1] + 10, cy[seen][-1]))
            tags[v].set_text(f"{cy[seen][-1]:.0f}%")
        if f >= frames:  # end card
            lines_out = ["100-game test:"]
            for v in runs:
                b, a = verdict[v]
                lines_out.append(f"{LABELS[v]}\n{b} \u2192 {a} wins")
            lines_out.append("Both still lose\nevery game to a\nsimple bot.")
            side_text.set_text("\n\n".join(lines_out))
        else:
            side_text.set_text(f"Game {g} of {n_games}")
        return []

    out.parent.mkdir(parents=True, exist_ok=True)
    writer = FFMpegWriter(fps=fps, codec="libx264", bitrate=8000, extra_args=["-pix_fmt", "yuv420p"])
    with writer.saving(fig, str(out), dpi=100):
        for f in range(frames + int(hold * fps)):
            draw(f)
            writer.grab_frame(facecolor=SURFACE)
    plt.close(fig)
    return out


# --- the brain thinking ------------------------------------------------------
# App palette (RealConnectomeCanvas.tsx), on the app's dark background.
DARK = "#0b0f14"
REGION_RGB = np.array([[56, 189, 248], [246, 166, 35], [148, 163, 184], [251, 59, 83]]) / 255
DRIVEN_RGB = np.array([74, 222, 128]) / 255
CHOSEN_RGB = np.array([255, 92, 110]) / 255
FLASH_MS = 3.0  # how long a spike glows (simulated ms)
PRESET_SEED = 11  # board for the clips: random_position(Random(11), 21)


def save_spikes(variant: str, trained: bool, out: Path, seed: int = PRESET_SEED) -> Path:
    """Simulate one move on the preset board and save atlas-mapped spikes."""
    import random
    from brain.atlas import AtlasMap
    from brain.experiments.positions import random_position
    from brain.policy import ConnectomePolicy

    board = random_position(random.Random(seed), 21)
    pol = ConnectomePolicy(variant=variant, trained=trained)
    d = pol.decide(board)
    amap = AtlasMap(pol.conn)
    a = amap.of[d.result.spike_i]
    keep = a >= 0
    driven = amap.of[pol.encoder.driven(board)]
    chosen = amap.of[pol.decoder.groups[d.column]]
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, atlas_idx=a[keep], t=d.result.spike_t_ms[keep], board=np.array(board),
                        driven=driven[driven >= 0], chosen=chosen[chosen >= 0], column=d.column,
                        total_spikes=d.result.n_spikes, neurons_fired=d.result.n_active,
                        motor_spikes=d.motor_spikes, variant=variant, trained=trained)
    print(f"{variant}{' trained' if trained else ''}: column {d.column}, {d.result.n_spikes} spikes, "
          f"{d.motor_spikes} readout spikes -> {out}")
    return out


def _draw_board_inset(ax, board, column=None):
    ax.set_xlim(-0.6, 6.6); ax.set_ylim(-0.6, 5.6); ax.set_aspect("equal"); ax.axis("off")
    ax.add_patch(__import__("matplotlib").patches.FancyBboxPatch(
        (-0.55, -0.55), 7.1, 6.1, boxstyle="round,pad=0.02,rounding_size=0.25", color="#1b2733"))
    colors = {0: "#0b0f14", 1: "#eda100", -1: "#e34948"}  # empty, human (yellow), fly (red)
    for r in range(6):
        for c in range(7):
            ax.add_patch(__import__("matplotlib").patches.Circle((c, 5 - r), 0.38, color=colors[int(board[r][c])]))
    if column is not None:
        ax.annotate("", xy=(column, 5.75), xytext=(column, 6.6),
                    arrowprops=dict(arrowstyle="-|>", color="#ff5c6e", lw=4, mutation_scale=30),
                    annotation_clip=False)


def brain_video(runs: list, labels: list, out: Path, slowdown: float = 40, title: str = "") -> Path:
    import json as _json
    plt = _pyplot()
    from matplotlib.animation import FFMpegWriter

    atlas = _json.loads((data.REPO_ROOT / "frontend/public/brain/atlas.json").read_text())
    x = np.array(atlas["x"], float); y = np.array(atlas["y"], float)
    y = y.max() - y  # atlas y runs downward; x and y share one scale (y spans 0..1000/aspect)
    region = np.array(atlas["region"])
    base = REGION_RGB[region]
    R = [np.load(r) for r in runs]
    sim_ms = 150.0
    fps = 30
    n_sim = int(sim_ms * slowdown / 1000 * fps)
    intro, outro = fps, 4 * fps

    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig = plt.figure(figsize=(19.2, 10.8), dpi=100, facecolor=DARK)
    n = len(R)
    panels = []
    for k, (r, lab) in enumerate(zip(R, labels)):
        w = 0.96 / n
        ax = fig.add_axes([0.02 + k * w, 0.10, w - 0.01, 0.68], facecolor=DARK)
        ax.set_xlim(-10, 1010); ax.set_ylim(-10, y.max() + 10); ax.axis("off")
        ax.set_aspect("equal")
        ax.scatter(x, y, s=1.2 if n > 1 else 2, c=base * 0.28, lw=0)
        lit = ax.scatter(x, y, s=0, c=base, lw=0)
        ax.set_title(lab, color="#e6edf3", fontsize=30 if n > 1 else 0, pad=8)
        txt = (fig.text(0.02 + k * w + (w - 0.01) / 2, 0.16, "", color="#9aa7b4", fontsize=24, ha="center",
                        linespacing=1.5) if n > 1 else
               fig.text(0.03, 0.04, "", color="#9aa7b4", fontsize=26))
        ai, t = r["atlas_idx"], r["t"]
        order = np.argsort(t)
        drv = np.zeros(len(x), bool); drv[r["driven"]] = True
        cho = np.zeros(len(x), bool); cho[r["chosen"]] = True
        col = base.copy(); col[drv] = DRIVEN_RGB; col[cho] = CHOSEN_RGB
        panels.append(dict(ax=ax, lit=lit, txt=txt, ai=ai[order], t=t[order], col=col, r=r,
                           size=7 if n == 1 else 4))
    fig.text(0.02, 0.92, title, color="#e6edf3", fontsize=40, weight="bold")
    fig.text(0.02, 0.875, "10,000 of 138,639 FlyWire neurons at their real positions (front view), "
             f"replaying one move's actual spikes {slowdown:.0f}x slower", color="#9aa7b4", fontsize=20)
    leg = [("eye output, driven by the board", DRIVEN_RGB), ("optic lobe", REGION_RGB[0]),
           ("central brain", REGION_RGB[1]), ("descending (output)", REGION_RGB[3]),
           ("readout of the chosen column", CHOSEN_RGB)]
    xs = [0.02, 0.255, 0.37, 0.505, 0.68]
    for xx, (name, c) in zip(xs, leg):
        fig.text(xx, 0.815, "\u25cf " + name, color=c, fontsize=17)
    inset = fig.add_axes([0.87, 0.015, 0.11, 0.15], facecolor=DARK) if n == 1 else None

    def frame(f):
        tm = min(sim_ms, max(0.0, (f - intro) / n_sim * sim_ms))
        for p in panels:
            m = p["t"] <= tm
            ai, t = p["ai"][m], p["t"][m]
            glow = np.zeros(len(x))
            np.maximum.at(glow, ai, np.exp(-(tm - t) / FLASH_MS))
            on = glow > 0.02
            p["lit"].set_offsets(np.column_stack([x[on], y[on]]))
            p["lit"].set_sizes(p["size"] * (0.6 + 2.2 * glow[on]))
            p["lit"].set_facecolors(np.column_stack([p["col"][on], np.clip(0.25 + glow[on], 0, 1)]))
            r = p["r"]
            readout = int(np.isin(ai, r["chosen"]).sum())
            done = f >= intro + n_sim
            sep = "\n" if n > 1 else "   "
            p["txt"].set_text(f"{tm:5.1f} ms   spikes shown {len(ai):,}{sep}readout spikes shown {readout}" +
                              (f"   \u2192  column {int(r['column']) + 1}" if done else ""))
        if inset is not None and f in (0, intro + n_sim):
            inset.cla(); _draw_board_inset(inset, panels[0]["r"]["board"],
                                           int(panels[0]["r"]["column"]) if f >= intro + n_sim else None)

    out.parent.mkdir(parents=True, exist_ok=True)
    writer = FFMpegWriter(fps=fps, codec="libx264", bitrate=10000, extra_args=["-pix_fmt", "yuv420p"])
    with writer.saving(fig, str(out), dpi=100):
        for f in range(intro + n_sim + outro):
            frame(f)
            writer.grab_frame(facecolor=DARK)
    plt.close(fig)
    return out


def changes_video(variant: str, out: Path, snapshots: list, hold_s: float = 1.6, fade_s: float = 0.8) -> Path:
    """Net learned change per presynaptic neuron, on the display atlas, snapshot by snapshot."""
    import json as _json
    plt = _pyplot()
    from matplotlib.animation import FFMpegWriter
    from brain.atlas import AtlasMap
    from brain.decoding import Decoder, decoder_file
    from brain.plasticity import Plasticity

    conn = data.load_connectome()
    if variant == "shuffled":
        from brain.shuffle import load_shuffled
        conn = load_shuffled()
    pl = Plasticity(conn, Decoder.load(conn, decoder_file(variant)))
    amap = AtlasMap(conn)
    atlas = _json.loads((data.REPO_ROOT / "frontend/public/brain/atlas.json").read_text())
    x = np.array(atlas["x"], float); y = np.array(atlas["y"], float); y = y.max() - y
    pre_atlas = amap.of[pl.pre]
    readout_atlas = np.unique(amap.of[pl.post]); readout_atlas = readout_atlas[readout_atlas >= 0]

    states = [("before training", np.zeros(len(x)))]
    for games, path in snapshots:
        f = np.load(path)
        assert np.array_equal(f["idx"], pl.idx)
        d = np.abs(pl.w0) * (f["scale"].astype(float) - 1) * pl.sign  # signed synapse-count change
        net = np.zeros(len(x))
        m = pre_atlas >= 0
        np.add.at(net, pre_atlas[m], d[m])
        states.append((f"after {games} practice games", net))
    vmax = np.percentile(np.abs(states[-1][1][states[-1][1] != 0]), 98)

    fps = 30
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    fig = plt.figure(figsize=(19.2, 10.8), dpi=100, facecolor=DARK)
    ax = fig.add_axes([0.02, 0.08, 0.96, 0.70], facecolor=DARK)
    ax.set_xlim(-10, 1010); ax.set_ylim(-10, y.max() + 10); ax.set_aspect("equal"); ax.axis("off")
    ax.scatter(x, y, s=1.5, c="#1d2732", lw=0)
    ax.scatter(x[readout_atlas], y[readout_atlas], s=40, facecolors="none", edgecolors="#ff5c6e", lw=1.4)
    pts = ax.scatter([], [], s=[], lw=0)
    fig.text(0.02, 0.92, "Where the fly brain learned", color="#e6edf3", fontsize=40, weight="bold")
    fig.text(0.02, 0.875, "Each dot: a neuron whose synapses onto the decision neurons (red rings) "
             "changed. Only those 140,413 synapses could change.", color="#9aa7b4", fontsize=20)
    fig.text(0.02, 0.815, "\u25cf strengthened", color=np.array([56, 189, 248]) / 255, fontsize=20)
    fig.text(0.16, 0.815, "\u25cf weakened", color=np.array([246, 140, 35]) / 255, fontsize=20)
    fig.text(0.28, 0.815, "\u25cb decision (readout) neurons", color="#ff5c6e", fontsize=20)
    label = fig.text(0.03, 0.04, "", color="#e6edf3", fontsize=30)
    blue, orange = np.array([56, 189, 248]) / 255, np.array([246, 140, 35]) / 255

    def show(net, text):
        mag = np.clip(np.abs(net) / vmax, 0, 1)
        on = mag > 0.02
        col = np.where(net[on, None] > 0, blue, orange)
        pts.set_offsets(np.column_stack([x[on], y[on]]))
        pts.set_sizes(4 + 70 * mag[on])
        pts.set_facecolors(np.column_stack([col, 0.35 + 0.65 * mag[on]]))
        label.set_text(text)

    out.parent.mkdir(parents=True, exist_ok=True)
    writer = FFMpegWriter(fps=fps, codec="libx264", bitrate=10000, extra_args=["-pix_fmt", "yuv420p"])
    with writer.saving(fig, str(out), dpi=100):
        for k, (text, net) in enumerate(states):
            if k:  # cross-fade from the previous snapshot
                prev = states[k - 1][1]
                for i in range(int(fade_s * fps)):
                    a = (i + 1) / (fade_s * fps)
                    show(prev + a * (net - prev), states[k - 1][0])
                    writer.grab_frame(facecolor=DARK)
            for _ in range(int(hold_s * fps * (2 if k == len(states) - 1 else 1))):
                show(net, text)
                writer.grab_frame(facecolor=DARK)
    plt.close(fig)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    c = sp.add_parser("curve")
    c.add_argument("--tag", default="main")
    c.add_argument("--out", type=Path, required=True)
    sk = sp.add_parser("spikes")
    sk.add_argument("--variant", choices=["real", "shuffled"], default="real")
    sk.add_argument("--trained", action="store_true")
    sk.add_argument("--out", type=Path, required=True)
    b = sp.add_parser("brain")
    b.add_argument("runs", nargs="+", type=Path, help="1 or 2 .npz files from 'spikes'")
    b.add_argument("--labels", nargs="+", default=[""])
    b.add_argument("--title", default="One move, 150 ms inside a fruit-fly brain")
    b.add_argument("--out", type=Path, required=True)
    ch = sp.add_parser("changes")
    ch.add_argument("--variant", choices=["real", "shuffled"], default="real")
    ch.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if args.cmd == "changes":
        snap = data.ASSETS_DIR / "trained" / "snapshots"
        snaps = [(g, snap / f"weights_{args.variant}_g{g}.npz") for g in range(100, 700, 100)]
        print(changes_video(args.variant, args.out.expanduser(), [s for s in snaps if s[1].exists()]))
    elif args.cmd == "spikes":
        save_spikes(args.variant, args.trained, args.out)
    elif args.cmd == "brain":
        labels = args.labels if len(args.labels) == len(args.runs) else [""] * len(args.runs)
        print(brain_video(args.runs, labels, args.out.expanduser(), title=args.title))
    elif args.cmd == "curve":
        verdict = {}
        for v, before in (("real", 70), ("shuffled", 57)):  # untrained: M5 tournaments
            after = json.loads((data.RESULTS_DIR / f"m6_eval_weights_{v}_{args.tag}_vs_random.json").read_text())
            verdict[v] = (before, after["wins"])
        print(learning_curve_video(args.tag, args.out.expanduser(), verdict))


if __name__ == "__main__":
    main()
