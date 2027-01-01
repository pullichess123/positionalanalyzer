"""Turns one raw Chess.com game into the flat row that we store."""

import io
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import chess
import chess.pgn

NEW_YORK = ZoneInfo("America/New_York")
MIN_ANALYSIS_SECONDS = 10 * 60
MIN_ANALYSIS_MOVES = 10  # Shorter games are stored, but not analyzed

# Chess.com gives each player a result code. This is what each one means for them.
RESULTS = {
    "win": "win",
    "agreed": "draw",
    "repetition": "draw",
    "stalemate": "draw",
    "insufficient": "draw",
    "50move": "draw",
    "timevsinsufficient": "draw",
    "resigned": "loss",
    "checkmated": "loss",
    "timeout": "loss",
    "abandoned": "loss",
    "lose": "loss",
    "aborted": "no result",  # Cancelled, so nobody won or lost
}


def base_seconds(time_control):
    """Return the starting clock time: "600" and "600+5" both give 600.

    Daily games look like "1/86400" (one move per day). They have no starting
    clock, so they return None.
    """
    if "/" in time_control:
        return None
    return int(time_control.split("+")[0])


def opening_name(eco_url):
    """Read the opening's name from the end of its Chess.com link.

    ".../openings/English-Opening" becomes "English Opening". Hyphens become
    spaces, except between two O's, so castling still reads "O-O".
    """
    if not eco_url:
        return None
    return re.sub(r"(?<!O)-|-(?!O)", " ", eco_url.rstrip("/").split("/")[-1])


def parse_game(raw, username):
    """Return a dict describing the game, or None if it isn't standard chess."""
    if raw.get("rules") != "chess" or not raw.get("pgn"):
        return None  # A variant such as Chess960, or a game with no moves saved

    game = chess.pgn.read_game(io.StringIO(raw["pgn"]))
    if game.errors:
        raise ValueError(f"Could not read the moves of {raw['url']}: {game.errors}")
    if game.board().fen() != chess.STARTING_FEN:
        return None  # Started from a custom position

    color = "white" if raw["white"]["username"].lower() == username.lower() else "black"
    opponent_color = "black" if color == "white" else "white"
    player, opponent = raw[color], raw[opponent_color]
    if player["username"].lower() != username.lower():
        raise ValueError(f"The player is not in {raw['url']}")

    ended_at = datetime.fromtimestamp(raw["end_time"], tz=timezone.utc)
    move_count = (game.end().ply() + 1) // 2  # A White move plus Black's reply is one move
    result = RESULTS[player["result"]]  # An unknown code stops here with a KeyError
    abandoned = "abandoned" in (player["result"], opponent["result"])
    base = base_seconds(raw["time_control"])
    long_enough = base is not None and base >= MIN_ANALYSIS_SECONDS

    return {
        "url": raw["url"],
        "ended_at_utc": ended_at.isoformat(),
        "date": ended_at.astimezone(NEW_YORK).date().isoformat(),
        "time_class": raw["time_class"],
        "time_control": raw["time_control"],
        "rated": raw["rated"],
        "color": color,
        "opponent": opponent["username"],
        "player_rating": player["rating"],
        "opponent_rating": opponent["rating"],
        "result": result,
        "score": game.headers["Result"],
        # How the game ended: the loser's code, or the shared code for a draw.
        "ending": opponent["result"] if player["result"] == "win" else player["result"],
        "abandoned": abandoned,
        "for_analysis": (
            raw["rated"]
            and long_enough
            and not abandoned
            and result != "no result"
            and move_count >= MIN_ANALYSIS_MOVES
        ),
        "move_count": move_count,
        "eco": game.headers.get("ECO"),
        "opening": opening_name(raw.get("eco") or game.headers.get("ECOUrl")),
        "pgn": raw["pgn"],
    }
