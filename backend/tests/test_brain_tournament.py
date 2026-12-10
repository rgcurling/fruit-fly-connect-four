"""M5: degree-preserving shuffle, game loop and statistics."""

import numpy as np
import pytest

from brain import data
from brain.experiments.stats import fisher_two_sided, wilson
from brain.experiments.tournament import make_player, play_game


def tiny_connectome():
    rng = np.random.default_rng(0)
    n, m = 60, 400
    pre = rng.integers(0, n, m).astype(np.int32)
    post = rng.integers(0, n, m).astype(np.int32)
    keep = pre != post
    pre, post = pre[keep], post[keep]
    key = np.unique(pre.astype(np.int64) * n + post)
    pre, post = (key // n).astype(np.int32), (key % n).astype(np.int32)
    w = rng.choice([-3.0, -1.0, 1.0, 2.0, 5.0], len(pre))
    return data.Connectome(np.arange(n, dtype=np.int64), pre, post, w)


def test_shuffle_preserves_degrees_weights_and_signs():
    from brain.shuffle import shuffle_connectome

    c = tiny_connectome()
    s, stats = shuffle_connectome(c, seed=1)
    assert np.array_equal(s.pre, c.pre) and np.array_equal(s.weight, c.weight)  # sender keeps its weights/signs
    assert np.array_equal(np.bincount(s.post, minlength=60), np.bincount(c.post, minlength=60))
    assert stats["remaining_bad"] == 0
    assert not np.any(s.pre == s.post)
    assert len(np.unique(s.pre.astype(np.int64) * 60 + s.post)) == len(s.pre)  # no duplicate pairs
    assert stats["fraction_of_original_connections_kept"] < 0.5


def test_games_are_legal_and_reproducible():
    rnd = make_player("random")
    a = [play_game(rnd, rnd, g) for g in range(5)]
    b = [play_game(rnd, rnd, g) for g in range(5)]
    assert a == b  # string-seeded RNGs: same game id, same game
    assert len({tuple(m) for _, m in a}) > 1  # different game ids, different games
    for result, moves in a:
        assert result in ("first", "second", "draw") and 7 <= len(moves) <= 42


def test_heuristic_nearly_always_beats_random():
    # one-ply lookahead: random play can occasionally fork it (it loses game 1 moving second)
    heur, rnd = make_player("heuristic"), make_player("random")
    assert sum(play_game(heur, rnd, g)[0] == "first" for g in range(20)) >= 19
    assert sum(play_game(rnd, heur, g)[0] == "second" for g in range(20)) >= 18


def test_wilson_and_fisher():
    lo, hi = wilson(70, 100)
    assert 0.60 < lo < 0.61 and 0.78 < hi < 0.79
    assert wilson(0, 100)[0] == 0.0
    assert fisher_two_sided(50, 50, 50, 50) == pytest.approx(1.0)
    assert fisher_two_sided(70, 30, 51, 49) < 0.01
