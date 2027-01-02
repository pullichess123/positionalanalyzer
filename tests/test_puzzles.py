"""Tests for choosing puzzles. Apart from the last ones, they use made-up evaluations."""

import shutil

import chess
import pytest
from chess.engine import Cp, Mate

import make_puzzles as script
from puzzle_trainer.engine import Evaluator
from puzzle_trainer.puzzles import (
    ALREADY_LOST, ALREADY_WON, DUPLICATE, NO_SINGLE_BEST, NOT_AN_ERROR, PLAYED_BEST, REPEAT,
    SCREENING_GAP,
    build_puzzles, count_times_wrong, passes_screening, position_key, reason_to_skip,
    score_played_move,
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
    return {"fen": fen, "depth": 15, "best_move": best_move, "second_move": "d2d4",
            "best_line": f"{best_move} e7e5", **columns("best", best), **columns("second", second)}


def make_error(fen=WHITE_FEN, game="game/1", number=1, played="a2a3", **changes):
    return {"game_url": game, "move_number": number, "fen": fen, "label": "mistake",
            "played_move": played, "phase": "opening", "opening": "English Opening",
            "date": "2026-06-15", "seconds_left": 590, **changes}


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
    assert reason_to_skip("a2a3", make_top(best, second), SCREENING_GAP) == expected


@pytest.mark.parametrize("best, second, expected", [
    (-900, -299, None),              # White's -9 is Black's +9
    (-900, -300, ALREADY_WON),
    (300, 900, ALREADY_LOST),
    ("#-2", -299, None),
    ("#-2", "#-5", ALREADY_WON),
    ("#5", "#2", ALREADY_LOST),
])
def test_black_scores_are_flipped(best, second, expected):
    top = make_top(best, second, BLACK_FEN)
    assert reason_to_skip("a7a6", top, SCREENING_GAP) == expected


def test_his_move_can_turn_out_to_be_best():
    assert reason_to_skip("e2e4", make_top(200, 0), SCREENING_GAP) == PLAYED_BEST


def test_a_larger_gap_keeps_fewer_positions():
    top = make_top(0, -80)  # Gap of 0.073
    assert reason_to_skip("a2a3", top, min_gap=0.05) is None
    assert reason_to_skip("a2a3", top, min_gap=0.10) == NO_SINGLE_BEST


# --- Going through a list of errors ---

def build(errors, screened, deeper=None, played=Cp(-100), times_wrong=None):
    """Build puzzles. The recheck agrees with the screening unless `deeper` says otherwise."""
    rechecked = {}
    for error in errors:
        if passes_screening(error, screened):
            top = {**(deeper or screened)[error["fen"]], "depth": 20}
            rechecked[error["game_url"], error["move_number"]] = (top, played)
    return build_puzzles(errors, screened, rechecked, times_wrong or count_times_wrong(errors))


def fen_at(number):
    """Return a different position for each number."""
    return f"4k3/8/8/8/8/8/{number}P{7 - number}/4K3 w - - 0 {number}"


def test_puzzle_has_everything_the_trainer_needs():
    [puzzle], skipped = build([make_error()], {WHITE_FEN: make_top(200, 0)})
    assert skipped == []
    assert puzzle == {
        "game_url": "game/1", "move_number": 1, "fen": WHITE_FEN, "label": "blunder",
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
            [(error["move_number"], reason) for error, reason, _ in skipped])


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
    [puzzle], [(error, reason, _)] = build(errors, tops, times_wrong=times_wrong)
    assert (puzzle["game_url"], puzzle["times_wrong"]) == ("game/1", 3)
    assert (error["game_url"], reason) == ("game/2", DUPLICATE)


def test_castling_rights_make_a_different_position():
    assert position_key(WHITE_FEN) != position_key(WHITE_FEN.replace("KQkq", "-"))


# --- The recheck at a higher depth ---

def test_recheck_provides_the_answer():
    deeper = {WHITE_FEN: {**make_top(150, 10, best_move="g1f3"), "best_line": "g1f3 d7d5"}}
    [puzzle], _ = build([make_error()], {WHITE_FEN: make_top(200, 0)}, deeper)
    assert (puzzle["best_move"], puzzle["best_line"]) == ("g1f3", "g1f3 d7d5")
    assert (puzzle["best_cp"], puzzle["second_cp"]) == (150, 10)


@pytest.mark.parametrize("best, second, best_move, expected", [
    (200, 160, "e2e4", NO_SINGLE_BEST),
    (900, 300, "e2e4", ALREADY_WON),
    (-300, -900, "e2e4", ALREADY_LOST),
    (200, 0, "a2a3", PLAYED_BEST),
])
def test_recheck_applies_every_rule_again(best, second, best_move, expected):
    deeper = {WHITE_FEN: make_top(best, second, best_move=best_move)}
    puzzles, [(_, reason, depth)] = build([make_error()], {WHITE_FEN: make_top(200, 0)}, deeper)
    assert (puzzles, reason, depth) == ([], expected, 20)


@pytest.mark.parametrize("second, kept_at_005, kept_at_008", [
    (-54, False, False),  # Gap of 0.0496
    (-55, True, False),   # Gap of 0.0505
    (-87, True, False),   # Gap of 0.0794
    (-88, True, True),    # Gap of 0.0803
])
def test_screening_gap_is_looser_than_the_final_gap(second, kept_at_005, kept_at_008):
    error, screened = make_error(), {WHITE_FEN: make_top(0, second)}
    assert passes_screening(error, screened) is kept_at_005
    assert bool(build([error], screened, played=Cp(-300))[0]) is kept_at_008
    if kept_at_005:  # The same recheck also answers what a looser final gap would keep
        rechecked = {("game/1", 1): (screened[WHITE_FEN], Cp(-300))}
        assert build_puzzles([error], screened, rechecked, count_times_wrong([error]), 0.05)[0]


def test_positions_that_fail_the_screening_are_not_rechecked():
    # `rechecked` is empty, so looking there would raise a KeyError.
    screened = {WHITE_FEN: make_top(0, 0)}
    _, [(_, reason, depth)] = build_puzzles([make_error()], screened, {}, {})
    assert (reason, depth) == (NO_SINGLE_BEST, 15)


def test_next_error_in_a_run_replaces_one_that_fails_the_recheck():
    errors = [make_error(fen_at(n), number=n) for n in (1, 2, 3)]
    screened = {fen_at(n): make_top(200, 0, fen_at(n)) for n in (1, 2, 3)}
    deeper = {**screened, fen_at(1): make_top(200, 190, fen_at(1))}
    [puzzle], skipped = build(errors, screened, deeper)
    assert puzzle["move_number"] == 2
    assert [reason for _, reason, _ in skipped] == [NO_SINGLE_BEST, REPEAT]


@pytest.mark.parametrize("played, expected", [
    (Cp(140), "inaccuracy"), (Cp(50), "mistake"), (Mate(-3), "blunder"),
])
def test_label_comes_from_the_recheck(played, expected):
    error = make_error(label="anything")
    [puzzle], _ = build([error], {WHITE_FEN: make_top(200, 0)}, played=played)
    assert puzzle["label"] == expected
    assert error["label"] == "anything"  # The original is left alone


def test_a_move_that_turns_out_fine_is_skipped():
    _, [(_, reason, _)] = build([make_error()], {WHITE_FEN: make_top(200, 0)}, played=Cp(190))
    assert reason == NOT_AN_ERROR


def test_score_played_move_is_from_the_players_side():
    error = {"pgn": "1. e4 e5 2. Nf3 *", "fen": BLACK_FEN, "played_move": "e7e5"}
    assert score_played_move(error, lambda board: (Cp(30), None)) == Cp(-30)


def test_score_played_move_sees_a_draw_by_repetition():
    board = chess.Board()
    for san in "Nf3 Nf6 Ng1 Ng8 Nf3 Nf6 Ng1".split():
        board.push_san(san)
    error = {"pgn": "1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6 4. Ng1 Ng8 *",
             "fen": board.fen(), "played_move": "f6g8"}
    assert score_played_move(error, lambda board: pytest.fail("not needed")) == Cp(0)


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
        save_top_moves(connection, evaluator.new_top_moves, [])
        assert evaluator.top_moves(fen) == top
        assert (len(evaluator.new_top_moves), evaluator.lookups) == (1, 1)
    assert (top["best_move"], top["best_mate"], top["best_line"]) == ("a8a1", -1, "a8a1")
    assert top["second_move"] != "a8a1" and top["second_mate"] is None


@needs_stockfish
def test_checking_errors_again_uses_only_the_cache(tmp_path):
    database = tmp_path / "test.db"
    pgn = "1. e4 e5 *"
    errors = [make_error(WHITE_FEN, pgn=pgn),
              make_error(BLACK_FEN, game="game/2", played="a7a6", pgn=pgn)]
    assert script.check_errors(database, errors, depth=4) == (2, 0)
    # A new depth needs new searches: two best moves and the played move, for both errors.
    assert script.check_errors(database, errors, depth=5, judge_played=True) == (4, 0)
    assert script.check_errors(database, errors, depth=5, judge_played=True) == (0, 4)
