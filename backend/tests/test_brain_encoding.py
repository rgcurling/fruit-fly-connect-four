"""Board encoders (M2): structure, state separation, mirror symmetry.

Needs the FlyWire data (see docs/BUILD_LOG.md); skipped otherwise.
"""

import random

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("brian2")

from brain import data, encoding  # noqa: E402
from brain.experiments.positions import random_position  # noqa: E402
from game.logic import COLS, FLY, ROWS, check_winner, count_pieces, create_board, get_legal_moves  # noqa: E402

pytestmark = pytest.mark.skipif(not data.CONNECTIVITY.exists(), reason="FlyWire data not downloaded")

SWAP = {"left": "right", "right": "left"}


@pytest.fixture(scope="module")
def conn():
    return data.load_connectome()


@pytest.fixture(scope="module", params=["pn", "visual", "vpn-channels", "vpn-brightness"])
def enc(request, conn):
    return encoding.build(request.param, conn)


@pytest.fixture(scope="module")
def boards():
    rng = random.Random(3)
    return [random_position(rng) for _ in range(25)]


def mirror_key(enc, conn):
    if enc.name == "pn":
        a = data.load_annotations().reindex(pd.Index(conn.root_ids))
        ct, side = a.cell_type.fillna("").to_numpy(), a.side.fillna("").to_numpy()
        return lambda n, swap: (ct[n], SWAP[side[n]] if swap else side[n])
    patch = enc.meta["patch_of"]
    return lambda n, swap: ((SWAP[patch[n][0]],) + patch[n][1:]) if swap else patch[n]


def test_every_slot_drives_neurons(enc):
    assert len(enc.slots) == ROWS * COLS * 3
    assert all(len(v) > 0 for v in enc.slots.values())


def test_three_states_distinguishable_in_every_cell(enc):
    """Per cell, the three states give three different input patterns."""
    for r in range(ROWS):
        for c in range(COLS):
            patterns = set()
            for state in encoding.STATES:
                v = np.zeros(len(enc.pool))
                v[enc.slots[(r, c, state)]] = enc.gain[state]
                patterns.add(v.tobytes())
            assert len(patterns) == 3, (r, c)


def test_empty_board_still_drives_input(enc):
    assert enc.rates(create_board()).sum() > 0


def test_mirror_board_gives_mirrored_input(enc, conn, boards):
    key = mirror_key(enc, conn)
    for b in boards:
        swapped = {key(n, True): x for n, x in zip(enc.pool, enc.rates(b))}
        mirrored = {key(n, False): x for n, x in zip(enc.pool, enc.rates(encoding.mirror(b)))}
        assert swapped == mirrored


def test_perspective(enc, boards):
    """Swapping who is 'own' changes the input unless the board is empty."""
    b = boards[0]
    assert not np.array_equal(enc.rates(b, FLY), enc.rates(b, -FLY))


def test_random_positions_are_legal_and_fly_to_move(boards):
    for b in boards:
        assert check_winner(b) is None
        assert get_legal_moves(b)
        assert count_pieces(b) % 2 == 1
