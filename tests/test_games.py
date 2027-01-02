"""Tests for fetching, parsing and storing. They run offline on invented games."""

from datetime import datetime, timezone

import pytest

import fetch_games as script
from puzzle_trainer import chesscom
from puzzle_trainer.parser import RESULTS, base_seconds, opening_name, parse_game
from puzzle_trainer.storage import open_database, save_games

PLAYER = "TestPlayer"


def utc(*parts):
    return int(datetime(*parts, tzinfo=timezone.utc).timestamp())


def make_raw(color="white", codes=("win", "resigned"), moves="1. e4 e5 2. Nf3", score="1-0",
             **changes):
    """Build a game in the shape Chess.com sends. `codes` is (White's, Black's)."""
    names = (PLAYER, "Opponent") if color == "white" else ("Opponent", PLAYER)
    raw = {
        "url": "https://www.chess.com/game/live/1",
        "rules": "chess",
        "rated": True,
        "time_class": "rapid",
        "time_control": "600",
        "end_time": utc(2026, 6, 15, 18, 0),
        "eco": "https://www.chess.com/openings/Kings-Pawn-Opening",
        "white": {"username": names[0], "rating": 1500, "result": codes[0]},
        "black": {"username": names[1], "rating": 1600, "result": codes[1]},
        "pgn": f'[Result "{score}"]\n[ECO "C40"]\n\n{moves} {score}\n',
    }
    raw.update(changes)
    return raw


def shuffle(full_moves):
    """Moves of a legal game of the given length, where only knights move."""
    cycle = ["Nf3 Nf6", "Ng1 Ng8"]
    return " ".join(f"{n + 1}. {cycle[n % 2]}" for n in range(full_moves))


# --- Parsing ---

def test_draw_as_white():
    raw = make_raw(codes=("agreed", "agreed"), moves=shuffle(49), score="1/2-1/2",
                   eco="https://www.chess.com/openings/English-Opening")
    game = parse_game(raw, PLAYER)
    assert game["opening"] == "English Opening"
    assert game["eco"] == "C40"
    assert (game["color"], game["result"], game["score"]) == ("white", "draw", "1/2-1/2")
    assert (game["time_class"], game["time_control"]) == ("rapid", "600")
    assert game["date"] == "2026-06-15"
    assert game["move_count"] == 49
    assert (game["player_rating"], game["opponent_rating"]) == (1500, 1600)


def test_resignation_as_white():
    game = parse_game(make_raw(codes=("resigned", "win"), moves=shuffle(15), score="0-1"), PLAYER)
    assert (game["result"], game["ending"], game["move_count"]) == ("loss", "resigned", 15)


def test_loss_as_black_swaps_color_and_ratings():
    game = parse_game(make_raw(color="black", moves=shuffle(9)), PLAYER)
    assert (game["color"], game["result"], game["move_count"]) == ("black", "loss", 9)
    assert (game["player_rating"], game["opponent_rating"]) == (1600, 1500)


def test_last_white_move_counts_as_a_move():
    assert parse_game(make_raw(moves="1. e4 e5 2. Nf3"), PLAYER)["move_count"] == 2


def test_username_ignores_capital_letters():
    assert parse_game(make_raw(), "testplayer")["color"] == "white"


def test_game_without_the_player_is_an_error():
    with pytest.raises(ValueError):
        parse_game(make_raw(), "someone-else")


def test_unreadable_moves_are_an_error():
    with pytest.raises(ValueError):
        parse_game(make_raw(moves="1. e4 e5 2. Ke4"), PLAYER)


def test_non_standard_games_are_skipped():
    custom_start = ('[SetUp "1"]\n[FEN "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"]\n'
                    '[Result "1-0"]\n\n1. e4 1-0\n')
    assert parse_game(make_raw(rules="chess960"), PLAYER) is None
    assert parse_game(make_raw(pgn=custom_start), PLAYER) is None


@pytest.mark.parametrize("code, expected", [
    ("win", "win"), ("agreed", "draw"), ("timevsinsufficient", "draw"),
    ("timeout", "loss"), ("abandoned", "loss"), ("aborted", "no result"),
])
def test_result_codes(code, expected):
    assert RESULTS[code] == expected


def test_unknown_result_code_is_an_error():
    with pytest.raises(KeyError):
        parse_game(make_raw(codes=("something-new", "win")), PLAYER)


def test_small_helpers():
    assert base_seconds("900+10") == 900
    assert base_seconds("1/86400") is None
    assert opening_name(None) is None
    assert opening_name("x/openings/French-Defense...6.O-O-Be7") == "French Defense...6.O-O Be7"


# --- Which games are marked for analysis ---

@pytest.mark.parametrize("changes, expected", [
    ({"time_control": "600"}, True),
    ({"time_control": "1800+30"}, True),
    ({"time_control": "300", "time_class": "blitz"}, False),
    ({"time_control": "60", "time_class": "bullet"}, False),
    ({"time_control": "1/86400", "time_class": "daily"}, False),
    ({"rated": False}, False),
])
def test_analyze_flag(changes, expected):
    raw = make_raw(moves=shuffle(10), **changes)
    assert parse_game(raw, PLAYER)["for_analysis"] is expected


@pytest.mark.parametrize("full_moves, expected", [(9, False), (10, True)])
def test_short_games_are_stored_but_not_analyzed(full_moves, expected):
    game = parse_game(make_raw(moves=shuffle(full_moves)), PLAYER)
    assert (game["move_count"], game["for_analysis"]) == (full_moves, expected)


@pytest.mark.parametrize("codes", [("win", "abandoned"), ("abandoned", "win")])
def test_abandoned_games_are_flagged_and_not_analyzed(codes):
    game = parse_game(make_raw(codes=codes, moves=shuffle(10)), PLAYER)
    assert game["abandoned"] is True
    assert game["for_analysis"] is False


def test_aborted_and_empty_games_are_not_analyzed():
    aborted = parse_game(make_raw(codes=("aborted", "aborted"), moves=shuffle(10), score="*"), PLAYER)
    empty = parse_game(make_raw(moves=""), PLAYER)
    assert (aborted["result"], aborted["for_analysis"]) == ("no result", False)
    assert (empty["move_count"], empty["for_analysis"]) == (0, False)


# --- Year limits ---

def test_year_uses_new_york_time():
    times = {
        "before": utc(2026, 1, 1, 4, 59),  # Dec 31, 2025, 11:59 PM in New York
        "first": utc(2026, 1, 1, 5, 0),
        "last": utc(2027, 1, 1, 4, 59),    # Dec 31, 2026, 11:59 PM in New York
        "after": utc(2027, 1, 1, 5, 0),
    }
    raw_games = [make_raw(url=name, end_time=time) for name, time in times.items()]
    games = script.select_games(raw_games, PLAYER, 2026)
    assert [game["url"] for game in games] == ["first", "last"]


# --- Downloading and storing ---

def test_fetch_reads_only_the_needed_months(monkeypatch):
    root = f"{chesscom.API_ROOT}/testplayer/games"
    answers = {
        f"{root}/archives": {"archives": [
            f"{root}/{month}" for month in ("2025/12", "2026/01", "2027/01", "2027/02")]},
        f"{root}/2026/01": {"games": ["january game"]},
        f"{root}/2027/01": {"games": ["next january game"]},
    }
    # Any other month would raise a KeyError here.
    monkeypatch.setattr(chesscom, "get_json", lambda url: answers[url])
    assert chesscom.fetch_games(PLAYER, 2026) == ["january game", "next january game"]


def test_saving_twice_updates_instead_of_duplicating():
    connection = open_database(":memory:")
    game = parse_game(make_raw(), PLAYER)
    save_games(connection, [game])
    save_games(connection, [{**game, "player_rating": 1510}])
    rows = connection.execute("SELECT * FROM games").fetchall()
    assert len(rows) == 1
    assert dict(rows[0]) == {**game, "player_rating": 1510}
