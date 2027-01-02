"""Show where the player's errors cluster, using the moves judged so far.

Run `python find_mistakes.py` first. This only reads the database, so it is instant.
"""

from fetch_games import DATABASE_PATH
from puzzle_trainer.patterns import GROUPINGS, count_errors
from puzzle_trainer.storage import judged_moves, open_database


def main():
    connection = open_database(DATABASE_PATH)
    moves = judged_moves(connection)
    connection.close()

    games = len({move["game_url"] for move in moves})
    print(f"{len(moves)} moves from {games} games")
    for title, grouping in GROUPINGS.items():
        print(f"\n{title:<32}{'moves':>7}{'inacc.':>8}{'mistakes':>10}{'blunders':>10}"
              f"{'errors per 100':>16}")
        for row in count_errors(moves, grouping):
            print(f"{row['group']:<32}{row['moves']:>7}{row['inaccuracy']:>8}"
                  f"{row['mistake']:>10}{row['blunder']:>10}{row['errors_per_100']:>16.1f}")


if __name__ == "__main__":
    main()
