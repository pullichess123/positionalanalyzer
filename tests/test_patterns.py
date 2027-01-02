"""Tests for the pattern report."""

import pytest

from puzzle_trainer.patterns import GROUPINGS, count_errors, opening_family, time_left


@pytest.mark.parametrize("opening, expected", [
    ("French Defense Advance Variation 3...c5", "French Defense (black)"),
    ("English Opening Anglo Scandinavian Defense 2.cxd5", "English Opening (black)"),
    ("Queens Gambit Accepted", "Queens Gambit (black)"),
    ("Something Else", "Something Else (black)"),
    (None, "Unknown (black)"),
])
def test_opening_family(opening, expected):
    assert opening_family({"opening": opening, "color": "black"}) == expected


@pytest.mark.parametrize("seconds, expected", [
    (59.9, "under 1 min"), (60, "1-3 min"), (180, "3-5 min"), (300, "5+ min"), (None, "unknown"),
])
def test_time_left(seconds, expected):
    assert time_left({"seconds_left": seconds}) == expected


def test_count_errors_gives_counts_and_rates():
    labels = {"endgame": ["blunder", None], "opening": [None, "inaccuracy", "mistake", None]}
    moves = [{"phase": phase, "label": label} for phase in labels for label in labels[phase]]
    assert count_errors(moves, GROUPINGS["Game phase"]) == [
        {"group": "opening", "moves": 4, "inaccuracy": 1, "mistake": 1, "blunder": 0,
         "errors_per_100": 50},
        {"group": "endgame", "moves": 2, "inaccuracy": 0, "mistake": 0, "blunder": 1,
         "errors_per_100": 50},
    ]
