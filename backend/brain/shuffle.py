"""Degree-preserving shuffle of the connectome: the 'does the real wiring matter?' control.

Every connection keeps its presynaptic neuron, its synapse count and its sign
(sign comes from the presynaptic neuron's neurotransmitter, so it belongs to
the sender). Only *where it lands* is shuffled: the postsynaptic column of the
edge list is randomly permuted. That preserves, exactly, every neuron's number
of outgoing and incoming connections, the total synapse count, and each
neuron's outgoing weights and sign. What it destroys is who talks to whom.

Self-connections and duplicate (pre, post) pairs created by the permutation
are repaired by re-swapping their targets with random other connections until
none are left (or a small residue remains, reported).
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from brain import data

SHUFFLE_SEED = 783


def shuffle_connectome(conn: data.Connectome, seed: int = SHUFFLE_SEED,
                       max_rounds: int = 50) -> tuple[data.Connectome, dict]:
    rng = np.random.default_rng(seed)
    pre = conn.pre.astype(np.int64)
    post = conn.post[rng.permutation(conn.n_connections)].astype(np.int64)
    n = np.int64(conn.n_neurons)

    def bad_edges():
        key = pre * n + post
        _, first = np.unique(key, return_index=True)
        dup = np.ones(len(key), bool)
        dup[first] = False  # every repeat after the first occurrence
        return np.flatnonzero(dup | (pre == post))

    rounds, bad = 0, bad_edges()
    initial_bad = len(bad)
    while len(bad) and rounds < max_rounds:
        # Re-deal the targets of the bad edges plus as many distinct random
        # other edges. Permuting targets within one index set can never change
        # how many connections each neuron receives (no target lost or copied).
        others = np.setdiff1d(rng.choice(len(post), size=2 * len(bad), replace=False), bad)[: len(bad)]
        idx = np.concatenate([bad, others])
        post[idx] = post[idx][rng.permutation(len(idx))]
        bad = bad_edges()
        rounds += 1

    shuffled = replace(conn, post=post.astype(np.int32), version=f"{conn.version}-shuffled-{seed}")
    in_deg_same = np.array_equal(np.bincount(conn.post, minlength=conn.n_neurons),
                                 np.bincount(shuffled.post, minlength=conn.n_neurons))
    overlap = np.isin(pre * n + post, conn.pre.astype(np.int64) * n + conn.post.astype(np.int64)).mean()
    stats = {"seed": seed, "repair_rounds": rounds, "initially_bad": int(initial_bad),
             "remaining_bad": int(len(bad)), "in_degree_preserved": bool(in_deg_same),
             "out_degree_preserved": True,  # pre column untouched
             "fraction_of_original_connections_kept": float(overlap)}
    return shuffled, stats


_CACHE: dict = {}


def load_shuffled(seed: int = SHUFFLE_SEED) -> data.Connectome:
    if seed not in _CACHE:
        _CACHE[seed] = shuffle_connectome(data.load_connectome(), seed)[0]
    return _CACHE[seed]
