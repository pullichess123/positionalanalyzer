"""Judges each of the player's moves by how much it hurt their winning chances."""

import io
import math

import chess
import chess.pgn
from chess.engine import Cp, MateGiven

from puzzle_trainer.parser import base_seconds

# (label, expected points lost), worst first
LABELS = [("blunder", 0.20), ("mistake", 0.10), ("inaccuracy", 0.05)]
WINNING_CP = 300     # +3 or better still counts as winning after a missed mate
OPENING_MOVES = 10   # The opening lasts at most this many moves
ENDGAME_PIECES = 6   # An endgame has at most this many queens, rooks, bishops and knights


def expected_points(score):
    """Turn a score into winning chances from 0 (lost) to 1 (won). Equal is 0.5.

    This is Lichess's published formula, fitted to real games. Chess.com's own
    formula is not public. The curve is flat at the ends, so losing 3 pawns
    matters a lot in an equal position and very little at +12.
    """
    if score.is_mate():
        return 1.0 if score > Cp(0) else 0.0
    return 1 / (1 + math.exp(-0.00368208 * score.score()))


def label_move(before, after):
    """Return the label for a move, or None if it was fine. + is good for the player."""
    had_forced_mate = before.is_mate() and before > Cp(0)
    if had_forced_mate and after >= Cp(WINNING_CP):
        return None  # Missing a mate only matters if it lost the win
    lost = expected_points(before) - expected_points(after)
    for label, minimum in LABELS:
        if lost >= minimum:
            return label
    return None


def is_drawn(board):
    """True if the game has just ended in a draw. Stockfish isn't needed for these."""
    return (
        board.is_stalemate()
        or board.is_insufficient_material()
        or board.is_repetition(3)
        or board.is_fifty_moves()
    )


def game_phase(board):
    """Call a position an opening, middlegame or endgame, using simple fixed rules."""
    pieces = chess.popcount(board.occupied & ~board.pawns & ~board.kings)
    if pieces <= ENDGAME_PIECES:
        return "endgame"
    return "opening" if board.fullmove_number <= OPENING_MOVES else "middlegame"


def score_after(board, evaluate):
    """Score the position the player's move led to, where + is good for White."""
    if board.is_checkmate():
        return -MateGiven if board.turn == chess.WHITE else MateGiven
    return Cp(0) if is_drawn(board) else evaluate(board)[0]


def judge_moves(game, evaluate):
    """Return one dict for every move the player made in a stored game.

    `evaluate` is a function that takes a board and returns (score, best move),
    with + good for White. Tests pass in a fake one instead of using Stockfish.
    """
    player = chess.WHITE if game["color"] == "white" else chess.BLACK
    parsed = chess.pgn.read_game(io.StringIO(game["pgn"]))
    board = parsed.board()
    seconds_left = base_seconds(game["time_control"])
    judged = []

    for node in parsed.mainline():
        if board.turn != player:
            board.push(node.move)
            continue

        before, best_move = evaluate(board)
        row = {
            "game_url": game["url"],
            "move_number": board.fullmove_number,
            "fen": board.fen(),
            "played_move": node.move.uci(),
            "best_move": best_move.uci(),
            "phase": game_phase(board),
            "piece": chess.piece_name(board.piece_type_at(node.move.from_square)),
            "seconds_left": seconds_left,
        }
        board.push(node.move)
        after = score_after(board, evaluate)
        if player == chess.BLACK:
            before, after = -before, -after  # Now + is good for the player

        played_best = node.move == best_move
        row.update({
            "before_cp": before.score(),
            "before_mate": before.mate(),
            "after_cp": after.score(),
            "after_mate": after.mate(),
            "points_lost": max(0.0, expected_points(before) - expected_points(after)),
            "label": None if played_best else label_move(before, after),
        })
        judged.append(row)
        seconds_left = node.clock()  # What the player has left for their next move
    return judged
