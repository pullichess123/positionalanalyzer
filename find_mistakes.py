"""Block 2: judge the player's moves with Stockfish and save them.

`python find_mistakes.py` checks the same 20 randomly chosen games every time.
Games under 10 moves are skipped, so slightly fewer may be analyzed.
`python find_mistakes.py --all` checks every game. Each game is saved as soon as it is
finished. If you stop the program, run it again and it continues where it left off.
"""

import argparse
import random
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed

import chess

from fetch_games import DATABASE_PATH
from puzzle_trainer.engine import DEPTH, Evaluator
from puzzle_trainer.mistakes import judge_moves
from puzzle_trainer.storage import open_database, rated_rapid_games, save_judged_game

PROCESSES = 4  # Each one runs its own Stockfish
SAMPLE_SIZE = 20
SEED = 2026  # Any fixed number works. Changing it picks a different 20 games.


def choose_sample(games):
    """Pick the same random games each time, as long as no games are added."""
    sample = random.Random(SEED).sample(games, min(SAMPLE_SIZE, len(games)))
    return sorted(sample, key=lambda game: game["ended_at_utc"])


def judge_game(database_path, game, depth):
    """Judge one game. This runs in a separate process, which only reads the database."""
    connection = open_database(database_path)
    with Evaluator(connection, depth) as evaluator:
        moves = judge_moves(game, evaluator.evaluate)
    connection.close()
    return moves, evaluator.new_evaluations, evaluator.lookups


def judge_games(database_path, games, depth=DEPTH):
    """Judge several games at once, saving each one as soon as it is finished.

    Yields (game, moves, positions Stockfish judged, positions found in the cache).
    """
    connection = open_database(database_path)
    pool = ProcessPoolExecutor(PROCESSES)
    try:
        # A "future" stands for a result that isn't ready yet.
        futures = {pool.submit(judge_game, database_path, dict(game), depth): game
                   for game in games}
        for future in as_completed(futures):
            game = futures[future]
            moves, new_evaluations, lookups = future.result()
            save_judged_game(connection, game["url"], moves, new_evaluations)
            yield game, moves, len(new_evaluations), lookups
    finally:
        pool.shutdown(cancel_futures=True)  # If something failed, don't start more games
        connection.close()


def format_score(cp, mate):
    """Write a score the way chess sites do: +1.50, or #-3 for getting mated in 3."""
    return f"#{mate}" if mate is not None else f"{cp / 100:+.2f}"


def describe(move):
    """Write a judged move as one line, in normal chess notation."""
    board = chess.Board(move["fen"])
    played, best = (board.san(chess.Move.from_uci(move[key]))
                    for key in ("played_move", "best_move"))
    dots = "." if board.turn == chess.WHITE else "..."
    before = format_score(move["before_cp"], move["before_mate"])
    after = format_score(move["after_cp"], move["after_mate"])
    return (f"{move['label']:<11} {move['move_number']}{dots} {played} (best: {best})  "
            f"{before} -> {after}  (-{move['points_lost']:.2f})")


def main():
    parser = argparse.ArgumentParser(description="Find the player's mistakes with Stockfish.")
    parser.add_argument("--all", action="store_true", help="check every game, not just 20")
    check_all = parser.parse_args().all

    connection = open_database(DATABASE_PATH)
    games = rated_rapid_games(connection)
    if not check_all:
        games = choose_sample(games)
    # Drop short games after choosing, so this rule doesn't change which games are picked.
    chosen = len(games)
    games = [game for game in games if game["for_analysis"]]
    print(f"Skipping {chosen - len(games)} of {chosen} games: under 10 moves.")

    connection.close()

    labels = Counter()
    judged = cached = 0
    started = time.perf_counter()
    results = judge_games(DATABASE_PATH, games)
    for number, (game, moves, new, lookups) in enumerate(results, start=1):
        labels.update(move["label"] for move in moves)
        judged += new
        cached += lookups
        print(f"\n[{number}/{len(games)}] {game['date']}  {game['color']}  {game['url']}", flush=True)
        for move in moves:
            if move["label"]:
                print("  " + describe(move))

    print(f"\n{len(games)} games: {labels['inaccuracy']} inaccuracies, "
          f"{labels['mistake']} mistakes, {labels['blunder']} blunders "
          f"in {sum(labels.values())} moves.")
    print(f"Stockfish judged {judged} positions and {cached} came from "
          f"the cache, in {time.perf_counter() - started:.0f} seconds.")


if __name__ == "__main__":
    main()
