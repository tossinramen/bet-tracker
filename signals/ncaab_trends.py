"""Two men's college basketball moneyline trends on paper, checked 60 minutes before tip."""

import csv
import datetime as dt
import io
import logging
import threading
import time

import discord
import requests

from . import exchange
from .moneyline import MoneylineAlerts, cents
from .ncaab_signals import upcoming
from .trend_data import eastern

log = logging.getLogger(__name__)
# Rebuilt every morning. ESPN itself blocks the server.
FEED = (
    "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
    "espn_mens_college_basketball_schedules/mbb_schedule_{}.csv"
)
FIELDS = (
    "game_date", "neutral_site", "status_type_completed", "status_type_name",
    "home_id", "away_id", "home_display_name", "away_display_name", "home_score", "away_score",
)
REFRESH = 3 * 3600
RETRY = 600
MINUTES = 60
MIN_GAMES = 4
WEAK = 0.40
ODDS = (1.10, 4.0)  # the prices the trends were tested on
CLOSE_WIN = "Home team off a win by 3 or less, opponent wins 40% or less"
NEUTRAL = "Neutral site, off a win, opponent wins 40% or less"
SKIPPED = {"STATUS_CANCELED", "STATUS_POSTPONED", "STATUS_FORFEIT"}


def read_feed(lines):
    """Keep the few fields needed. The file is 20 MB, so it is read one row at a time."""
    rows = csv.reader(lines)
    header = next(rows)
    at = [header.index(f) for f in FIELDS]
    games = []
    for row in rows:
        g = dict(zip(FIELDS, (row[i] for i in at)))
        if g["status_type_name"] in SKIPPED:
            continue
        done = g["status_type_completed"].lower() == "true"
        score = [int(float(g[s + "_score"] or 0)) for s in ("away", "home")] if done else None
        if done and min(score) <= 0:
            continue
        games.append(
            dict(
                day=g["game_date"],
                neutral=g["neutral_site"].lower() == "true",
                ids=[g["away_id"], g["home_id"]],
                names=[g["away_display_name"], g["home_display_name"]],
                score=score,
            )
        )
    return games


def download(day):
    year = day.year + (day.month >= 7)
    with requests.get(FEED.format(year), stream=True, timeout=30) as r:
        r.raise_for_status()
        r.raw.decode_content = True
        r.raw.auto_close = False  # the text reader still asks for more after the last byte
        return read_feed(io.TextIOWrapper(r.raw, encoding="utf-8-sig", newline=""))


def find(games, day, teams):
    """The feed's row for a listed game, and whether teams[0] is its home team.

    Names differ between sources for some schools. A team plays once a day, so one exact name is
    enough to find the game, unless the names point to different games.
    """
    hits = [
        (g, g["names"].index(name) == 1 - i)
        for g in games
        if g["day"] == day
        for i, name in enumerate(teams)
        if name in g["names"]
    ]
    if not hits or any(h[0] is not hits[0][0] or h[1] != hits[0][1] for h in hits):
        return None
    return hits[0]


def form(games, team, day):
    """(games played, win rate, last margin) before today, or None if a result is missing."""
    margins = []
    for g in games:
        if g["day"] >= day or team not in g["ids"]:
            continue
        if g["score"] is None:
            return None
        i = g["ids"].index(team)
        margins.append((g["day"], g["score"][i] - g["score"][1 - i]))
    if not margins:
        return 0, 0.0, 0
    margins.sort()
    return len(margins), sum(m > 0 for _, m in margins) / len(margins), margins[-1][1]


def pick(games, day, teams):
    """(index into teams, reason) for the one side a trend backs, or None."""
    found = find(games, day, teams)
    if not found:
        return None
    game, first_home = found
    forms = [form(games, t, day) for t in game["ids"]]
    if None in forms or min(f[0] for f in forms) < MIN_GAMES:
        return None
    sides = []
    for i in (0, 1):
        _, _, last = forms[i]
        if forms[1 - i][1] > WEAK:
            continue
        if game["neutral"] and last > 0:
            sides.append((i, NEUTRAL))
        elif not game["neutral"] and i == 1 and 1 <= last <= 3:
            sides.append((i, CLOSE_WIN))
    if len(sides) != 1:
        return None
    side, reason = sides[0]
    return (1 - side if first_home else side), reason


class NCAABTrends(MoneylineAlerts):
    sport = "ncaab_trend"
    label = "NCAAB trend"
    checks = (MINUTES,)

    def __init__(self, data_dir, channel_id):
        super().__init__(data_dir, channel_id, lambda: [])
        self.feed, self.feed_at = [], 0
        self.feed_lock = threading.Lock()

    def results(self):
        with self.feed_lock:
            if time.time() >= self.feed_at:
                # A failed download waits too. An old copy is safe because a missing score passes.
                self.feed_at = time.time() + RETRY
                self.feed = download(eastern(time.time()))
                self.feed_at = time.time() + REFRESH
                log.info("NCAAB trend feed has %d games", len(self.feed))
            return self.feed

    def games_for_alerts(self):
        games = upcoming()
        self.results()
        return games

    def read_signal(self, g, minutes):
        found = pick(self.results(), eastern(g["start"]).isoformat(), g["teams"])
        if not found:
            return None
        side, reason = found
        return dict(
            slug=g["slug"], start=g["start"], sport="ncaab", kind="ML", side=side, units=1,
            team=g["teams"][side], other=g["teams"][1 - side],
            label=g["teams"][side] + " ML", rule=reason,
        )

    def signal_key(self, g, cut):
        return g["slug"], tuple(g["teams"]), cut

    def quote(self, g, signal):
        board = exchange.poly_board(g, exchange.poly_event(g["slug"]) or {})
        price = board and exchange.poly_ticket(g, board, "moneyline", signal["side"])
        if not price or not ODDS[0] <= 1 / price["all_in"] <= ODDS[1]:
            return None
        return dict(signal, **price, quoted=int(time.time()))

    def embed(self, row):
        return discord.Embed(
            title=f"NCAAB trend paper · {row['label']} · {row['units']}u",
            url="https://polymarket.com/event/" + row["slug"],
            colour=0x15806B,
            description=(
                f"vs {row['other']} · <t:{row['start']}:F>\n"
                f"• {row['rule']}\n"
                f"Polymarket ask **{cents(row['ask'])}** · T−{MINUTES}\n"
                f"**{1/row['all_in']:.3f}×** after fees · win +{row['units']*(1/row['all_in']-1):.2f}u"
                f" · loss −{row['units']}u"
            ),
        ).set_footer(text="Paper pick · No orders placed")
