"""Tests for choosing puzzles. Apart from the last ones, they use made-up evaluations."""

import shutil

import chess
import pytest

import make_puzzles as script
from puzzle_trainer.engine import Evaluator
from puzzle_trainer.puzzles import (
    ALREADY_LOST, ALREADY_WON, DUPLICATE, NO_SINGLE_BEST, PLAYED_BEST, REPEAT,
    build_puzzles, count_times_wrong, label_with_new_evals, position_key, reason_to_skip,
)
from puzzle_trainer.storage import open_database, replace_puzzles, save_top_moves

WHITE_FEN = chess.STARTING_FEN
BLACK_FEN = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"


def make_top(best, second, fen=WHITE_FEN, best_move="e2e4"):
    """Build a top-two row. A score is a number, or "#3" for mate in 3. + is good for White."""
    def columns(rank, score):
        is_mate = isinstance(score, str)
        return {f"{rank}_cp": None if is_mate else score,
                f"{rank}_mate": int(score[1:]) if is_mate else None}
    return {"fen": fen, "best_move": best_move, "second_move": "d2d4",
            "best_line": f"{best_move} e7e5", **columns("best", best), **columns("second", second)}


def make_error(fen=WHITE_FEN, game="game/1", number=1, played="a2a3", **changes):
    return {"game_url": game, "move_number": number, "fen": fen, "label": "mistake",
            "played_move": played, "phase": "opening", "opening": "English Opening",
            "date": "2026-06-15", "seconds_left": 590, "after_cp": -100, "after_mate": None,
            **changes}


# --- Rules for a single position ---

@pytest.mark.parametrize("best, second, expected", [
    (0, -54, NO_SINGLE_BEST),       # Gap of 0.0496
    (0, -55, None),                 # Gap of 0.0505
    (-300, -900, ALREADY_LOST),     # Even the best move leaves him at -3
    (-299, -900, None),
    (900, 300, ALREADY_WON),        # The second-best move is also +3
    (900, 299, None),
    # Forced mates
    ("#2", 299, None),              # Only the best move mates, and nothing else wins
    ("#2", 300, ALREADY_WON),       # Only the best move mates, but another still wins
    ("#2", "#5", ALREADY_WON),      # Both moves mate
    ("#-5", "#-2", ALREADY_LOST),   # Every move gets him mated
    (0, "#-3", None),               # Only the best move avoids getting mated
    (-300, "#-3", ALREADY_LOST),
])
def test_reason_to_skip(best, second, expected):
    assert reason_to_skip("a2a3", make_top(best, second)) == expected


@pytest.mark.parametrize("best, second, expected", [
    (-900, -299, None),              # White's -9 is Black's +9
    (-900, -300, ALREADY_WON),
    (300, 900, ALREADY_LOST),
    ("#-2", -299, None),
    ("#-2", "#-5", ALREADY_WON),
    ("#5", "#2", ALREADY_LOST),
])
def test_black_scores_are_flipped(best, second, expected):
    assert reason_to_skip("a7a6", make_top(best, second, BLACK_FEN)) == expected


def test_his_move_can_turn_out_to_be_best():
    assert reason_to_skip("e2e4", make_top(200, 0)) == PLAYED_BEST


def test_a_larger_gap_keeps_fewer_positions():
    top = make_top(0, -80)  # Gap of 0.073
    assert reason_to_skip("a2a3", top, min_gap=0.05) is None
    assert reason_to_skip("a2a3", top, min_gap=0.10) == NO_SINGLE_BEST


# --- Going through a list of errors ---

def build(errors, top_moves):
    return build_puzzles(errors, top_moves, count_times_wrong(errors))


def fen_at(number):
    """Return a different position for each number."""
    return f"4k3/8/8/8/8/8/{number}P{7 - number}/4K3 w - - 0 {number}"


def test_puzzle_has_everything_the_trainer_needs():
    [puzzle], skipped = build([make_error()], {WHITE_FEN: make_top(200, 0)})
    assert skipped == []
    assert puzzle == {
        "game_url": "game/1", "move_number": 1, "fen": WHITE_FEN, "label": "mistake",
        "played_move": "a2a3", "best_move": "e2e4", "best_cp": 200, "best_mate": None,
        "second_move": "d2d4", "second_cp": 0, "second_mate": None,
        "best_line": "e2e4 e7e5", "phase": "opening", "opening": "English Opening",
        "date": "2026-06-15", "seconds_left": 590, "times_wrong": 1,
    }


def run_moves(numbers, tops):
    """Build puzzles from errors on these move numbers of one game."""
    errors = [make_error(fen_at(n), number=n) for n in numbers]
    top_moves = {}
    for n, (best, second, *best_move) in tops.items():
        top_moves[fen_at(n)] = make_top(best, second, fen_at(n), *best_move)
    puzzles, skipped = build(errors, top_moves)
    return ([puzzle["move_number"] for puzzle in puzzles],
            [(error["move_number"], reason) for error, reason in skipped])


def test_back_to_back_errors_with_one_best_move_keep_the_first():
    good = (200, 0)
    assert run_moves([1, 2, 3], {1: good, 2: good, 3: good}) == ([1], [(2, REPEAT), (3, REPEAT)])


def test_a_run_ends_with_a_gap_or_a_new_best_move():
    good = (200, 0)
    assert run_moves([1, 3], {1: good, 3: good}) == ([1, 3], [])
    assert run_moves([1, 2], {1: good, 2: (200, 0, "g1f3")}) == ([1, 2], [])


def test_if_the_first_of_a_run_is_skipped_the_next_can_be_kept():
    close, good = (0, 0), (200, 0)
    assert run_moves([1, 2, 3], {1: close, 2: good, 3: good}) == (
        [2], [(1, NO_SINGLE_BEST), (3, REPEAT)])


def test_same_position_on_another_move_number_is_a_duplicate():
    later = WHITE_FEN.replace("0 1", "4 3")
    assert position_key(later) == position_key(WHITE_FEN)
    unchecked = WHITE_FEN.replace("0 1", "8 5")  # From a game that isn't being checked
    errors = [make_error(), make_error(later, game="game/2", number=3)]
    times_wrong = count_times_wrong(errors + [make_error(unchecked, game="game/3", number=5)])
    tops = {WHITE_FEN: make_top(200, 0), later: make_top(200, 0, later)}
    [puzzle], [(error, reason)] = build_puzzles(errors, tops, times_wrong)
    assert (puzzle["game_url"], puzzle["times_wrong"]) == ("game/1", 3)
    assert (error["game_url"], reason) == ("game/2", DUPLICATE)


def test_castling_rights_make_a_different_position():
    assert position_key(WHITE_FEN) != position_key(WHITE_FEN.replace("KQkq", "-"))


@pytest.mark.parametrize("best, after_cp, after_mate, expected", [
    (0, -100, None, "inaccuracy"),
    (100, -100, None, "mistake"),
    (0, None, -3, "blunder"),
    (-90, -100, None, None),
])
def test_label_with_new_evals(best, after_cp, after_mate, expected):
    error = make_error(after_cp=after_cp, after_mate=after_mate)
    assert label_with_new_evals(error, make_top(best, -900)) == expected


# --- Saving, and real Stockfish at a low depth ---

def test_rebuilding_replaces_the_old_puzzles():
    connection = open_database(":memory:")
    puzzles, _ = build([make_error()], {WHITE_FEN: make_top(200, 0)})
    replace_puzzles(connection, puzzles)
    replace_puzzles(connection, puzzles)
    rows = connection.execute("SELECT * FROM puzzles").fetchall()
    assert [dict(row) for row in rows] == puzzles


needs_stockfish = pytest.mark.skipif(shutil.which("stockfish") is None,
                                     reason="Stockfish is not installed")


@needs_stockfish
def test_stockfish_top_moves_are_cached():
    connection = open_database(":memory:")
    fen = "r5k1/5ppp/8/8/8/8/5PPP/6K1 b - - 0 1"  # Black mates in one
    with Evaluator(connection, depth=5) as evaluator:
        top = evaluator.top_moves(fen)
        save_top_moves(connection, evaluator.new_top_moves)
        assert evaluator.top_moves(fen) == top
        assert (len(evaluator.new_top_moves), evaluator.lookups) == (1, 1)
    assert (top["best_move"], top["best_mate"], top["best_line"]) == ("a8a1", -1, "a8a1")
    assert top["second_move"] != "a8a1" and top["second_mate"] is None


@needs_stockfish
def test_checking_errors_again_uses_only_the_cache(tmp_path):
    database = tmp_path / "test.db"
    errors = [make_error(WHITE_FEN), make_error(BLACK_FEN, game="game/2")]
    assert script.check_errors(database, errors, depth=5) == (2, 0)
    assert script.check_errors(database, errors, depth=5) == (0, 2)
