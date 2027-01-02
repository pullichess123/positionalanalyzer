"""Saves games, evaluations, judged moves and puzzles in one SQLite database file."""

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

# Every move our player made, good or bad. Here + is good for them, whichever color they had.
CREATE_MOVES = """
CREATE TABLE IF NOT EXISTS moves (
    game_url     TEXT NOT NULL,
    move_number  INTEGER NOT NULL,
    fen          TEXT NOT NULL,  -- the position before the move
    played_move  TEXT NOT NULL,
    best_move    TEXT NOT NULL,
    before_cp    INTEGER,
    before_mate  INTEGER,
    after_cp     INTEGER,
    after_mate   INTEGER,        -- 0 if the move gave checkmate
    points_lost  REAL NOT NULL,  -- expected points, from 0 to 1
    label        TEXT,           -- inaccuracy, mistake, blunder, or NULL for a fine move
    phase        TEXT NOT NULL,  -- opening, middlegame or endgame
    piece        TEXT NOT NULL,  -- the piece that was moved
    seconds_left REAL,           -- on the player's clock when they started thinking
    PRIMARY KEY (game_url, move_number)
)
"""

# Stockfish's two best moves in the positions where the player went wrong.
# As in evaluations, + is good for White and one of cp and mate is always NULL.
CREATE_TOP_MOVES = """
CREATE TABLE IF NOT EXISTS top_moves (
    fen         TEXT NOT NULL,
    depth       INTEGER NOT NULL,
    engine      TEXT NOT NULL,
    best_move   TEXT NOT NULL,
    best_cp     INTEGER,
    best_mate   INTEGER,
    second_move TEXT NOT NULL,
    second_cp   INTEGER,
    second_mate INTEGER,
    best_line   TEXT NOT NULL,  -- the best move and what should follow, separated by spaces
    PRIMARY KEY (fen, depth, engine)
)
"""

# Here + is good for the player. The game and move number identify a puzzle, so
# attempts saved in later blocks still match after the puzzles are rebuilt.
CREATE_PUZZLES = """
CREATE TABLE IF NOT EXISTS puzzles (
    game_url     TEXT NOT NULL,
    move_number  INTEGER NOT NULL,
    fen          TEXT NOT NULL,
    label        TEXT NOT NULL,     -- from the deeper recheck, so it can differ from moves
    played_move  TEXT NOT NULL,
    best_move    TEXT NOT NULL,
    best_cp      INTEGER,
    best_mate    INTEGER,
    second_move  TEXT NOT NULL,
    second_cp    INTEGER,
    second_mate  INTEGER,
    best_line    TEXT NOT NULL,
    phase        TEXT NOT NULL,
    opening      TEXT,
    date         TEXT NOT NULL,
    seconds_left REAL,
    times_wrong  INTEGER NOT NULL,  -- how often the player went wrong in this position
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

# Two processes can judge the same opening position at once. IGNORE keeps the first answer.
SAVE_EVALUATION = """
INSERT OR IGNORE INTO evaluations VALUES (:fen, :depth, :engine, :cp, :mate, :best_move)
"""

SAVE_MOVE = """
INSERT INTO moves VALUES (
    :game_url, :move_number, :fen, :played_move, :best_move,
    :before_cp, :before_mate, :after_cp, :after_mate,
    :points_lost, :label, :phase, :piece, :seconds_left
)
"""

SAVE_TOP_MOVES = """
INSERT OR IGNORE INTO top_moves VALUES (
    :fen, :depth, :engine, :best_move, :best_cp, :best_mate,
    :second_move, :second_cp, :second_mate, :best_line
)
"""

SAVE_PUZZLE = """
INSERT INTO puzzles VALUES (
    :game_url, :move_number, :fen, :label, :played_move, :best_move, :best_cp, :best_mate,
    :second_move, :second_cp, :second_mate, :best_line, :phase, :opening, :date,
    :seconds_left, :times_wrong
)
"""


def open_database(path):
    """Open the database, creating the file and its tables if needed."""
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row  # Lets us write row["opening"], not row[17]
    for create_table in (CREATE_GAMES, CREATE_EVALUATIONS, CREATE_MOVES,
                         CREATE_TOP_MOVES, CREATE_PUZZLES):
        connection.execute(create_table)
    return connection


def save_games(connection, games):
    """Save all the games, or none of them if something goes wrong."""
    with connection:
        connection.executemany(SAVE_GAME, games)


def rated_rapid_games(connection):
    """Return every finished rated rapid game with moves, always in the same order.

    This includes games that are too short to study, which have for_analysis = 0.
    """
    return connection.execute(
        "SELECT * FROM games WHERE rated AND time_class = 'rapid' AND NOT abandoned "
        "AND result <> 'no result' AND move_count > 0 ORDER BY url"
    ).fetchall()


def find_evaluation(connection, fen, depth, engine):
    """Return the saved evaluation of a position, or None if there isn't one."""
    return connection.execute(
        "SELECT * FROM evaluations WHERE fen = ? AND depth = ? AND engine = ?",
        (fen, depth, engine),
    ).fetchone()


def save_judged_game(connection, game_url, moves, evaluations):
    """Save a game's new evaluations and replace its moves, so reruns leave no duplicates."""
    with connection:
        connection.executemany(SAVE_EVALUATION, evaluations)
        connection.execute("DELETE FROM moves WHERE game_url = ?", (game_url,))
        connection.executemany(SAVE_MOVE, moves)


def judged_moves(connection):
    """Return every judged move, along with the color and opening of its game."""
    return connection.execute(
        "SELECT moves.*, games.color, games.opening FROM moves "
        "JOIN games ON games.url = moves.game_url"
    ).fetchall()


def find_errors(connection):
    """Return every inaccuracy, mistake and blunder, from the oldest game to the newest."""
    return connection.execute(
        "SELECT moves.*, games.opening, games.date, games.pgn FROM moves "
        "JOIN games ON games.url = moves.game_url WHERE label IS NOT NULL "
        "ORDER BY games.ended_at_utc, game_url, move_number"
    ).fetchall()


def find_top_moves(connection, fen, depth, engine):
    """Return the saved top two moves for a position, or None if there aren't any."""
    return connection.execute(
        "SELECT * FROM top_moves WHERE fen = ? AND depth = ? AND engine = ?",
        (fen, depth, engine),
    ).fetchone()


def save_top_moves(connection, rows, evaluations):
    """Save the answers Stockfish gave while checking one game's errors."""
    with connection:
        connection.executemany(SAVE_EVALUATION, evaluations)
        connection.executemany(SAVE_TOP_MOVES, rows)


def replace_puzzles(connection, puzzles):
    """Swap in a freshly built set of puzzles, or keep the old set if something fails."""
    with connection:
        connection.execute("DELETE FROM puzzles")
        connection.executemany(SAVE_PUZZLE, puzzles)
