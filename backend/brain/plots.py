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

STIMULUS_TITLES = {
    "olfactory50": "50 olfactory receptor neurons driven at 150 Hz",
    "sugar": "20 sugar-taste neurons driven at 150 Hz (Shiu et al. set)",
}


def raster(spikes: dict, conn, ann, path: Path, stimulus: str = "") -> Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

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
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)
    return path
