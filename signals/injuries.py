"""Private pregame availability check for NBA props. Nothing from here is posted.

The live lineups page is read first. The fallback is the board our own NBA model publishes,
used only when it was built today.
"""

import datetime as dt
import logging
import re
import threading
import time
from html import unescape

import requests

from .trend_data import ET

log = logging.getLogger(__name__)
LINEUPS = "https://www.rotowire.com/basketball/nba-lineups.php"
BOARD = "https://lolmodel.vercel.app/board.json"
TEAM_FIX = {"GS": "GSW", "NO": "NOP", "NY": "NYK", "SA": "SAS", "PHO": "PHX", "WSH": "WAS", "UTAH": "UTA", "BRK": "BKN", "CHO": "CHA"}
STATUS = {
    "out": "out", "ofs": "out", "out for season": "out", "susp": "suspended", "suspended": "suspended",
    "doubt": "doubtful", "doubtful": "doubtful", "ques": "questionable", "q": "questionable",
    "questionable": "questionable", "gtd": "questionable", "game-time decision": "questionable",
    "prob": "probable", "probable": "probable",
}
BLOCKED = ("out", "doubtful", "suspended")
RANK = {"out": 3, "suspended": 3, "doubtful": 2, "questionable": 1}
_GAME = re.compile(r'class="lineup is-nba".*?(?=class="lineup is-nba"|\Z)', re.S)
_TEAM = re.compile(r'class="lineup__abbr">\s*([A-Z]{2,4})\s*<')
_TAG = re.compile(r'<a title="([^"]+)"[^>]*>[^<]*</a>\s*<span class="lineup__inj">([^<]*)</span>', re.S)
_DATE = re.compile(r"Starting lineups for ([A-Z][a-z]+ \d{1,2}, \d{4})")
_lock = threading.Lock()
_cache = {}


def _add(found, name, tag):
    # An unknown tag is treated as questionable so it is shown rather than ignored.
    status = STATUS.get(tag.strip().lower(), "questionable")
    if RANK.get(status, 0) >= RANK.get(found.get(name), 0):
        found[name] = status


def parse_lineups(html, today, norm):
    date = _DATE.search(html)
    if not date or dt.datetime.strptime(date[1], "%B %d, %Y").date() != today:
        raise ValueError("Lineups are not for today")
    teams, found = set(), {}
    for block in _GAME.findall(html):
        codes = _TEAM.findall(block)
        if len(codes) < 2:
            continue
        teams |= {TEAM_FIX.get(c, c) for c in codes[:2]}
        for name, tag in _TAG.findall(block):
            _add(found, norm(unescape(name)), tag)
    if not teams or not found:
        raise ValueError("Lineups page has no games or injury tags")
    return dict(teams=teams, status=found, source="lineups")


def parse_board(board, today, norm):
    if board["meta"]["today"] != today.isoformat():
        raise ValueError("Board is not from today")
    teams, found = set(), {}
    for game in board["injury_games"]:
        for team, players in game["teams"].items():
            teams.add(team)
            for p in players:
                _add(found, norm(p["n"]), p["status"])
    if not teams:
        raise ValueError("Board has no injury list")
    return dict(teams=teams, status=found, source="board")


def fetch(norm):
    """Return {teams, status by normalized name, source}. Raises if neither source is usable."""
    with _lock:
        if _cache and time.time() - _cache["at"] < 120:
            return _cache["value"]
        today = dt.datetime.now(ET).date()
        for name, read in (
            ("lineups", lambda: parse_lineups(_get(LINEUPS).text, today, norm)),
            ("board", lambda: parse_board(_get(BOARD).json(), today, norm)),
        ):
            try:
                value = read()
            except Exception as exc:
                log.warning("NBA injury source %s unavailable: %s", name, exc)
                continue
            _cache.update(at=time.time(), value=value)
            return value
    raise ValueError("No current NBA injury source")


def _get(url):
    r = requests.get(url, timeout=15)
    r.raise_for_status()
    return r
