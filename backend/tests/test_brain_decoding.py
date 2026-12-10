"""Decoder logic (fast, synthetic) and the full connectome model (slow, needs data)."""

import random

import numpy as np
import pytest

from game.logic import COLS, FLY, create_board, drop_piece, get_legal_moves


def make_decoder():
    from brain.decoding import Decoder

    groups = [np.array([2 * c, 2 * c + 1]) for c in range(COLS)]
    return Decoder(groups, mu=np.full(COLS, 10.0), sd=np.full(COLS, 2.0), meta={})


def counts_with(group_totals):
    c = np.zeros(2 * COLS)
    for g, v in enumerate(group_totals):
        c[2 * g] = v
    return c


def test_decoder_picks_most_surprising_group():
    dec = make_decoder()
    col, scores, z = dec.choose(counts_with([10, 10, 10, 10, 18, 10, 10]), list(range(COLS)), random.Random(0))
    assert col == 4
    assert z[4] == pytest.approx(4.0)
    assert scores[4] == max(scores)


def test_decoder_masks_full_columns():
    dec = make_decoder()
    legal = [0, 1, 2, 3, 5, 6]  # column 4 is full
    col, scores, _ = dec.choose(counts_with([10, 10, 10, 12, 99, 10, 10]), legal, random.Random(0))
    assert col == 3
    assert scores[4] == 0.0
    assert all(0.0 < scores[c] < 1.0 for c in legal)


def test_decoder_tie_break_is_seeded_and_legal():
    dec = make_decoder()
    flat = counts_with([10] * COLS)
    picks = {dec.choose(flat, [1, 5], random.Random(s))[0] for s in range(30)}
    assert picks == {1, 5}
    assert dec.choose(flat, [1, 5], random.Random(7))[0] == dec.choose(flat, [1, 5], random.Random(7))[0]


def test_decoder_rejects_no_legal_moves():
    with pytest.raises(ValueError):
        make_decoder().choose(counts_with([10] * COLS), [], random.Random(0))


# --- full model ---------------------------------------------------------------

brain_data = pytest.importorskip("brain.data")
needs_data = pytest.mark.skipif(
    not brain_data.CONNECTIVITY.exists() or not brain_data.ANNOTATIONS.exists(),
    reason="FlyWire data not downloaded")


@pytest.fixture(scope="module")
def model():
    pytest.importorskip("brian2")
    from models.connectome import ConnectomeFlyModel
    return ConnectomeFlyModel()


@needs_data
def test_model_moves_are_legal_and_well_formed(model):
    from brain.experiments.positions import random_position

    rng = random.Random(11)
    for _ in range(5):
        b = random_position(rng)
        out = model.predict(b)
        legal = get_legal_moves(b)
        assert out.column in legal
        assert len(out.scores) == COLS
        assert all(out.scores[c] == 0.0 for c in range(COLS) if c not in legal)
        a = out.activity
        assert a.spikes >= a.neurons_fired > 0 and a.motor_spikes >= 0 and a.sim_time_ms == 150
        assert out.model == "connectome-flywire-v783" and "FlyWire v783" in out.notes


@needs_data
def test_model_full_column_never_chosen(model):
    b = create_board()
    player = FLY
    for _ in range(6):  # fill column 0
        b = drop_piece(b, 0, player)
        player = -player
    out = model.predict(b)
    assert out.column != 0 and out.scores[0] == 0.0


@needs_data
def test_model_same_board_same_move(model):
    b = drop_piece(create_board(), 3, 1)
    first, second = model.predict(b), model.predict(b)
    assert first.column == second.column and first.activity == second.activity


@needs_data
def test_model_rejects_full_board(model):
    full = [[1 if (r + c // 2) % 2 else -1 for c in range(COLS)] for r in range(6)]
    with pytest.raises(ValueError):
        model.predict(full)
