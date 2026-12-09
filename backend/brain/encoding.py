"""Board -> brain: turn a Connect Four position into Poisson input rates.

Every encoder has a fixed ``pool`` of input neurons (simulation indices) and
returns one rate per pool neuron. A *slot* is (row, col, state) with state in
empty / own / opp; ``slots[slot]`` are the pool positions that slot drives and
``gain[state]`` scales the encoder's base rate. Every cell is driven in every
state (empty included), so an empty board still produces input.

* ``pn``: a different glomerulus per slot ("the board is a smell"). States are
  told apart by *which* neurons fire.
* ``visual``: the same retinotopic patch per cell for all states, with a
  three-level brightness code ("the fly sees the board in grey-scale"). States
  are told apart by *how fast* the patch fires.

Left-right mirror symmetry: mirroring the board (column c <-> 6 - c) drives the
left-right mirror image of the input (hemisphere or eye swap), so a
mirror-symmetric brain would answer a mirrored board with mirrored activity.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Tuple

import numpy as np
import pandas as pd

from game.logic import COLS, EMPTY, FLY, ROWS

from brain import data

STATES = ("empty", "own", "opp")
CENTER = COLS // 2
Slot = Tuple[int, int, str]  # (row, col, state)


def cell_states(board: Sequence[Sequence[int]], player: int = FLY) -> List[List[str]]:
    """Board from ``player``'s point of view: 'empty' / 'own' / 'opp' per cell."""
    def s(v: int) -> str:
        return "empty" if v == EMPTY else ("own" if v == player else "opp")
    return [[s(v) for v in row] for row in board]


def mirror(board: Sequence[Sequence[int]]) -> List[List[int]]:
    return [list(row)[::-1] for row in board]


@dataclass
class Encoder:
    name: str
    description: str
    pool: np.ndarray  # simulation indices of every neuron this encoder may drive
    slots: Dict[Slot, np.ndarray]  # slot -> positions in ``pool``
    rate_hz: float  # base rate
    gain: Dict[str, float]  # state -> multiplier on rate_hz
    meta: dict = field(default_factory=dict)

    def rates(self, board: Sequence[Sequence[int]], player: int = FLY,
              rate_hz: float | None = None) -> np.ndarray:
        base = self.rate_hz if rate_hz is None else rate_hz
        r = np.zeros(len(self.pool))
        states = cell_states(board, player)
        for row in range(ROWS):
            for col in range(COLS):
                s = states[row][col]
                r[self.slots[(row, col, s)]] = base * self.gain[s]
        return r

    def driven(self, board, player: int = FLY) -> np.ndarray:
        """Simulation indices of the neurons this board drives (any rate > 0)."""
        return self.pool[self.rates(board, player) > 0]


def _annotated(conn: data.Connectome, with_pos: bool = False) -> pd.DataFrame:
    a = data.load_annotations().reindex(pd.Index(conn.root_ids, name="root_id"))
    a["idx"] = np.arange(conn.n_neurons)
    if with_pos:
        a = a.join(data.load_positions(), how="left")
    return a


# --- Option A: olfactory projection neurons ----------------------------------

def pn_encoder(conn: data.Connectome, rate_hz: float = 50.0, seed: int = 0) -> Encoder:
    """One glomerulus (uniglomerular PN cell type) per slot: 'the board is a smell'.

    Cell (r, c) with c < 3 drives the LEFT PN of its type; the mirror cell
    (r, 6 - c) drives the RIGHT PN of the same type; centre-column cells drive
    both. 18 mirror pairs x 3 + 6 centre cells x 3 = 72 types: the 69 bilateral
    uniglomerular types plus the 3 smallest bilateral multiglomerular types.
    One PN per type per side (the one with the most output synapses), so every
    slot delivers the same drive. Type -> slot is a seeded random permutation:
    there is no natural ordering of smells.
    """
    a = _annotated(conn)
    out_syn = np.bincount(conn.pre, weights=np.abs(conn.weight), minlength=conn.n_neurons)
    a["out_syn"] = out_syn
    pn = a[(a.cell_class == "ALPN") & a.side.isin(["left", "right"]) & a.cell_type.notna()]
    per_side = pn.groupby(["cell_type", "side"]).size().unstack(fill_value=0)
    bilateral = per_side[(per_side.get("left", 0) > 0) & (per_side.get("right", 0) > 0)]
    sub = pn.drop_duplicates("cell_type").set_index("cell_type").cell_sub_class.fillna("").astype(str)
    uni = sorted(t for t in bilateral.index if "uniglomerular" in sub.get(t, ""))
    multi = bilateral.loc[[t for t in bilateral.index if t not in uni]].sum(axis=1).sort_values()
    need = (ROWS * CENTER + ROWS) * len(STATES)  # 72
    types = uni + list(multi.index[: max(0, need - len(uni))])
    if len(types) < need:
        raise RuntimeError(f"only {len(types)} bilateral PN types, need {need}")
    types = [str(t) for t in np.random.default_rng(seed).permutation(types[:need])]

    best = pn.sort_values("out_syn", ascending=False).groupby(["cell_type", "side"]).idx.first()
    slot_neurons: Dict[Slot, np.ndarray] = {}
    k = 0
    for row in range(ROWS):
        for col in range(CENTER + 1):
            for state in STATES:
                t = types[k]; k += 1
                left, right = best[(t, "left")], best[(t, "right")]
                if col == CENTER:
                    slot_neurons[(row, col, state)] = np.array([left, right])
                else:
                    slot_neurons[(row, col, state)] = np.array([left])
                    slot_neurons[(row, COLS - 1 - col, state)] = np.array([right])
    return _finish("pn", "Olfactory projection neurons: one glomerulus per (cell, state), "
                   "left/right PN for mirror cells", slot_neurons, rate_hz,
                   {"empty": 1.0, "own": 1.0, "opp": 1.0}, {"types": types})


# --- Option B: retinotopic R1-6 photoreceptors, brightness code --------------

# Relative brightness as a fly would see the pieces: flies are nearly blind to
# red (>600 nm) and yellow reflects strongly where R1-6 are sensitive. Empty is
# lowest so pieces stand out. This ordering is a modelling choice, not a measurement.
VISUAL_GAIN = {"empty": 0.25, "own": 0.6, "opp": 1.0}  # own = fly's red, opp = human's yellow


def _grid(u: np.ndarray, v: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Equal-count 6 x 7 grid on a curved sheet: rows by v-quantile, then
    columns by u-quantile *within each row* (so no cell is empty)."""
    row = np.minimum((np.argsort(np.argsort(v)) * ROWS) // len(v), ROWS - 1)
    col = np.zeros(len(u), dtype=int)
    for r in range(ROWS):
        m = np.flatnonzero(row == r)
        col[m] = np.minimum((np.argsort(np.argsort(u[m])) * COLS) // len(m), COLS - 1)
    return row, col


MEDULLA_COLUMNAR = ("Mi1", "Mi4", "Mi9", "Tm1", "Tm2", "Tm3")  # one cell per column, cell body above it


def _lamina_sheet(conn: data.Connectome):
    """R1-6 photoreceptors with eye-local sheet coordinates (see :func:`_sheet`)."""
    return _sheet(conn, ("R1-6",))


def _sheet(conn: data.Connectome, types):
    """Neurons of ``types`` with eye-local sheet coordinates from their positions.

    Returns (idx, side, u, v). The right eye is mirrored into the left eye's
    frame. Each eye gets its own PCA (the two eyes are not perfectly mirror-
    aligned in the volume): v = the in-plane axis closest to FlyWire y
    (+v = ventral), u = the other, signed to point along +z. Same conventions
    for both eyes, so the right eye's map is the mirror of the left's.
    """
    a = _annotated(conn, with_pos=True)
    pr = a[a.cell_type.isin(list(types)) & a.side.isin(["left", "right"]) & a.pos_x.notna()]
    xyz = pr[["pos_x", "pos_y", "pos_z"]].to_numpy() * data.VOXEL_NM
    sides = pr.side.to_numpy()
    x_mid = (xyz[sides == "left", 0].mean() + xyz[sides == "right", 0].mean()) / 2
    u = np.zeros(len(pr)); v = np.zeros(len(pr))
    for side in ("left", "right"):
        m = sides == side
        p = xyz[m].copy()
        if side == "right":
            p[:, 0] = 2 * x_mid - p[:, 0]
        p -= p.mean(axis=0)
        _, _, vt = np.linalg.svd(p, full_matrices=False)
        dv = int(np.argmax(np.abs(vt[:2, 1])))
        v_axis = vt[dv] * np.sign(vt[dv, 1])
        u_axis = vt[1 - dv] * (np.sign(vt[1 - dv, 2]) or 1.0)
        u[m], v[m] = p @ u_axis, p @ v_axis
    return pr.idx.to_numpy(), sides, u, v


def _patch_slots(idx, sides, u, v, channel=None):
    """Cut each eye into 6 x 7 equal-count patches; build slot -> neurons.

    ``channel`` None: every state uses the whole patch (rate code).
    ``channel`` array of 0/1/2: state k uses the patch's channel-k neurons,
    subsampled to the same count per patch (which-neuron code).
    The right eye's patches map to mirrored board columns.
    """
    slot_neurons: Dict[Slot, List[np.ndarray]] = {}
    counts, patch_of = [], {}
    for side in ("left", "right"):
        m = sides == side
        row, c_eye = _grid(u[m], v[m])
        ids = idx[m]
        ch = None if channel is None else channel[m]
        for r in range(ROWS):
            for ce in range(COLS):
                inp = (row == r) & (c_eye == ce)
                col = ce if side == "left" else COLS - 1 - ce
                if ch is None:
                    groups = [ids[inp]] * len(STATES)
                else:
                    groups = [np.sort(ids[inp & (ch == k)]) for k in range(len(STATES))]
                    n = min(len(g) for g in groups)
                    groups = [g[:n] for g in groups]
                counts.append(len(groups[0]))
                for k, (state, g) in enumerate(zip(STATES, groups)):
                    slot_neurons.setdefault((r, col, state), []).append(g)
                    # (side, row, eye column[, channel]): the mirror partner swaps side only
                    tag = (side, r, ce) if ch is None else (side, r, ce, k)
                    patch_of.update({int(x): tag for x in g})
    return {k: np.concatenate(x) for k, x in slot_neurons.items()}, counts, patch_of


def visual_encoder(conn: data.Connectome, rate_hz: float = 100.0) -> Encoder:
    """'The fly sees the board' at the eye: R1-6 photoreceptors, 6 x 7 patches per eye.

    Every patch fires at a rate set by what is in its board cell (VISUAL_GAIN).
    R7/R8 are not used: their FlyWire positions are scattered along the axon
    and do not give a usable retinotopic map (see build log, M2). Rows follow
    the dorsal-ventral axis (row 0 = dorsal). The right eye sees the board
    mirrored in its own frame, so mirroring the board swaps what the eyes see.
    """
    idx, sides, u, v = _lamina_sheet(conn)
    slots, counts, patch_of = _patch_slots(idx, sides, u, v)
    return _finish("visual", "R1-6 photoreceptors, retinotopic 6x7 patches per eye, "
                   "brightness code (empty dim < fly red < human yellow)",
                   slots, rate_hz, dict(VISUAL_GAIN),
                   {"neurons_per_patch_per_eye": counts, "patch_of": patch_of})


# --- Option C: visual projection neurons, connectome-derived retinotopy ------

VPN_PATTERN = r"^(LC|LPLC)\d"  # lobula / lobula-plate columnar projection neurons


_RETINOTOPY: dict = {}


def retinotopy(conn: data.Connectome, iterations: int = 8):
    """Eye-local (u, v) for every visual neuron, propagated through the wiring.

    Seeds: the medulla's columnar neurons (MEDULLA_COLUMNAR) get sheet
    coordinates from their own positions. Seeding at the eye (R1-6) fails: the
    left lamina's ventral half does not pass a map on in FlyWire (build log,
    M2). Every other optic-lobe or visual projection neuron repeatedly takes
    the synapse-weighted (|weight|) mean of its same-side presynaptic partners'
    coordinates; seeds stay fixed. After a
    few iterations neurons several synapses from the eye inherit where they
    "look". Returns (u, v) arrays over all neurons, NaN where undefined.
    """
    key = (id(conn), iterations)
    if key in _RETINOTOPY:
        return _RETINOTOPY[key]
    a = _annotated(conn)
    side = a.side.fillna("").to_numpy()
    sc = a.super_class.fillna("").to_numpy()
    visual = np.isin(sc, ["optic", "visual_projection", "sensory"]) & np.isin(side, ["left", "right"])
    idx, sides, u0, v0 = _sheet(conn, MEDULLA_COLUMNAR)
    U = np.full(conn.n_neurons, np.nan); V = U.copy()
    U[idx], V[idx] = u0, v0
    fixed = np.zeros(conn.n_neurons, bool); fixed[idx] = True
    e = visual[conn.pre] & visual[conn.post] & (side[conn.pre] == side[conn.post])
    pre, post, w = conn.pre[e], conn.post[e], np.abs(conn.weight[e])
    for _ in range(iterations):
        has = ~np.isnan(U[pre])
        wsum = np.bincount(post[has], weights=w[has], minlength=conn.n_neurons)
        su = np.bincount(post[has], weights=w[has] * U[pre[has]], minlength=conn.n_neurons)
        sv = np.bincount(post[has], weights=w[has] * V[pre[has]], minlength=conn.n_neurons)
        upd = (wsum > 0) & ~fixed
        U[upd], V[upd] = su[upd] / wsum[upd], sv[upd] / wsum[upd]
    _RETINOTOPY[key] = (U, V)
    return U, V


def vpn_encoder(conn: data.Connectome, rate_hz: float = 50.0, code: str = "channels") -> Encoder:
    """'The fly sees the board' one level up: LC/LPLC visual projection neurons.

    These are the optic lobe's outputs to the central brain (feature detectors
    for small objects, looming, etc.), so their activity can reach descending
    neurons; photoreceptor input does not get past the medulla in this model
    (build log, M2). Retinotopy is inherited through the connectome
    (:func:`retinotopy`); each eye is cut into 6 x 7 equal-count patches.

    code="channels": the LC/LPLC cell types are split into three families
    (balanced by neuron count, alphabetical greedy) and state k drives family k
    in that cell's patch; the three states fire *different* feature detectors.
    code="brightness": the whole patch fires at VISUAL_GAIN[state] x rate.
    """
    a = _annotated(conn)
    U, V = retinotopy(conn)
    is_vpn = a.cell_type.fillna("").astype(str).str.match(VPN_PATTERN).to_numpy()
    ok = is_vpn & a.side.isin(["left", "right"]).to_numpy() & ~np.isnan(U)
    idx = np.flatnonzero(ok)
    sides = a.side.to_numpy()[idx]
    channel, gain = None, dict(VISUAL_GAIN)
    if code == "channels":
        types = a.cell_type.to_numpy()[idx]
        sizes = pd.Series(types).value_counts()
        fam, load = {}, [0, 0, 0]
        for t in sorted(sizes.index, key=lambda t: (-sizes[t], t)):  # greedy balance
            k = int(np.argmin(load)); fam[t] = k; load[k] += sizes[t]
        channel = np.array([fam[t] for t in types])
        gain = {s: 1.0 for s in STATES}
    elif code != "brightness":
        raise ValueError(code)
    slots, counts, patch_of = _patch_slots(idx, sides, U[idx], V[idx], channel)
    desc = ("LC/LPLC visual projection neurons, connectome-derived retinotopy, 6x7 patches per eye; "
            + ("state = which feature-detector family fires" if code == "channels"
               else "brightness code"))
    return _finish(f"vpn-{code}", desc, slots, rate_hz, gain,
                   {"neurons_per_patch_per_eye": counts, "patch_of": patch_of,
                    "families": None if channel is None else {str(t): int(f) for t, f in fam.items()}})


def _finish(name, description, slot_neurons, rate_hz, gain, meta) -> Encoder:
    pool = np.unique(np.concatenate(list(slot_neurons.values()))).astype(np.int32)
    pos_of = {int(n): i for i, n in enumerate(pool)}
    slots = {k: np.array([pos_of[int(n)] for n in v], dtype=np.int64) for k, v in slot_neurons.items()}
    return Encoder(name, description, pool, slots, rate_hz, gain, meta)


def build(name: str, conn: data.Connectome, rate_hz: float | None = None) -> Encoder:
    kw = {} if rate_hz is None else {"rate_hz": rate_hz}
    if name == "pn":
        return pn_encoder(conn, **kw)
    if name == "visual":
        return visual_encoder(conn, **kw)
    if name.startswith("vpn"):
        return vpn_encoder(conn, code=name.split("-", 1)[1] if "-" in name else "channels", **kw)
    raise ValueError(f"unknown encoder {name!r}")
