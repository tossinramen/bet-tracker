"""Men's college basketball paper alerts using the early two-venue rule."""

import datetime as dt
import re
import threading
import time
import unicodedata
from collections import Counter, defaultdict
from zoneinfo import ZoneInfo

import discord

from . import nhl_signals
from .markets import schedule
from .moneyline import MoneylineAlerts, cents, poly_quote

ET = ZoneInfo("America/New_York")
SERIES = "KXNCAAMBGAME"
MINUTES = 60


_LOCK = threading.Lock()
_CACHE = [0, {}]


def upcoming(age=240):
    """Listed games for the next four days, shared by both college trackers."""
    with _LOCK:
        if time.time() - _CACHE[0] >= age:
            now = dt.datetime.now(dt.timezone.utc)
            games = schedule(
                "cbb",
                tag_slug="ncaa-basketball",
                end_date_min=now.isoformat(),
                end_date_max=(now + dt.timedelta(days=4)).isoformat(),
            )
            _CACHE[:] = time.time(), games
        return _CACHE[1]


def school_key(name):
    name = re.sub(r"\bst\b", "state", name.lower())
    return re.sub("[^a-z0-9]", "", unicodedata.normalize("NFKD", name))


def match_games(games, events):
    """Require a unique same-day match in both directions, aligned to Poly order."""
    by_day = defaultdict(list)
    for event in events:
        ticker = event["event_ticker"]
        if not ticker.startswith(SERIES + "-"):
            continue
        markets = event.get("markets") or []
        if len(markets) != 2 or any(m.get("status") != "active" for m in markets):
            continue
        if any(not m["ticker"].startswith(ticker + "-") for m in markets):
            continue
        day = ticker.split("-")[1][:7]
        by_day[day].append(
            [(m["ticker"], school_key(m.get("yes_sub_title") or "")) for m in markets]
        )

    candidates = {}
    uses = Counter()
    matchups = Counter()
    for slug, game in games.items():
        if not slug.startswith("cbb-"):
            continue
        day = dt.datetime.fromtimestamp(game["start"], ET).strftime("%y%b%d").upper()
        names = [school_key(team) for team in game["teams"]]
        codes = slug.upper().split("-")[1:3]
        matchup = day, tuple(sorted(names))
        matchups[matchup] += 1

        def matches(i, market):
            ticker, prefix = market
            return ticker.rsplit("-", 1)[-1] == codes[i] or (
                len(prefix) >= 3 and names[i].startswith(prefix)
            )

        pairs = [
            (a[0], b[0])
            for markets in by_day[day]
            for a, b in (markets, markets[::-1])
            if matches(0, a) and matches(1, b)
        ]
        if len(pairs) == 1:
            candidates[slug] = (matchup, pairs[0])
            uses.update(pairs[0])
    return {
        slug: dict(games[slug], tickers=list(pair))
        for slug, (matchup, pair) in candidates.items()
        if matchups[matchup] == 1 and all(uses[t] == 1 for t in pair)
    }


def read_signal(game, minutes):
    # Keep the backtested NHL T-60 decision and never take its T-20 fallback.
    if minutes != MINUTES:
        return None
    row = nhl_signals.read_signal(game, minutes)
    if row:
        row.update(sport="ncaab", rule="both_3c_under60_t60")
    return row


def embed(row):
    return discord.Embed(
        title=f"NCAAB paper · {row['team']} ML · {row['units']}u",
        url="https://polymarket.com/event/" + row["slug"],
        colour=0x526999,
        description=(
            f"vs {row['other']} · <t:{row['start']}:F>\n"
            f"**60 min before tip** · Men's college basketball\n"
            f"Polymarket {cents(row['opening'])} → {cents(row['signal'])} · last trade {row['age']}s before check\n"
            f"Kalshi {cents(row['kopening'])} → {cents(row['ksignal'])} · last trade {row['kage']}s before check\n"
            f"Buy dollars **{row['share']:.2%}** · ${row['dollars']:,.0f} of ${row['total']:,.0f}\n"
            f"Polymarket ask **{cents(row['ask'])}** · {row['ask_size']:,.2f} shares · cap {cents(row['limit'])}\n"
            f"Simulated odds **{1/row['all_in']:.3f}×** after estimated fees"
        ),
    ).set_footer(text="Experimental · Graded at the quoted ask · No orders placed")


class NCAABAlerts(MoneylineAlerts):
    sport = "ncaab"
    label = "NCAAB paper"
    checks = (MINUTES,)
    read_signal = staticmethod(read_signal)
    quote = staticmethod(poly_quote)
    embed = staticmethod(embed)

    def __init__(self, data_dir, channel_id, kalshi_events, legacy):
        super().__init__(data_dir, channel_id, legacy)
        self.kalshi_events = kalshi_events

    def games_for_alerts(self):
        games = upcoming()
        return match_games(games, self.kalshi_events(SERIES)) if games else {}
