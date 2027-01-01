"""Downloads games from Chess.com's public API (no login or key needed).

Chess.com groups a player's games into one "archive" per month. We ask for the
list of archives, keep the months we need, and download those one at a time.
"""

import json
import urllib.request

API_ROOT = "https://api.chess.com/pub/player"
USER_AGENT = "positional-pattern-analyzer"  # Chess.com may reject requests without one


def get_json(url):
    """Download a URL and turn its JSON into Python dicts and lists."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def archives_for_year(archive_urls, year):
    """Keep the archives that can contain games from `year` in New York time.

    New York is behind UTC, so a game that ends late on Dec 31 in New York ends
    on Jan 1 in UTC. We therefore include the following January as well. Games
    that are really from the next year are removed later, by their date.
    """
    wanted = {f"{year}/{month:02d}" for month in range(1, 13)}
    wanted.add(f"{year + 1}/01")
    # An archive URL ends in ".../games/2026/03", so its last 7 characters are the month.
    return [url for url in archive_urls if url[-7:] in wanted]


def fetch_games(username, year):
    """Return the raw games from every archive that matters for `year`."""
    listing = get_json(f"{API_ROOT}/{username.lower()}/games/archives")
    games = []
    for url in archives_for_year(listing["archives"], year):
        games.extend(get_json(url)["games"])
    return games
