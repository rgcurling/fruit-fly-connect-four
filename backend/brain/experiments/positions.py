"""Random test positions shared by the experiments and tests."""

from __future__ import annotations

import random

from game.logic import HUMAN, check_winner, create_board, drop_piece, get_legal_moves


def random_position(rng: random.Random, max_pieces: int = 35):
    """A legal, unfinished position with the fly to move (human moved first)."""
    while True:
        n = rng.randrange(1, max_pieces + 1, 2)  # odd: fly to move
        board, player, ok = create_board(), HUMAN, True
        for _ in range(n):
            board = drop_piece(board, rng.choice(get_legal_moves(board)), player)
            player = -player
            if check_winner(board) is not None:
                ok = False
                break
        if ok and get_legal_moves(board):
            return board
