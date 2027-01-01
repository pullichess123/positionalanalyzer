"""Saves parsed games in a SQLite database (a single file on disk)."""

import sqlite3

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS games (
    url             TEXT PRIMARY KEY,  -- unique per game, so reruns never duplicate
    ended_at_utc    TEXT NOT NULL,
    date            TEXT NOT NULL,     -- New York date the game ended, YYYY-MM-DD
    time_class      TEXT NOT NULL,     -- bullet, blitz, rapid or daily
    time_control    TEXT NOT NULL,     -- seconds, e.g. 600 or 900+10
    rated           INTEGER NOT NULL,  -- SQLite stores True/False as 1/0
    color           TEXT NOT NULL,     -- the color our player had
    opponent        TEXT NOT NULL,
    player_rating   INTEGER NOT NULL,  -- Chess.com reports ratings after the game
    opponent_rating INTEGER NOT NULL,
    result          TEXT NOT NULL,     -- our player's win, draw, loss or no result
    score           TEXT NOT NULL,     -- 1-0, 0-1, 1/2-1/2 or *
    ending          TEXT NOT NULL,     -- resigned, checkmated, agreed, ...
    abandoned       INTEGER NOT NULL,
    for_analysis    INTEGER NOT NULL,  -- 1 if later blocks should study this game
    move_count      INTEGER NOT NULL,
    eco             TEXT,
    opening         TEXT,
    pgn             TEXT NOT NULL
)
"""

# ":url" and the other names are filled in from each game's dict. SQLite inserts
# them safely as data. REPLACE overwrites a game that is already stored.
SAVE_GAME = """
INSERT OR REPLACE INTO games VALUES (
    :url, :ended_at_utc, :date, :time_class, :time_control, :rated, :color,
    :opponent, :player_rating, :opponent_rating, :result, :score, :ending,
    :abandoned, :for_analysis, :move_count, :eco, :opening, :pgn
)
"""


def open_database(path):
    """Open the database, creating the file and its table if needed."""
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row  # Lets us write row["opening"], not row[17]
    connection.execute(CREATE_TABLE)
    return connection


def save_games(connection, games):
    """Save all the games, or none of them if something goes wrong."""
    with connection:
        connection.executemany(SAVE_GAME, games)
