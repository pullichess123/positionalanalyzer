"""Block 1: download a year of Chess.com games into SQLite.

Run `python fetch_games.py`. It is safe to run again whenever there are new games.
"""

import json
from pathlib import Path

from positional_analyzer.chesscom import fetch_games
from positional_analyzer.parser import parse_game
from positional_analyzer.storage import open_database, save_games

PROJECT = Path(__file__).parent
CONFIG_PATH = PROJECT / "config.json"
DATABASE_PATH = PROJECT / "data" / "games.db"


def select_games(raw_games, username, year):
    """Parse the raw games, keeping standard games from `year` (New York time)."""
    parsed = [parse_game(raw, username) for raw in raw_games]
    return [game for game in parsed if game and game["date"].startswith(f"{year}-")]


def main():
    if not CONFIG_PATH.exists():
        raise SystemExit("Copy config.example.json to config.json and fill in the username.")
    config = json.loads(CONFIG_PATH.read_text())
    username, year = config["username"], config["year"]

    raw_games = fetch_games(username, year)
    games = select_games(raw_games, username, year)

    DATABASE_PATH.parent.mkdir(exist_ok=True)
    connection = open_database(DATABASE_PATH)
    save_games(connection, games)
    connection.close()

    print(f"Downloaded {len(raw_games)} games and stored {len(games)} standard games from {year}.")
    print(f"{sum(game['for_analysis'] for game in games)} are rated, 10+ minutes and not abandoned.")


if __name__ == "__main__":
    main()
