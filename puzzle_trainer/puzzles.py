"""Decides which of the player's errors make a fair puzzle with one clear answer."""

from collections import Counter

import chess
from chess.engine import Cp, Mate

from puzzle_trainer.mistakes import WINNING_CP, expected_points, label_move

MIN_GAP = 0.05  # How much better the best move must be than the second-best
LOST_CP = -300  # At -3 or worse, even the best move doesn't save the game

PLAYED_BEST = "his move was best"
ALREADY_LOST = "already lost"
ALREADY_WON = "already won"
NO_SINGLE_BEST = "no single best move"
REPEAT = "repeat of his previous error"
DUPLICATE = "duplicate position"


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


def reason_to_skip(played_move, top, min_gap=MIN_GAP):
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


def make_puzzle(error, top, times_wrong):
    """Combine an error and Stockfish's two best moves into a row for the database."""
    best, second = player_scores(top)
    copied = ("game_url", "move_number", "fen", "label", "played_move",
              "phase", "opening", "date", "seconds_left")
    return {
        **{name: error[name] for name in copied},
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


def build_puzzles(errors, top_moves, times_wrong, min_gap=MIN_GAP):
    """Return (puzzles, skipped), where skipped is a list of (error, reason).

    `errors` must be in the order they were played. `top_moves` maps each FEN to
    Stockfish's two best moves. `times_wrong` comes from count_times_wrong, and can
    cover more games than `errors` does.
    """
    puzzles, skipped = [], []
    used_positions = set()
    previous = None           # (game, move number, best move) of the last error
    run_has_puzzle = False    # True once a run of errors with one best move has its puzzle

    for error in errors:
        top = top_moves[error["fen"]]
        game, number, best_move = error["game_url"], error["move_number"], top["best_move"]
        if previous != (game, number - 1, best_move):
            run_has_puzzle = False  # A new run starts here
        previous = (game, number, best_move)

        position = position_key(error["fen"])
        reason = reason_to_skip(error["played_move"], top, min_gap)
        if reason is None and run_has_puzzle:
            reason = REPEAT
        elif reason is None:
            run_has_puzzle = True
            if position in used_positions:
                reason = DUPLICATE

        if reason:
            skipped.append((error, reason))
        else:
            used_positions.add(position)
            puzzles.append(make_puzzle(error, top, times_wrong[position]))
    return puzzles, skipped


def label_with_new_evals(error, top):
    """Return the label his move would get if the newer best score were used instead."""
    best, _ = player_scores(top)
    after = Cp(error["after_cp"]) if error["after_mate"] is None else Mate(error["after_mate"])
    return label_move(best, after)
