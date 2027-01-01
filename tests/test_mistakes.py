"""Tests for judging moves. Apart from the last ones, they use made-up evaluations."""

import shutil

import chess
import pytest
from chess.engine import Cp, Mate

import find_mistakes as script
from puzzle_trainer.engine import Evaluator
from puzzle_trainer.mistakes import expected_points, game_phase, judge_moves, label_move
from puzzle_trainer.storage import (
    find_evaluation, open_database, rated_rapid_games, save_games, save_judged_game,
)

UNUSUAL_MOVE = chess.Move.from_uci("a1a2")  # A "best move" nobody plays in these games


def make_game(moves, color="white"):
    return {"url": "game/1", "color": color, "time_control": "600", "pgn": f"{moves} *"}


def errors(moves):
    return [move for move in moves if move["label"]]


def fake_evaluate(scores, best_moves=None):
    """Judge a position by how many half-moves were played to reach it.

    A position missing from `scores` raises a KeyError, which proves that the code
    only asks about the positions it should.
    """
    def evaluate(board):
        played = len(board.move_stack)
        best = (best_moves or {}).get(played)
        return scores[played], chess.Move.from_uci(best) if best else UNUSUAL_MOVE
    return evaluate


# --- The rule itself (+ is good for the player) ---

def test_expected_points():
    assert expected_points(Cp(0)) == 0.5
    assert expected_points(Cp(100)) == pytest.approx(0.591, abs=0.001)
    assert expected_points(Cp(100)) + expected_points(Cp(-100)) == pytest.approx(1)
    assert (expected_points(Mate(5)), expected_points(Mate(-5))) == (1, 0)


@pytest.mark.parametrize("before, after, expected", [
    (Cp(0), Cp(-54), None),           # Lost 0.0496
    (Cp(0), Cp(-55), "inaccuracy"),   # Lost 0.0505
    (Cp(0), Cp(-110), "inaccuracy"),  # Lost 0.0999
    (Cp(0), Cp(-111), "mistake"),     # Lost 0.1008
    (Cp(0), Cp(-230), "mistake"),     # Lost 0.1999
    (Cp(0), Cp(-231), "blunder"),     # Lost 0.2007
    (Cp(1278), Cp(958), None),        # Lost 3 pawns, but still completely winning
    (Cp(0), Cp(200), None),           # The evaluation went up
    (Mate(3), Mate(6), None),         # A slower mate is still a mate
    (Mate(3), Cp(300), None),         # Missed a mate, but still winning
    (Mate(3), Cp(299), "blunder"),    # Missed a mate and lost the win
    (Cp(0), Mate(-4), "blunder"),     # Allowed a forced mate
    (Mate(-5), Mate(-1), None),       # Was getting mated anyway
])
def test_label_move(before, after, expected):
    assert label_move(before, after) == expected


@pytest.mark.parametrize("fen, expected", [
    (chess.STARTING_FEN, "opening"),
    (chess.STARTING_FEN.replace("0 1", "0 10"), "opening"),
    (chess.STARTING_FEN.replace("0 1", "0 11"), "middlegame"),
    ("r1b1k1n1/8/8/8/8/8/8/R1B1K1N1 w - - 0 30", "endgame"),       # 6 pieces
    ("r1b1k1nr/8/8/8/8/8/8/R1B1K1N1 w - - 0 30", "middlegame"),    # 7 pieces
])
def test_game_phase(fen, expected):
    assert game_phase(chess.Board(fen)) == expected


# --- Going through a game ---

def test_white_mistake_is_recorded():
    game = make_game("1. e4 e5 2. Ke2")
    evaluate = fake_evaluate({0: Cp(30), 1: Cp(30), 2: Cp(40), 3: Cp(-160)}, {2: "g1f3"})
    after_e4_e5 = chess.Board()
    after_e4_e5.push_san("e4")
    after_e4_e5.push_san("e5")
    first, second = judge_moves(game, evaluate)
    assert (first["move_number"], first["label"]) == (1, None)  # Fine moves are kept too
    assert second == {
        "game_url": "game/1", "move_number": 2, "fen": after_e4_e5.fen(),
        "played_move": "e1e2", "best_move": "g1f3",
        "before_cp": 40, "before_mate": None, "after_cp": -160, "after_mate": None,
        "points_lost": pytest.approx(0.180, abs=0.001), "label": "mistake",
        "phase": "opening", "piece": "king", "seconds_left": None,
    }


def test_black_scores_are_flipped():
    game = make_game("1. e4 f6 2. d4 g5", color="black")
    # White goes from +0.5 to a forced mate, so Black goes from -0.5 to getting mated.
    evaluate = fake_evaluate({1: Cp(30), 2: Cp(50), 3: Cp(50), 4: Mate(1)})
    [mistake] = errors(judge_moves(game, evaluate))
    assert mistake["move_number"] == 2
    assert (mistake["before_cp"], mistake["before_mate"]) == (-50, None)
    assert (mistake["after_cp"], mistake["after_mate"]) == (None, -1)


def test_opponent_mistakes_are_ignored():
    # White's only move is fine. Black's reply loses 9 pawns and is never looked at.
    moves = judge_moves(make_game("1. e4 g5"), fake_evaluate({0: Cp(30), 1: Cp(30)}))
    assert [(move["played_move"], move["label"]) for move in moves] == [("e2e4", None)]


def test_playing_the_best_move_is_never_a_mistake():
    # Stockfish can change its mind one move later. That isn't the player's fault.
    evaluate = fake_evaluate({0: Cp(30), 1: Cp(-200)}, {0: "e2e4"})
    [move] = judge_moves(make_game("1. e4"), evaluate)
    assert (move["label"], move["after_cp"]) == (None, -200)


def test_checkmate_is_never_a_mistake():
    game = make_game("1. f3 e5 2. g4 Qh4#", color="black")
    moves = judge_moves(game, fake_evaluate({1: Cp(0), 2: Cp(0), 3: Mate(-1)}))
    assert errors(moves) == []
    assert (moves[-1]["after_mate"], moves[-1]["points_lost"]) == (0, 0)


def test_clock_is_the_time_before_the_move():
    game = make_game("1. e4 {[%clk 0:09:50]} e5 {[%clk 0:09:00]} 2. Nf3 {[%clk 0:08:00]}")
    moves = judge_moves(game, fake_evaluate({n: Cp(0) for n in range(4)}))
    assert [move["seconds_left"] for move in moves] == [600, 590]


def test_stalemate_throws_away_the_win():
    game = make_game("1. e3 a5 2. Qh5 Ra6 3. Qxa5 h5 4. h4 Rah6 5. Qxc7 f6 6. Qxd7+ Kf7 "
                     "7. Qxb7 Qd3 8. Qxb8 Qh7 9. Qxc8 Kg6 10. Qe6")
    scores = {played: Cp(900) for played in range(19)}  # 19, the stalemate, is left out
    [mistake] = errors(judge_moves(game, fake_evaluate(scores)))
    assert (mistake["move_number"], mistake["after_cp"]) == (10, 0)


def test_third_repetition_throws_away_the_win():
    game = make_game("1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6 4. Ng1 Ng8", color="black")
    scores = {played: Cp(-500) for played in range(8)}  # 8, the draw, is left out
    [mistake] = errors(judge_moves(game, fake_evaluate(scores)))
    assert (mistake["move_number"], mistake["before_cp"], mistake["after_cp"]) == (4, 500, 0)


# --- Saving ---

def test_saving_a_game_again_replaces_its_moves():
    connection = open_database(":memory:")
    moves = judge_moves(make_game("1. e4 e5 2. Ke2"), fake_evaluate({n: Cp(0) for n in range(4)}))
    save_judged_game(connection, "game/1", moves, [])
    save_judged_game(connection, "game/1", moves, [])
    rows = connection.execute("SELECT * FROM moves").fetchall()
    assert [dict(row) for row in rows] == moves


# --- Real Stockfish, at a low depth to stay fast ---

needs_stockfish = pytest.mark.skipif(shutil.which("stockfish") is None,
                                     reason="Stockfish is not installed")


@needs_stockfish
@pytest.mark.parametrize("fen, best_move, white_mates_in", [
    ("6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1", "a1a8", 1),
    ("r5k1/5ppp/8/8/8/8/5PPP/6K1 b - - 0 1", "a8a1", -1),
])
def test_stockfish_finds_mate_in_one(fen, best_move, white_mates_in):
    with Evaluator(open_database(":memory:"), depth=5) as evaluator:
        score, best = evaluator.evaluate(chess.Board(fen))
    assert (best.uci(), score.mate()) == (best_move, white_mates_in)


@needs_stockfish
def test_several_processes_save_games_and_a_rerun_uses_only_the_cache(tmp_path):
    database = tmp_path / "test.db"
    games = [{**make_game("1. f3 e5 2. g4 Nc6"), "url": str(n)} for n in range(6)]  # Allows Qh4#

    # Stop after two games, as if the program had been interrupted.
    stopped = script.judge_games(database, games, depth=5)
    next(stopped), next(stopped)
    stopped.close()
    connection = open_database(database)
    count_games = "SELECT COUNT(DISTINCT game_url) FROM moves"
    assert connection.execute(count_games).fetchone()[0] == 2

    # Every game has the same moves, so the rest need no new Stockfish work.
    results = list(script.judge_games(database, games, depth=5))
    assert connection.execute(count_games).fetchone()[0] == 6
    assert sum(new for _, _, new, _ in results) == 0
    assert all(errors(moves)[-1]["played_move"] == "g2g4" for _, moves, _, _ in results)


@needs_stockfish
def test_cache_keeps_depths_apart():
    connection = open_database(":memory:")
    with Evaluator(connection, depth=5) as evaluator:
        evaluator.evaluate(chess.Board())
    save_judged_game(connection, "game/1", [], evaluator.new_evaluations)
    assert find_evaluation(connection, chess.STARTING_FEN, 5, evaluator.name)
    assert find_evaluation(connection, chess.STARTING_FEN, 6, evaluator.name) is None


# --- The command ---

def test_sample_is_the_same_every_time():
    games = [{"url": str(n), "ended_at_utc": str(n)} for n in range(100)]
    sample = script.choose_sample(games)
    assert sample == script.choose_sample(games)
    assert len({game["url"] for game in sample}) == 20
    assert len(script.choose_sample(games[:5])) == 5


def test_short_games_stay_in_the_pool_but_are_flagged():
    row = dict(time_class="rapid", time_control="600", rated=True, color="white", opponent="x",
               ended_at_utc="", date="", player_rating=1, opponent_rating=1, result="win",
               score="1-0", ending="resigned", abandoned=False, eco=None, opening=None, pgn="")
    connection = open_database(":memory:")
    save_games(connection, [
        {**row, "url": "long", "move_count": 30, "for_analysis": True},
        {**row, "url": "short", "move_count": 1, "for_analysis": False},
        {**row, "url": "empty", "move_count": 0, "for_analysis": False},
        {**row, "url": "abandoned", "move_count": 30, "for_analysis": False, "abandoned": True},
    ])
    pool = rated_rapid_games(connection)
    assert [(game["url"], game["for_analysis"]) for game in pool] == [("long", 1), ("short", 0)]


def test_describe_uses_chess_notation():
    mistake = {"move_number": 1, "fen": chess.STARTING_FEN, "played_move": "g1h3",
               "best_move": "e2e4", "before_cp": 30, "before_mate": None,
               "after_cp": None, "after_mate": -3, "points_lost": 0.53, "label": "blunder"}
    assert script.describe(mistake) == "blunder     1. Nh3 (best: e4)  +0.30 -> #-3  (-0.53)"
