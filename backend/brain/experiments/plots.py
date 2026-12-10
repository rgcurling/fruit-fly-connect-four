"""Figures for the build log and the video."""

from __future__ import annotations

from pathlib import Path

import numpy as np

# Reference palette (light), first three categorical slots: validated all-pairs
SURFACE = "#fcfcfb"
INK, INK_2, GRID = "#0b0b0b", "#52514e", "#e4e3df"
OTHER, INPUT, OUTPUT = "#2a78d6", "#eb6834", "#1baf7a"  # blue, orange, aqua

BAND_ORDER = ["sensory", "ascending", "central", "optic", "visual_projection",
              "visual_centrifugal", "descending", "motor", "endocrine"]
OUTPUT_CLASSES = {"descending", "motor"}


def _pyplot():
    """Headless matplotlib (figures are written to files, never shown)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    return plt


def _style_axes(*axes) -> None:
    """House style: light surface, no top/right spines, recessive grid and ticks."""
    for ax in axes:
        ax.set_facecolor(SURFACE)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(GRID)
        ax.tick_params(colors=INK_2)


def _save(fig, path: Path) -> Path:
    import matplotlib.pyplot as plt
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)
    return path

STIMULUS_TITLES = {
    "olfactory50": "50 olfactory receptor neurons driven at 150 Hz",
    "sugar": "20 sugar-taste neurons driven at 150 Hz (Shiu et al. set)",
}


def raster(spikes: dict, conn, ann, path: Path, stimulus: str = "") -> Path:
    plt = _pyplot()

    i, t = spikes["i"], spikes["t"]
    inputs = set(int(x) for x in spikes["inputs"])
    duration = float(spikes["duration_ms"])
    active = np.unique(i)

    sc = ann["super_class"].reindex(conn.root_ids[active]).fillna("other").to_numpy()
    band = np.array([BAND_ORDER.index(s) if s in BAND_ORDER else len(BAND_ORDER) for s in sc])
    first = np.full(conn.n_neurons, np.inf)
    np.minimum.at(first, i, t)
    order = np.lexsort((first[active], band))  # by class band, then first spike time
    row_of = np.empty(conn.n_neurons, dtype=np.int64)
    row_of[active[order]] = np.arange(len(active))

    is_input = np.isin(i, list(inputs))
    is_output = np.isin(i, active[np.isin(sc, list(OUTPUT_CLASSES))])
    rows = row_of[i]

    fig, ax = plt.subplots(figsize=(12, 6.75), dpi=160, facecolor=SURFACE)
    ax.set_facecolor(SURFACE)
    ms = 2.0 if len(active) < 3000 else 1.0
    for mask, color, lab in [
        (~is_input & ~is_output, OTHER, "Other neurons"),
        (is_output, OUTPUT, "Descending / motor (output)"),
        (is_input, INPUT, "Stimulated inputs"),
    ]:
        ax.scatter(t[mask], rows[mask], s=ms, marker="|", linewidths=0.8, color=color,
                   label=f"{lab} ({len(np.unique(i[mask])):,})", rasterized=True)

    # class bands: light separators + labels on the left
    sorted_bands = band[order]
    for b in np.unique(sorted_bands):
        r = np.flatnonzero(sorted_bands == b)
        name = BAND_ORDER[b] if b < len(BAND_ORDER) else "other"
        ax.axhline(r[0] - 0.5, color=GRID, lw=0.6, zorder=0)
        if len(r) / len(active) > 0.025:
            ax.text(-2, (r[0] + r[-1]) / 2, f"{name.replace('_', ' ')} ({len(r):,})",
                    ha="right", va="center", fontsize=8, color=INK_2)

    ax.set_xlim(0, duration)
    ax.set_ylim(len(active), -1)
    ax.set_yticks([])
    ax.set_xlabel("Simulated time (ms)", color=INK_2)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=INK_2)
    ax.set_title(f"FlyWire v783 whole-brain LIF model: {STIMULUS_TITLES.get(stimulus, stimulus)}",
                 loc="left", color=INK, fontsize=12, pad=22)
    ax.text(0, 1.015, f"{len(active):,} of {conn.n_neurons:,} neurons spiked · {len(i):,} spikes · "
            f"{duration:.0f} ms · each tick is one spike, rows grouped by neuron class",
            transform=ax.transAxes, fontsize=9, color=INK_2)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.09), ncol=3, frameon=False,
              fontsize=9, markerscale=6, labelcolor=INK_2)
    fig.tight_layout()
    return _save(fig, path)


# --- M2: activity on real neuron positions -----------------------------------

PIECE = {0: "#ffffff", 1: "#eda100", -1: "#e34948"}  # empty, human (yellow), fly (red): the app's piece colours
ENCODER_TITLES = {"pn": "Smell encoder (olfactory projection neurons)",
                  "visual": "Vision encoder (R1-6 photoreceptors, brightness)",
                  "vpn-channels": "Vision encoder (visual projection neurons, feature channels)",
                  "vpn-brightness": "Vision encoder (visual projection neurons, brightness)"}


def _draw_board(ax, board):
    from matplotlib.patches import Circle, FancyBboxPatch

    ax.set_xlim(-0.6, 6.6); ax.set_ylim(5.6, -0.6); ax.set_aspect("equal"); ax.axis("off")
    ax.add_patch(FancyBboxPatch((-0.5, -0.5), 7, 6, boxstyle="round,pad=0.05,rounding_size=0.3",
                                fc="#2a4a7a", ec="none"))
    for r, row in enumerate(board):
        for c, v in enumerate(row):
            ax.add_patch(Circle((c, r), 0.38, fc=PIECE[int(v)], ec="none"))


def activity_on_positions(panels, bench, path: Path) -> Path:
    """Grid of panels (encoder x board): every neuron at its FlyWire position,
    front view; neurons that spiked coloured by spike count."""
    plt = _pyplot()
    from matplotlib.colors import LinearSegmentedColormap
    from brain import data as d

    pos = d.load_positions().reindex(bench.conn.root_ids)
    x = pos.pos_x.to_numpy() * d.VOXEL_NM[0] / 1000
    y = pos.pos_y.to_numpy() * d.VOXEL_NM[1] / 1000
    ok = ~np.isnan(x)
    cmap = LinearSegmentedColormap.from_list("seq", ["#9ec5f2", "#2a78d6", "#0d2f63"])

    encoders = list(dict.fromkeys(p[0] for p in panels))
    n_cols = len(panels) // len(encoders)
    fig, axes = plt.subplots(len(encoders), n_cols, figsize=(8 * n_cols, 4.6 * len(encoders)),
                             dpi=150, facecolor=SURFACE, squeeze=False)
    for k, (name, board, counts, res) in enumerate(panels):
        ax = axes[k // n_cols][k % n_cols]
        ax.set_facecolor(SURFACE)
        ax.scatter(x[ok], y[ok], s=0.15, c="#d9d8d3", lw=0, rasterized=True)
        inputs = np.zeros(len(x), bool); inputs[bench.enc[name].driven(board)] = True
        act = (counts > 0) & ok & ~inputs
        order = np.flatnonzero(act)[np.argsort(counts[act])]
        ax.scatter(x[order], y[order], s=2 + 6 * np.sqrt(counts[order]) / np.sqrt(counts.max()),
                   c=np.sqrt(counts[order]), cmap=cmap, lw=0, rasterized=True)
        inp = inputs & ok
        ax.scatter(x[inp], y[inp], s=2, c=INPUT, lw=0, rasterized=True)
        ax.set_aspect("equal"); ax.invert_yaxis(); ax.axis("off")
        ax.set_title(f"{ENCODER_TITLES.get(name, name)}: board {k % n_cols + 1}", loc="left",
                     fontsize=11, color=INK)
        ax.text(0, -0.02, f"{act.sum():,} non-input neurons spiked · {res.n_spikes:,} spikes in "
                f"{res.duration_ms:.0f} ms · orange = stimulated inputs ({inp.sum():,})",
                transform=ax.transAxes, fontsize=8, color=INK_2, va="top")
        inset = ax.inset_axes([0.0, 0.70, 0.16, 0.28])
        _draw_board(inset, board)
    fig.suptitle("Same brain, two Connect Four positions: FlyWire v783 neurons at their real positions "
                 "(front view), shaded by spike count", x=0.01, ha="left", fontsize=12, color=INK)
    fig.tight_layout()
    return _save(fig, path)


# --- M3: what moves does the brain make? --------------------------------------

def _binom_p(k: int, n: int, p: float) -> float:
    """Two-sided exact binomial p-value (chance rate = mean over positions; approximate)."""
    from math import comb
    pk = [comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(n + 1)]
    return min(1.0, sum(x for x in pk if x <= pk[k] + 1e-12))


def m3_summary(res: dict, path: Path) -> Path:
    """Left: columns chosen over N positions vs random. Right: behaviour rates vs chance."""
    plt = _pyplot()

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 5.2), dpi=160, facecolor=SURFACE,
                                 gridspec_kw={"width_ratios": [1.15, 1]})
    _style_axes(a1, a2)

    cols = np.arange(len(res["column_counts"]))
    a1.bar(cols, res["column_counts"], width=0.62, color=OTHER, label="Fly brain")
    a1.scatter(cols, res["column_counts_random_expected"], marker="_", s=900, color=INK, lw=2,
               label="Random legal move (expected)", zorder=3)
    for c, v in zip(cols, res["column_counts"]):
        a1.text(c, v + 1, str(v), ha="center", va="bottom", fontsize=9, color=INK_2)
    a1.set_xticks(cols, [f"col {c}" for c in cols])
    a1.set_ylabel("Times chosen", color=INK_2)
    a1.set_title(f"Columns chosen over {res['positions']} random positions "
                 f"({res['illegal_moves']} illegal)", loc="left", color=INK, fontsize=11)
    a1.set_ylim(0, max(res["column_counts"]) * 1.25)
    a1.legend(frameon=False, fontsize=9, labelcolor=INK_2, loc="upper left")

    items = [("Same move, new random seed", res["consistency_other_seed"]),
             ("Mirrored board -> mirrored move", res["mirror_equivariance"]),
             ("Takes a winning move", res["take_win"]),
             ("Blocks the opponent's win", res["block_loss"])]
    y = np.arange(len(items))[::-1]
    a2.barh(y, [100 * v["rate"] for _, v in items], height=0.55, color=OTHER, label="Fly brain")
    a2.scatter([100 * v["chance"] for _, v in items], y, marker="|", s=500, color=INK, lw=2,
               label="Random play", zorder=3)
    for yy, (_, v) in zip(y, items):
        a2.text(100 * max(v["rate"], v["chance"]) + 2, yy,
                f"{100 * v['rate']:.0f}%  (random {100 * v['chance']:.0f}%, n={v['n']}, "
                f"p={_binom_p(round(v['rate'] * v['n']), v['n'], v['chance']):.2g})",
                va="center", fontsize=9, color=INK_2)
    a2.set_yticks(y, [k for k, _ in items], color=INK)
    a2.set_xlim(0, 115)
    a2.set_xlabel("% of positions", color=INK_2)
    a2.set_title("Behaviour vs chance", loc="left", color=INK, fontsize=11)
    a2.legend(frameon=False, fontsize=9, labelcolor=INK_2, loc="upper center",
              bbox_to_anchor=(0.4, -0.13), ncol=2)
    fig.suptitle("M3: FlyWire v783 brain plays Connect Four (fixed wiring, no training)",
                 x=0.01, ha="left", color=INK, fontsize=12)
    fig.tight_layout()
    return _save(fig, path)


# --- M5: tournament ------------------------------------------------------------

M5_ORDER = [("heuristic-vs-random", "Heuristic bot vs random"),
            ("connectome-vs-random", "Real fly brain vs random"),
            ("shuffled-vs-random", "Shuffled-wiring brain vs random"),
            ("habit-vs-random", "Column habit only vs random"),
            ("random-vs-random", "Random vs random"),
            ("connectome-vs-heuristic", "Real fly brain vs heuristic bot")]


def m5_results(rows: dict, path: Path) -> Path:
    """Left: win rate with 95% CI per match-up. Right: how the subject's wins were made."""
    plt = _pyplot()

    items = [(k, lab) for k, lab in M5_ORDER if k in rows]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(13.5, 5.4), dpi=160, facecolor=SURFACE,
                                 gridspec_kw={"width_ratios": [1.35, 1]})
    _style_axes(a1, a2)

    y = np.arange(len(items))[::-1]
    # neutral on the left so colour only means "line direction" (right panel)
    hi = {"connectome-vs-random": INK_2, "shuffled-vs-random": INK_2}
    for yy, (k, lab) in zip(y, items):
        r = rows[k]
        rate, (lo, up) = r["win"] / r["games"], r["win_ci95"]
        a1.barh(yy, 100 * rate, height=0.6, color=hi.get(k, "#c9c7bf"))
        a1.plot([100 * lo, 100 * up], [yy, yy], color=INK, lw=1.6, solid_capstyle="butt")
        a1.text(100 * up + 2, yy, f"{r['win']}/{r['games']}", va="center", fontsize=9, color=INK_2)
    a1.axvline(50, color=GRID, lw=1, zorder=0)
    a1.set_yticks(y, [lab for _, lab in items], color=INK, fontsize=9.5)
    a1.set_xlim(0, 112)
    a1.set_xlabel("Win rate of the first-named player, % (bar = 95% CI)", color=INK_2)
    real_shuf = rows.get("_connectome-vs-random_vs_shuffled-vs-random", {}).get("fisher_p")
    real_rand = rows.get("_connectome-vs-random_vs_random-vs-random", {}).get("fisher_p")
    a1.set_title(f"100 games each, half moving first. Real vs random baseline p = {real_rand:.2g}; "
                 f"real vs shuffled p = {real_shuf:.2g}", loc="left", color=INK, fontsize=10)

    keys = [k for k, _ in items if k not in ("connectome-vs-heuristic",)]
    labs = [dict(M5_ORDER)[k].replace(" vs random", "") for k in keys]
    yy2 = np.arange(len(keys))[::-1]
    left = np.zeros(len(keys))
    for kind, col in (("vertical", OTHER), ("horizontal", OUTPUT), ("diagonal", INPUT)):
        vals = np.array([rows[k]["subject_wins_by_line"][kind] for k in keys])
        a2.barh(yy2, vals, left=left, height=0.6, color=col, label=kind, edgecolor=SURFACE, lw=1.5)
        left += vals
    for yv, k in zip(yy2, keys):
        rep = rows[k].get("repeats_own_previous_column")
        a2.text(left[list(yy2).index(yv)] + 1.5, yv, f"repeats own column {100 * rep:.0f}%",
                va="center", fontsize=8.5, color=INK_2)
    a2.set_yticks(yy2, labs, color=INK, fontsize=9.5)
    a2.set_xlim(0, 150)
    a2.set_xlabel("Wins by line direction", color=INK_2)
    a2.set_title("How they win (vs random)", loc="left", color=INK, fontsize=10)
    a2.legend(frameon=False, fontsize=9, labelcolor=INK_2, loc="upper center",
              bbox_to_anchor=(0.45, -0.13), ncol=3)
    fig.suptitle("M5: the untrained FlyWire brain beats random play by stacking columns, "
                 "and loses every game to a simple bot", x=0.01, ha="left", color=INK, fontsize=12)
    fig.tight_layout()
    return _save(fig, path)


def m6_learning(runs: dict, scales: dict, path: Path, title: str) -> Path:
    """Left: greedy win rate vs random during training (95% CI band), real vs shuffled.
    Right: distribution of the learned strength factors on the plastic synapses."""
    plt = _pyplot()
    from brain.experiments.stats import wilson

    colors = {"real": OTHER, "shuffled": INPUT}
    labels = {"real": "Real FlyWire wiring", "shuffled": "Shuffled wiring (control)"}
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(13.5, 5.2), dpi=160, facecolor=SURFACE,
                                 gridspec_kw={"width_ratios": [1.4, 1]})
    _style_axes(a1, a2)

    for v, curve in runs.items():
        x = np.array([c["after_games"] for c in curve])
        k = np.array([c["wins"] for c in curve])
        n = np.array([c["games"] for c in curve])
        ci = np.array([wilson(int(a), int(b)) for a, b in zip(k, n)])
        a1.fill_between(x, 100 * ci[:, 0], 100 * ci[:, 1], color=colors[v], alpha=0.12, lw=0)
        a1.plot(x, 100 * k / n, color=colors[v], lw=2, marker="o", ms=8, mec=SURFACE, mew=2,
                label=f"{labels[v]} ({n[0]} games per point)")
        a1.annotate(f"{k[-1]}/{n[-1]}", (x[-1], 100 * k[-1] / n[-1]), textcoords="offset points",
                    xytext=(8, 0), va="center", fontsize=9, color=INK_2)
    a1.axhline(50, color=GRID, lw=1, zorder=0)
    a1.set_ylim(0, 105)
    a1.set_xlabel("Training games played", color=INK_2)
    a1.set_ylabel("Wins vs random play, % (app readout, no exploration)", color=INK_2)
    a1.set_title("Learning curve (band = 95% CI)", loc="left", color=INK, fontsize=10)
    a1.legend(frameon=False, fontsize=9, labelcolor=INK_2, loc="lower right")

    bins = np.linspace(0, 4, 81)
    for v, s in scales.items():
        moved = s[np.abs(s - 1) > 0.01]
        a2.hist(moved, bins=bins, color=colors[v], alpha=0.55 if len(scales) > 1 else 0.9,
                label=f"{labels[v]}: {len(moved):,} of {len(s):,} changed >1%")
    a2.axvline(1, color=INK_2, lw=1, ls=(0, (3, 3)))
    a2.set_yscale("log")
    a2.set_ylim(0.7, 3e5)  # headroom so the legend clears the tallest bar
    a2.set_xlabel("Learned strength x connectome synapse count (1 = unchanged)", color=INK_2)
    a2.set_ylabel("Synapses onto readout neurons", color=INK_2)
    a2.set_title("What changed: only these synapses, sign kept", loc="left", color=INK, fontsize=10)
    a2.legend(frameon=False, fontsize=8.5, labelcolor=INK_2, loc="upper right")
    fig.suptitle(title, x=0.01, ha="left", color=INK, fontsize=12)
    fig.tight_layout()
    return _save(fig, path)
