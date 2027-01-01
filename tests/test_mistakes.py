"""Tests for finding mistakes. Apart from the last ones, they use made-up evaluations."""

import shutil

import chess
import pytest
from chess.engine import Cp, Mate

import find_mistakes as script
from puzzle_trainer.engine import Evaluator
from puzzle_trainer.mistakes import find_mistakes, is_mistake
from puzzle_trainer.storage import find_evaluation, open_database, save_mistakes

UNUSUAL_MOVE = chess.Move.from_uci("a1a2")  # A "best move" nobody plays in these games


def make_game(moves, color="white"):
    return {"url": "game/1", "color": color, "pgn": f"{moves} *"}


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

@pytest.mark.parametrize("before, after, expected", [
    (Cp(100), Cp(-50), True),       # Lost exactly 1.5
    (Cp(100), Cp(-49), False),      # Lost 1.49
    (Cp(1200), Cp(800), True),      # Still winning, but Block 2 saves every big loss
    (Cp(0), Cp(200), False),        # The evaluation went up
    (Mate(3), Mate(6), False),      # A slower mate is still a mate
    (Mate(3), Cp(300), False),      # Missed a mate, but still winning
    (Mate(3), Cp(299), True),       # Missed a mate and lost the win
    (Mate(3), Mate(-2), True),      # From mating to getting mated
    (Cp(0), Mate(-4), True),        # Allowed a forced mate
    (Mate(-5), Mate(-1), False),    # Was getting mated anyway
])
def test_is_mistake(before, after, expected):
    assert is_mistake(before, after) is expected


# --- Going through a game ---

def test_white_mistake_is_recorded():
    game = make_game("1. e4 e5 2. Ke2")
    evaluate = fake_evaluate({0: Cp(30), 1: Cp(30), 2: Cp(40), 3: Cp(-160)}, {2: "g1f3"})
    after_e4_e5 = chess.Board()
    after_e4_e5.push_san("e4")
    after_e4_e5.push_san("e5")
    assert find_mistakes(game, evaluate) == [{
        "game_url": "game/1", "move_number": 2, "fen": after_e4_e5.fen(),
        "played_move": "e1e2", "best_move": "g1f3",
        "before_cp": 40, "before_mate": None, "after_cp": -160, "after_mate": None,
    }]


def test_black_scores_are_flipped():
    game = make_game("1. e4 f6 2. d4 g5", color="black")
    # White goes from +0.5 to a forced mate, so Black goes from -0.5 to getting mated.
    evaluate = fake_evaluate({1: Cp(30), 2: Cp(90), 3: Cp(50), 4: Mate(1)})
    [mistake] = find_mistakes(game, evaluate)
    assert mistake["move_number"] == 2
    assert (mistake["before_cp"], mistake["before_mate"]) == (-50, None)
    assert (mistake["after_cp"], mistake["after_mate"]) == (None, -1)


def test_opponent_mistakes_are_ignored():
    # White's only move is fine. Black's reply loses 9 pawns and is never looked at.
    assert find_mistakes(make_game("1. e4 g5"), fake_evaluate({0: Cp(30), 1: Cp(30)})) == []


def test_playing_the_best_move_is_never_a_mistake():
    # The position after the move has no score, so asking for it would fail.
    assert find_mistakes(make_game("1. e4"), fake_evaluate({0: Cp(30)}, {0: "e2e4"})) == []


def test_checkmate_is_never_a_mistake():
    game = make_game("1. f3 e5 2. g4 Qh4#", color="black")
    assert find_mistakes(game, fake_evaluate({1: Cp(0), 2: Cp(0), 3: Mate(-1)})) == []


def test_stalemate_throws_away_the_win():
    game = make_game("1. e3 a5 2. Qh5 Ra6 3. Qxa5 h5 4. h4 Rah6 5. Qxc7 f6 6. Qxd7+ Kf7 "
                     "7. Qxb7 Qd3 8. Qxb8 Qh7 9. Qxc8 Kg6 10. Qe6")
    scores = {played: Cp(900) for played in range(19)}  # 19, the stalemate, is left out
    [mistake] = find_mistakes(game, fake_evaluate(scores))
    assert (mistake["move_number"], mistake["after_cp"]) == (10, 0)


def test_third_repetition_throws_away_the_win():
    game = make_game("1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6 4. Ng1 Ng8", color="black")
    scores = {played: Cp(-500) for played in range(8)}  # 8, the draw, is left out
    [mistake] = find_mistakes(game, fake_evaluate(scores))
    assert (mistake["move_number"], mistake["before_cp"], mistake["after_cp"]) == (4, 500, 0)


# --- Saving ---

def test_saving_a_game_again_replaces_its_mistakes():
    connection = open_database(":memory:")
    game = make_game("1. e4 e5 2. Ke2")
    mistakes = find_mistakes(game, fake_evaluate({0: Cp(0), 1: Cp(0), 2: Cp(0), 3: Cp(-200)}))
    save_mistakes(connection, "game/1", mistakes)
    save_mistakes(connection, "game/1", mistakes)
    rows = connection.execute("SELECT * FROM mistakes").fetchall()
    assert [dict(row) for row in rows] == mistakes
    save_mistakes(connection, "game/1", [])
    assert connection.execute("SELECT COUNT(*) FROM mistakes").fetchone()[0] == 0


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
def test_second_run_uses_only_the_cache():
    connection = open_database(":memory:")
    game = make_game("1. f3 e5 2. g4 Nc6")  # 2. g4 allows Qh4#
    with Evaluator(connection, depth=5) as first:
        mistakes = find_mistakes(game, first.evaluate)
    with Evaluator(connection, depth=5) as second:
        assert find_mistakes(game, second.evaluate) == mistakes
    assert [m["played_move"] for m in mistakes][-1] == "g2g4"
    assert first.calls > 0
    assert (second.calls, second.lookups) == (0, first.calls)


@needs_stockfish
def test_cache_keeps_depths_apart():
    connection = open_database(":memory:")
    with Evaluator(connection, depth=5) as evaluator:
        evaluator.evaluate(chess.Board())
    assert find_evaluation(connection, chess.STARTING_FEN, 5, evaluator.name)
    assert find_evaluation(connection, chess.STARTING_FEN, 6, evaluator.name) is None


# --- The command ---

def test_sample_is_the_same_every_time():
    games = [{"url": str(n), "ended_at_utc": str(n)} for n in range(100)]
    sample = script.choose_sample(games)
    assert sample == script.choose_sample(games)
    assert len({game["url"] for game in sample}) == 20
    assert len(script.choose_sample(games[:5])) == 5


def test_describe_uses_chess_notation():
    mistake = {"move_number": 1, "fen": chess.STARTING_FEN, "played_move": "g1h3",
               "best_move": "e2e4", "before_cp": 30, "before_mate": None,
               "after_cp": None, "after_mate": -3}
    assert script.describe(mistake) == "1. Nh3 (best: e4)  +0.30 -> #-3"
