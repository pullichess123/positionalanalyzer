"""Decides which of the player's moves were mistakes."""

import io

import chess
import chess.pgn
from chess.engine import Cp

MISTAKE_CP = 150  # Losing 1.5 pawns or more is a mistake
WINNING_CP = 300  # +3 or better still counts as winning
MATE_CP = 10_000  # A forced mate is worth 100 pawns when comparing it with a score


def is_mistake(before, after):
    """Compare two scores, where + is good for the player."""
    had_forced_mate = before.is_mate() and before > Cp(0)
    if had_forced_mate:
        return after < Cp(WINNING_CP)  # Missing a mate only matters if it lost the win
    lost = before.score(mate_score=MATE_CP) - after.score(mate_score=MATE_CP)
    return lost >= MISTAKE_CP


def is_drawn(board):
    """True if the game has just ended in a draw. Stockfish isn't needed for these."""
    return (
        board.is_stalemate()
        or board.is_insufficient_material()
        or board.is_repetition(3)
        or board.is_fifty_moves()
    )


def find_mistakes(game, evaluate):
    """Return the player's mistakes in one stored game.

    `evaluate` is a function that takes a board and returns (score, best move),
    with + good for White. Tests pass in a fake one instead of using Stockfish.
    """
    player = chess.WHITE if game["color"] == "white" else chess.BLACK
    parsed = chess.pgn.read_game(io.StringIO(game["pgn"]))
    board = parsed.board()
    mistakes = []

    for move in parsed.mainline_moves():
        if board.turn != player:
            board.push(move)
            continue

        fen, move_number = board.fen(), board.fullmove_number
        before, best_move = evaluate(board)
        board.push(move)
        if move == best_move or board.is_checkmate():
            continue
        after = Cp(0) if is_drawn(board) else evaluate(board)[0]

        if player == chess.BLACK:
            before, after = -before, -after  # Now + is good for the player
        if is_mistake(before, after):
            mistakes.append({
                "game_url": game["url"],
                "move_number": move_number,
                "fen": fen,
                "played_move": move.uci(),
                "best_move": best_move.uci(),
                "before_cp": before.score(),
                "before_mate": before.mate(),
                "after_cp": after.score(),
                "after_mate": after.mate(),
            })
    return mistakes
