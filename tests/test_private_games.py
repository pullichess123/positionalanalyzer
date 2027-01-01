"""Checks real games in the local database against known results.

The expected results name real people, so they live in tests/private_games.json,
which git ignores. Without that file and a database, this test is skipped.
"""

import json
from pathlib import Path

import pytest

from fetch_games import DATABASE_PATH
from positional_analyzer.storage import open_database

EXPECTED_PATH = Path(__file__).parent / "private_games.json"


@pytest.mark.skipif(not (EXPECTED_PATH.exists() and DATABASE_PATH.exists()),
                    reason="needs the private expected results and database")
def test_known_games_are_stored_correctly():
    connection = open_database(DATABASE_PATH)
    for expected in json.loads(EXPECTED_PATH.read_text()):
        rows = connection.execute(
            "SELECT * FROM games WHERE opponent = ? COLLATE NOCASE AND date = ?",
            (expected["opponent"], expected["date"]),
        ).fetchall()
        matches = [row for row in rows if row["move_count"] == expected["move_count"]]
        assert len(matches) == 1, f"{expected['opponent']}: found {[dict(r) for r in rows]}"
        stored = dict(matches[0])
        # The opening is matched by its main name, since Chess.com adds the variation.
        opening = expected.pop("opening", "")
        assert opening in stored["opening"]
        assert {key: stored[key] for key in expected} == expected
    connection.close()
