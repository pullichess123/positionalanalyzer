"""Block 3: turn the player's errors into puzzles with one clear answer.

`python make_puzzles.py` checks the games listed in data/sample_games.txt.
`python make_puzzles.py --all` checks every game. Stockfish's answers are saved as
each game finishes, so you can stop the program and continue later.

Either way, the saved puzzles are replaced by the ones from the games checked. After a
sample run, `--all` brings the full set back within seconds, since it's all cached.
"""

import argparse
import time
from collections import Counter, defaultdict
from functools import partial

from fetch_games import DATABASE_PATH, PROJECT
from puzzle_trainer.engine import DEPTH, Evaluator
from puzzle_trainer.parallel import in_parallel
from puzzle_trainer.patterns import ERRORS
from puzzle_trainer.puzzles import build_puzzles, count_times_wrong, label_with_new_evals
from puzzle_trainer.storage import (
    find_errors, find_top_moves, open_database, replace_puzzles, save_top_moves,
)

SAMPLE_PATH = PROJECT / "data" / "sample_games.txt"
WIDER_GAP = 0.10  # Only reported, to show what a stricter rule would keep


def check_positions(database_path, depth, fens):
    """Find the two best moves in one game's positions. This runs in a separate process."""
    connection = open_database(database_path)
    with Evaluator(connection, depth) as evaluator:
        for fen in fens:
            evaluator.top_moves(fen)
    connection.close()
    return evaluator.new_top_moves, evaluator.lookups


def check_errors(database_path, errors, depth=DEPTH):
    """Check every error's position, saving after each game. Returns (new, cached)."""
    fens_by_game = defaultdict(list)
    for error in errors:
        fens_by_game[error["game_url"]].append(error["fen"])

    connection = open_database(database_path)
    new = cached = 0
    work = partial(check_positions, database_path, depth)
    for _, (rows, lookups) in in_parallel(work, [tuple(fens) for fens in fens_by_game.values()]):
        save_top_moves(connection, rows)
        new += len(rows)
        cached += lookups
    connection.close()
    return new, cached


def load_top_moves(connection, errors):
    """Map each error's position to its two best moves, for the installed Stockfish."""
    with Evaluator(connection) as evaluator:
        engine = evaluator.name
    return {error["fen"]: find_top_moves(connection, error["fen"], DEPTH, engine)
            for error in errors}


def print_row(title, labels):
    """Print one line of the report: the total, then the count for each label."""
    counts = Counter(labels)
    print(f"{title:<32}{len(labels):>7}"
          + "".join(f"{counts[label]:>12}" for label in ERRORS))


def print_report(errors, top_moves, puzzles, skipped, wider_puzzles):
    games = len({error["game_url"] for error in errors})
    print(f"\n{len(errors)} errors from {games} games\n")
    print(f"{'':<32}{'total':>7}" + "".join(f"{label:>12}" for label in ERRORS))
    print_row("Checked", [error["label"] for error in errors])
    print_row("Kept", [puzzle["label"] for puzzle in puzzles])

    reasons = defaultdict(list)
    for error, reason in skipped:
        reasons[reason].append(error["label"])
    for reason, labels in sorted(reasons.items(), key=lambda item: -len(item[1])):
        print_row(f"Skipped: {reason}", labels)

    print_row(f"Kept with a {WIDER_GAP:.2f} gap", [puzzle["label"] for puzzle in wider_puzzles])

    kept = {(puzzle["game_url"], puzzle["move_number"]) for puzzle in puzzles}
    changes = Counter()
    for error in errors:
        if (error["game_url"], error["move_number"]) in kept:
            new_label = label_with_new_evals(error, top_moves[error["fen"]])
            if new_label != error["label"]:
                changes[error["label"], new_label or "no label"] += 1
    print(f"\nKept puzzles whose label no longer fits the new evals: {sum(changes.values())}")
    for (old, new), count in changes.most_common():
        print(f"  {old} -> {new}: {count}")


def main():
    parser = argparse.ArgumentParser(description="Turn the player's errors into puzzles.")
    parser.add_argument("--all", action="store_true", help="check every game, not just the sample")
    check_all = parser.parse_args().all

    connection = open_database(DATABASE_PATH)
    errors = find_errors(connection)
    times_wrong = count_times_wrong(errors)  # Always counts every game, even for the sample
    if not check_all:
        if not SAMPLE_PATH.exists():
            raise SystemExit(f"List some game links in {SAMPLE_PATH}, one per line, or use --all.")
        sample = set(SAMPLE_PATH.read_text().split())
        errors = [error for error in errors if error["game_url"] in sample]

    started = time.perf_counter()
    new, cached = check_errors(DATABASE_PATH, errors)
    print(f"Stockfish checked {new} positions and {cached} came from the cache, "
          f"in {time.perf_counter() - started:.0f} seconds.")

    top_moves = load_top_moves(connection, errors)
    puzzles, skipped = build_puzzles(errors, top_moves, times_wrong)
    wider_puzzles, _ = build_puzzles(errors, top_moves, times_wrong, min_gap=WIDER_GAP)
    replace_puzzles(connection, puzzles)
    connection.close()
    print_report(errors, top_moves, puzzles, skipped, wider_puzzles)


if __name__ == "__main__":
    main()
