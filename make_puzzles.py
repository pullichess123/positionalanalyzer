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
from puzzle_trainer.engine import DEPTH, RECHECK_DEPTH, Evaluator
from puzzle_trainer.parallel import in_parallel
from puzzle_trainer.patterns import ERRORS
from puzzle_trainer.puzzles import (
    build_puzzles, count_times_wrong, passes_screening, score_played_move,
)
from puzzle_trainer.storage import (
    find_errors, open_database, replace_puzzles, save_top_moves,
)

SAMPLE_PATH = PROJECT / "data" / "sample_games.txt"
GAPS_TO_COMPARE = (0.05, 0.07, 0.08, 0.10)  # Only reported, to show what each would keep
PROGRESS_EVERY = 25  # Games between progress messages


def check_game(database_path, depth, judge_played, errors):
    """Ask Stockfish about one game's errors. This runs in a separate process.

    With judge_played, the player's own moves are evaluated too.
    """
    connection = open_database(database_path)
    with Evaluator(connection, depth) as evaluator:
        for error in errors:
            evaluator.top_moves(error["fen"])
            if judge_played:
                score_played_move(error, evaluator.evaluate)
    connection.close()
    return evaluator.new_top_moves, evaluator.new_evaluations, evaluator.lookups


def check_errors(database_path, errors, depth, judge_played=False):
    """Check every error, saving after each game. Prints how much work was needed."""
    errors_by_game = defaultdict(list)
    for error in errors:
        errors_by_game[error["game_url"]].append(dict(error))

    started = time.perf_counter()
    connection = open_database(database_path)
    new = cached = 0
    work = partial(check_game, database_path, depth, judge_played)
    results = in_parallel(work, list(errors_by_game.values()))
    for done, (_, (top_moves, evaluations, lookups)) in enumerate(results, start=1):
        save_top_moves(connection, top_moves, evaluations)
        new += len(top_moves) + len(evaluations)
        cached += lookups
        if done % PROGRESS_EVERY == 0:
            minutes = (time.perf_counter() - started) / 60
            print(f"  depth {depth}: {done}/{len(errors_by_game)} games, {minutes:.0f} min",
                  flush=True)
    connection.close()
    print(f"Depth {depth}: {len(errors)} errors, {new} new searches, {cached} from the cache, "
          f"{time.perf_counter() - started:.0f} seconds", flush=True)
    return new, cached


def screen(connection, errors):
    """Map each error's position to its two best moves at the lower depth."""
    with Evaluator(connection, DEPTH) as evaluator:
        return {error["fen"]: evaluator.top_moves(error["fen"]) for error in errors}


def recheck(connection, errors):
    """Map each error to its two best moves and the score of his move, at the higher depth."""
    with Evaluator(connection, RECHECK_DEPTH) as evaluator:
        return {
            (error["game_url"], error["move_number"]): (
                evaluator.top_moves(error["fen"]), score_played_move(error, evaluator.evaluate))
            for error in errors
        }


def print_row(title, labels):
    """Print one line of the report: the total, then the count for each label."""
    counts = Counter(labels)
    print(f"{title:<48}{len(labels):>7}"
          + "".join(f"{counts[label]:>12}" for label in ERRORS))


def print_report(errors, puzzles, skipped, puzzles_by_gap):
    games = len({error["game_url"] for error in errors})
    print(f"\n{len(errors)} errors from {games} games. These rows use the original labels:\n")
    header = f"{'':<48}{'total':>7}" + "".join(f"{label:>12}" for label in ERRORS)
    print(header)
    print_row("Checked", [error["label"] for error in errors])

    reasons = defaultdict(list)
    for error, reason, depth in skipped:
        reasons[depth, reason].append(error["label"])
    for (depth, reason), labels in sorted(reasons.items(), key=lambda r: (r[0][0], -len(r[1]))):
        print_row(f"Skipped at depth {depth}: {reason}", labels)

    old_labels = {(error["game_url"], error["move_number"]): error["label"] for error in errors}
    changes = Counter()
    for puzzle in puzzles:
        old = old_labels[puzzle["game_url"], puzzle["move_number"]]
        if old != puzzle["label"]:
            changes[f"{old} -> {puzzle['label']}"] += 1

    print(f"\nThese rows use the labels from depth {RECHECK_DEPTH}:\n\n{header}")
    print_row("Kept", [puzzle["label"] for puzzle in puzzles])
    for phase in ("opening", "middlegame", "endgame"):
        print_row(f"  {phase}", [p["label"] for p in puzzles if p["phase"] == phase])
    print()
    for gap, kept in puzzles_by_gap.items():
        print_row(f"Kept with a {gap:.2f} gap", [puzzle["label"] for puzzle in kept])
    print(f"\nPuzzles with a changed label: {sum(changes.values())}")
    for change, count in changes.most_common():
        print(f"  {change}: {count}")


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

    check_errors(DATABASE_PATH, errors, DEPTH)
    screened = screen(connection, errors)
    passed = [error for error in errors if passes_screening(error, screened)]
    check_errors(DATABASE_PATH, passed, RECHECK_DEPTH, judge_played=True)
    rechecked = recheck(connection, passed)

    puzzles, skipped = build_puzzles(errors, screened, rechecked, times_wrong)
    puzzles_by_gap = {gap: build_puzzles(errors, screened, rechecked, times_wrong, gap)[0]
                      for gap in GAPS_TO_COMPARE}
    replace_puzzles(connection, puzzles)
    connection.close()
    print_report(errors, puzzles, skipped, puzzles_by_gap)


if __name__ == "__main__":
    main()
