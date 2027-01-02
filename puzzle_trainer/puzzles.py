"""Decides which of the player's errors make a fair puzzle with one clear answer.

Every error gets a quick screening first. The ones that pass are rechecked at a higher
depth, and must pass the same rules again with the more accurate evaluations.
"""

import io
from collections import Counter

import chess
import chess.pgn
from chess.engine import Cp, Mate

from puzzle_trainer.mistakes import WINNING_CP, expected_points, label_move, score_after

# How many expected points better the best move must be than the second-best.
# The looser screening gap sends more positions to the recheck, so any final gap from
# 0.05 up can be tried later without running Stockfish again.
SCREENING_GAP = 0.05
FINAL_GAP = 0.08
LOST_CP = -300  # At -3 or worse, even the best move doesn't save the game

PLAYED_BEST = "his move was best"
ALREADY_LOST = "already lost"
ALREADY_WON = "already won"
NO_SINGLE_BEST = "no single best move"
REPEAT = "repeat of his previous error"
DUPLICATE = "duplicate position"
NOT_AN_ERROR = "his move was fine after all"


def player_scores(top):
    """Return the scores of the two best moves, where + is good for the player."""
    scores = [Cp(top[f"{rank}_cp"]) if top[f"{rank}_mate"] is None else Mate(top[f"{rank}_mate"])
              for rank in ("best", "second")]
    if chess.Board(top["fen"]).turn == chess.BLACK:
        scores = [-score for score in scores]  # The database stores + for White
    return scores


def points_gap(best, second):
    """How many expected points the second-best move gives up."""
    return expected_points(best) - expected_points(second)


def reason_to_skip(played_move, top, min_gap):
    """Return why a position makes a bad puzzle, or None if it is a good one."""
    best, second = player_scores(top)
    if played_move == top["best_move"]:
        return PLAYED_BEST
    if best <= Cp(LOST_CP):
        return ALREADY_LOST
    if second >= Cp(WINNING_CP):
        return ALREADY_WON
    if points_gap(best, second) < min_gap:
        return NO_SINGLE_BEST
    return None


def position_key(fen):
    """Drop the two move counters from a FEN, since they don't change the position."""
    return " ".join(fen.split()[:4])


def passes_screening(error, screened):
    """True if an error is worth rechecking. `screened` maps a FEN to its two best moves."""
    return reason_to_skip(error["played_move"], screened[error["fen"]], SCREENING_GAP) is None


def score_played_move(error, evaluate):
    """Score the position after the player's move, where + is good for the player.

    The game is replayed from the start, because a draw by repetition can only be
    seen by looking at the earlier moves.
    """
    board = chess.Board()
    for move in chess.pgn.read_game(io.StringIO(error["pgn"])).mainline_moves():
        if board.fen() == error["fen"]:
            break
        board.push(move)
    player = board.turn
    board.push_uci(error["played_move"])
    score = score_after(board, evaluate)
    return score if player == chess.WHITE else -score


def make_puzzle(error, top, label, times_wrong):
    """Combine an error and Stockfish's two best moves into a row for the database."""
    best, second = player_scores(top)
    copied = ("game_url", "move_number", "fen", "played_move",
              "phase", "opening", "date", "seconds_left")
    return {
        **{name: error[name] for name in copied},
        "label": label,
        "best_move": top["best_move"],
        "best_cp": best.score(),
        "best_mate": best.mate(),
        "second_move": top["second_move"],
        "second_cp": second.score(),
        "second_mate": second.mate(),
        "best_line": top["best_line"],
        "times_wrong": times_wrong,
    }


def count_times_wrong(errors):
    """Count how often the player went wrong in each position."""
    return Counter(position_key(error["fen"]) for error in errors)


def build_puzzles(errors, screened, rechecked, times_wrong, final_gap=FINAL_GAP):
    """Return (puzzles, skipped), where skipped is a list of (error, reason, depth).

    errors       in the order they were played
    screened     maps each FEN to its two best moves at the lower depth
    rechecked    maps the (game, move number) of each error that passed the screening
                 to its two best moves and the score of the player's move, at the higher depth
    times_wrong  from count_times_wrong, and can cover more games than `errors` does
    final_gap    the gap needed in the recheck
    """
    puzzles, skipped = [], []
    used_positions = set()
    previous = None           # (game, move number, best move) of the last error
    run_has_puzzle = False    # True once a run of errors with one best move has its puzzle

    for error in errors:
        game, number = error["game_url"], error["move_number"]
        top, label = screened[error["fen"]], None
        reason = reason_to_skip(error["played_move"], top, SCREENING_GAP)
        if reason is None:
            top, played_score = rechecked[game, number]
            reason = reason_to_skip(error["played_move"], top, final_gap)
            label = label_move(player_scores(top)[0], played_score)
            if reason is None and label is None:
                reason = NOT_AN_ERROR

        if previous != (game, number - 1, top["best_move"]):
            run_has_puzzle = False  # A new run starts here
        previous = (game, number, top["best_move"])

        position = position_key(error["fen"])
        if reason is None and run_has_puzzle:
            reason = REPEAT
        elif reason is None:
            run_has_puzzle = True
            if position in used_positions:
                reason = DUPLICATE

        if reason:
            skipped.append((error, reason, top["depth"]))
        else:
            used_positions.add(position)
            puzzles.append(make_puzzle(error, top, label, times_wrong[position]))
    return puzzles, skipped
