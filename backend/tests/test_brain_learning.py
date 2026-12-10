"""M6: the plasticity rule touches only synapses onto readout neurons, keeps signs and bounds."""

import numpy as np
import pytest

from brain import data
from brain.decoding import Decoder
from brain.plasticity import SCALE_MAX, Plasticity, softmax


def tiny():
    rng = np.random.default_rng(0)
    n = 40
    pre = rng.integers(0, n, 300).astype(np.int32)
    post = rng.integers(0, n, 300).astype(np.int32)
    w = rng.choice([-2.0, -1.0, 1.0, 3.0], 300)
    conn = data.Connectome(np.arange(n, dtype=np.int64), pre, post, w)
    groups = [np.array([30 + g]) for g in range(7)]
    dec = Decoder(groups, np.zeros(7), np.ones(7), {})
    return conn, dec


def test_plastic_set_is_exactly_the_inputs_to_readout_neurons():
    conn, dec = tiny()
    pl = Plasticity(conn, dec)
    assert set(pl.idx) == set(np.flatnonzero(conn.post >= 30)[conn.post[conn.post >= 30] < 37])
    assert np.all(pl.group == conn.post[pl.idx] - 30)


def test_eligibility_follows_policy_gradient_signs():
    conn, dec = tiny()
    pl = Plasticity(conn, dec)
    counts = np.ones(conn.n_neurons)
    legal = [0, 1, 2, 3, 4, 5, 6]
    p = softmax(np.zeros(7), legal, 1.0)
    e = pl.eligibility(counts, legal, chosen=2, p=p)
    chosen, other = pl.group == 2, pl.group != 2
    # excitatory onto the chosen group: positive; inhibitory onto it: negative (inhibit it less)
    assert np.all(e[chosen & (pl.sign > 0)] > 0) and np.all(e[chosen & (pl.sign < 0)] < 0)
    assert np.all(e[other & (pl.sign > 0)] < 0)


def test_update_keeps_sign_and_bounds():
    conn, dec = tiny()
    pl = Plasticity(conn, dec)
    rng = np.random.default_rng(1)
    for _ in range(200):
        pl.update(rng.normal(size=len(pl.idx)), advantage=rng.choice([-1.0, 1.0]), eta=0.5)
    w = pl.weights()
    assert np.all((w == 0) | (np.sign(w) == pl.sign))
    assert pl.scale.min() >= 0 and pl.scale.max() <= SCALE_MAX


def test_save_load_roundtrip(tmp_path):
    conn, dec = tiny()
    pl = Plasticity(conn, dec)
    pl.scale[:] = np.linspace(0, 2, len(pl.idx))
    pl.save(tmp_path / "w.npz", {"games": 3})
    other = Plasticity(conn, dec)
    assert other.load(tmp_path / "w.npz") == {"games": 3}
    assert np.allclose(other.scale, pl.scale, atol=1e-6)


def test_softmax_ignores_illegal_columns():
    p = softmax(np.array([5.0, 0, 0, 0, 0, 0, 9.0]), [0, 1, 2], 1.0)
    assert p[6] == 0 and p[3:].sum() == 0 and p.sum() == pytest.approx(1.0) and p.argmax() == 0


def test_training_game_alternates_turns():
    """Regression: the M6 pilot never switched turns (one side played every move)."""
    from types import SimpleNamespace
    from brain.experiments.training import Trainer
    from game.logic import FLY, HUMAN

    conn, dec = tiny()
    tr = Trainer.__new__(Trainer)
    tr.variant, tr.tau = "test", 1.0
    calls = []

    def simulate(board, player, seed=None):
        calls.append(player)
        return None, np.zeros(conn.n_neurons)
    tr.pol = SimpleNamespace(simulate=simulate, decoder=dec)
    tr.plastic = Plasticity(conn, dec)
    tr.opp = lambda b, p, g: (calls.append(("opp", p)), next(c for c in range(7) if b[0][c] == 0))[1]
    for g, fly_side in ((0, HUMAN), (1, FLY)):
        calls.clear()
        _, elig, moves = tr.play_training_game(g)
        fly_moves = [c for c in calls if c == fly_side]
        opp_moves = [c for c in calls if isinstance(c, tuple)]
        assert len(fly_moves) == len(elig) and len(fly_moves) + len(opp_moves) == len(moves)
        assert abs(len(fly_moves) - len(opp_moves)) <= 1 and len(opp_moves) > 0 and len(fly_moves) > 0
        assert all(p == -fly_side for _, p in opp_moves)
