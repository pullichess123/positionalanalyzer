"""Counts where the player's errors cluster: by phase, opening, piece and clock."""

import re
from collections import Counter

ERRORS = ("inaccuracy", "mistake", "blunder")


def opening_family(move):
    """Shorten "French Defense Advance Variation 3...c5" to "French Defense (black)"."""
    name = move["opening"] or "Unknown"
    match = re.match(r".*?\b(Defense|Opening|Game|Gambit|Attack|System)\b", name)
    return f"{match.group() if match else name} ({move['color']})"


def time_left(move):
    """Group the clock time the player had when they started thinking."""
    seconds = move["seconds_left"]
    if seconds is None:
        return "unknown"
    if seconds < 60:
        return "under 1 min"
    if seconds < 180:
        return "1-3 min"
    if seconds < 300:
        return "3-5 min"
    return "5+ min"


GROUPINGS = {
    "Game phase": lambda move: move["phase"],
    "Opening": opening_family,
    "Piece moved": lambda move: move["piece"],
    "Time left": time_left,
}


def count_errors(moves, grouping):
    """Count moves and errors in each group, with the most-played group first.

    `errors_per_100` is what to compare: a group can have many errors only
    because the player made many moves there.
    """
    totals, labels = Counter(), Counter()
    for move in moves:
        group = grouping(move)
        totals[group] += 1
        labels[group, move["label"]] += 1

    rows = []
    for group, total in totals.most_common():
        counts = {label: labels[group, label] for label in ERRORS}
        errors = sum(counts.values())
        rows.append({"group": group, "moves": total, **counts,
                     "errors_per_100": 100 * errors / total})
    return rows
