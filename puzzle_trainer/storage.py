"""Saves games, evaluations and mistakes in a SQLite database (a single file on disk)."""

import sqlite3

CREATE_GAMES = """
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

# Every position Stockfish has judged, so a rerun can look it up instead of repeating it.
# An evaluation is either a score or a forced mate, so one of cp and mate is always NULL.
CREATE_EVALUATIONS = """
CREATE TABLE IF NOT EXISTS evaluations (
    fen       TEXT NOT NULL,     -- the position, written as one line of text
    depth     INTEGER NOT NULL,  -- how many half-moves ahead Stockfish looked
    engine    TEXT NOT NULL,     -- e.g. Stockfish 19, so versions are never mixed
    cp        INTEGER,           -- hundredths of a pawn, + is good for White
    mate      INTEGER,           -- moves until mate, + if White is mating
    best_move TEXT NOT NULL,     -- start and end squares, e.g. g1f3
    PRIMARY KEY (fen, depth, engine)
)
"""

# Here + is good for our player, whichever color they had.
CREATE_MISTAKES = """
CREATE TABLE IF NOT EXISTS mistakes (
    game_url    TEXT NOT NULL,
    move_number INTEGER NOT NULL,
    fen         TEXT NOT NULL,     -- the position before the mistake
    played_move TEXT NOT NULL,
    best_move   TEXT NOT NULL,
    before_cp   INTEGER,
    before_mate INTEGER,
    after_cp    INTEGER,
    after_mate  INTEGER,
    PRIMARY KEY (game_url, move_number)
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

SAVE_EVALUATION = "INSERT INTO evaluations VALUES (:fen, :depth, :engine, :cp, :mate, :best_move)"

SAVE_MISTAKE = """
INSERT INTO mistakes VALUES (
    :game_url, :move_number, :fen, :played_move, :best_move,
    :before_cp, :before_mate, :after_cp, :after_mate
)
"""


def open_database(path):
    """Open the database, creating the file and its tables if needed."""
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row  # Lets us write row["opening"], not row[17]
    for create_table in (CREATE_GAMES, CREATE_EVALUATIONS, CREATE_MISTAKES):
        connection.execute(create_table)
    return connection


def save_games(connection, games):
    """Save all the games, or none of them if something goes wrong."""
    with connection:
        connection.executemany(SAVE_GAME, games)


def games_to_analyze(connection):
    """Return the rated rapid games worth studying, always in the same order."""
    return connection.execute(
        "SELECT * FROM games WHERE for_analysis AND time_class = 'rapid' ORDER BY url"
    ).fetchall()


def find_evaluation(connection, fen, depth, engine):
    """Return the saved evaluation of a position, or None if there isn't one."""
    return connection.execute(
        "SELECT * FROM evaluations WHERE fen = ? AND depth = ? AND engine = ?",
        (fen, depth, engine),
    ).fetchone()


def save_evaluation(connection, evaluation):
    """Add one evaluation. It becomes permanent when the game's mistakes are saved."""
    connection.execute(SAVE_EVALUATION, evaluation)


def save_mistakes(connection, game_url, mistakes):
    """Replace a game's mistakes, so analyzing it again never leaves duplicates."""
    with connection:
        connection.execute("DELETE FROM mistakes WHERE game_url = ?", (game_url,))
        connection.executemany(SAVE_MISTAKE, mistakes)
