"""Block 2: find the player's mistakes with Stockfish and save them.

`python find_mistakes.py` checks the same 20 randomly chosen games every time.
`python find_mistakes.py --all` checks every game. Finished work is never repeated.
"""

import argparse
import random
import time

import chess

from fetch_games import DATABASE_PATH
from puzzle_trainer.engine import Evaluator
from puzzle_trainer.mistakes import find_mistakes
from puzzle_trainer.storage import games_to_analyze, open_database, save_mistakes

SAMPLE_SIZE = 20
SEED = 2026  # Any fixed number works. Changing it picks a different 20 games.


def choose_sample(games):
    """Pick the same random games each time, as long as no games are added."""
    sample = random.Random(SEED).sample(games, min(SAMPLE_SIZE, len(games)))
    return sorted(sample, key=lambda game: game["ended_at_utc"])


def format_score(cp, mate):
    """Write a score the way chess sites do: +1.50, or #-3 for getting mated in 3."""
    return f"#{mate}" if mate is not None else f"{cp / 100:+.2f}"


def describe(mistake):
    """Write a mistake as one line, with moves in normal chess notation."""
    board = chess.Board(mistake["fen"])
    played, best = (board.san(chess.Move.from_uci(mistake[key]))
                    for key in ("played_move", "best_move"))
    dots = "." if board.turn == chess.WHITE else "..."
    before = format_score(mistake["before_cp"], mistake["before_mate"])
    after = format_score(mistake["after_cp"], mistake["after_mate"])
    return f"{mistake['move_number']}{dots} {played} (best: {best})  {before} -> {after}"


def main():
    parser = argparse.ArgumentParser(description="Find the player's mistakes with Stockfish.")
    parser.add_argument("--all", action="store_true", help="check every game, not just 20")
    check_all = parser.parse_args().all

    connection = open_database(DATABASE_PATH)
    games = games_to_analyze(connection)
    if not check_all:
        games = choose_sample(games)

    total = 0
    started = time.perf_counter()
    with Evaluator(connection) as evaluator:
        for number, game in enumerate(games, start=1):
            mistakes = find_mistakes(game, evaluator.evaluate)
            save_mistakes(connection, game["url"], mistakes)
            total += len(mistakes)
            print(f"\n[{number}/{len(games)}] {game['date']}  {game['color']}  {game['url']}")
            for mistake in mistakes:
                print("  " + describe(mistake))
    connection.close()

    print(f"\nFound {total} mistakes in {len(games)} games.")
    print(f"Stockfish judged {evaluator.calls} positions and {evaluator.lookups} came from "
          f"the cache, in {time.perf_counter() - started:.0f} seconds.")


if __name__ == "__main__":
    main()
