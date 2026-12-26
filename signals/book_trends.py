"""Sportsbook paper cards. Market quotes and final scores come from ESPN."""

import datetime as dt
import math
import time

import discord

from .markets import get
from .moneyline import MoneylineAlerts
from .trend_data import ET, eastern, nfl_match, nhl_match, nba_match, cup_final
from .trend_rules import nfl_pick, nhl_reasons
from . import nba_trends

PATHS = {"nfl": "football/nfl", "nhl": "hockey/nhl", "nba": "basketball/nba"}


def events(league, day):
    data = get(
        f"https://site.api.espn.com/apis/site/v2/sports/{PATHS[league]}/scoreboard",
        dates=day.strftime("%Y%m%d"),
        limit=100,
    )
    return {str(g["id"]): g for g in data["events"]}


def competitors(event):
    return {c["homeAway"]: c for c in event["competitions"][0]["competitors"]}


def codes(event):
    teams = competitors(event)
    return [teams[s]["team"]["abbreviation"].upper() for s in ("away", "home")]


def start_time(event):
    return int(
        dt.datetime.fromisoformat(event["date"].replace("Z", "+00:00")).timestamp()
    )


def american(value):
    if value in ("EVEN", "EV"):
        return 100
    price = int(value)
    if abs(price) < 100:
        raise ValueError("Invalid American odds")
    return price


def decimal(price):
    return 1 + (price / 100 if price > 0 else -100 / price)


def line(value):
    x = 0.0 if value in ("PK", "PICK", "EVEN") else float(value)
    if not math.isfinite(x) or not (2 * x).is_integer():
        raise ValueError("Invalid point spread")
    return x


def market(event, league):
    for book in event["competitions"][0].get("odds") or []:
        try:
            provider = book["provider"]["name"]
            if "live" in provider.lower():
                continue
            try:
                ml = [
                    american(book["moneyline"][s]["close"]["odds"])
                    for s in ("away", "home")
                ]
            except (ValueError, KeyError, TypeError):
                if league != "nba":
                    continue
                ml = None
            if league == "nhl":
                return provider, ml, [0, 0], ml
            close = [book["pointSpread"][s]["close"] for s in ("away", "home")]
            spreads = [line(s["line"]) for s in close]
            if spreads[0] != -spreads[1]:
                continue
            prices = [american(s["odds"]) for s in close]
            if league == "nba":
                try:
                    total = line(book["overUnder"])
                except (ValueError, KeyError, TypeError):
                    total = None
                return provider, ml, spreads, prices, total
            return provider, ml, spreads, prices
        except (ValueError, KeyError, TypeError):
            continue
    return None


def ticket(g, context, book):
    provider, ml, spreads, prices = book[:4]
    details = {}
    dogs = [decimal(p) > decimal(ml[1 - i]) for i, p in enumerate(ml or [])]
    if g["league"] == "nfl":
        forms, week, division = context
        if forms[0].home or not forms[1].home:
            raise ValueError("NFL venue mismatch")
        pick = nfl_pick(forms, week, division, dogs, spreads[0])
        if not pick:
            return None
        side, reasons, against = pick
        label = f"{g['teams'][side]} {spreads[side]:+g}"
    elif g["league"] == "nba":
        total = book[4]
        odds = [decimal(p) for p in ml] if ml else [math.nan, math.nan]
        votes = nba_trends.votes(context, total or math.nan, odds, spreads)
        side = nba_trends.choose(votes)
        if side is None:
            return None
        probability = odds[1 - side] / sum(odds) if ml else None
        against = len(votes[1 - side])
        label = f"{g['teams'][side]} {spreads[side]:+g}"
        details = dict(
            rule=votes[side][0] if len(votes[side]) == 1 else "nba_consensus",
            rules=votes[side],
            opposing_rules=votes[1 - side],
            allowed=[f.allowed if math.isfinite(f.allowed) else None for f in context],
            total=total,
            moneylines=ml,
            probability=probability,
        )
        reasons = [nba_trends.LABELS[k] for k in votes[side]]
        if "nba_defense_220_v1" in votes[side]:
            reasons[0] = (
                f"{context[side].allowed:.2f} allowed vs {context[1-side].allowed:.2f}"
                f" · total {total:g} · no-vig win probability {probability:.1%}"
            )
    else:
        side, against = 1, 0
        reasons = nhl_reasons(*context, dogs[0])
        if not reasons:
            return None
        label = g["teams"][1] + " ML"
    return dict(
        g,
        side=side,
        team=g["teams"][side],
        other=g["teams"][1 - side],
        label=label,
        handicap=spreads[side],
        price=prices[side],
        odds=decimal(prices[side]),
        units=1,
        provider=provider,
        reasons=reasons,
        against=against,
        quoted=int(time.time()),
        **details,
    )


def settle_book(row, event):
    if str(event["id"]) != row["slug"] or codes(event) != row["teams"]:
        raise ValueError("Settlement matchup changed")
    status = event["status"]["type"]
    if status["name"] in ("STATUS_CANCELED", "STATUS_CANCELLED", "STATUS_POSTPONED"):
        return "void", 0.0
    if not status.get("completed") or status["name"] != "STATUS_FINAL":
        return None
    teams = competitors(event)
    scores = [int(teams[k]["score"]) for k in ("away", "home")]
    i = row["side"]
    margin = scores[i] - scores[1 - i] + row["handicap"]
    if margin == 0:
        return "push", 0.0
    if margin < 0:
        return "lost", -row["units"]
    return "won", row["units"] * (row["odds"] - 1)


class BookTrends(MoneylineAlerts):
    checks = (60,)

    def __init__(self, data_dir, channel_id, league):
        self.league = league
        self.sport = "nhl_trend" if league == "nhl" else f"{league}_ats"
        self.label = "NHL trend ML" if league == "nhl" else f"{league.upper()} ATS"
        self.checks = (20,) if league == "nba" else (60,)
        super().__init__(data_dir, channel_id, lambda: [])

    def games_for_alerts(self):
        today = dt.datetime.now(ET).date()
        games = {}
        for slug, e in events(self.league, today).items():
            if e["season"]["type"] not in ((2, 3) if self.league == "nfl" else (2,)):
                continue
            if e["status"]["type"]["name"] != "STATUS_SCHEDULED":
                continue
            if self.league == "nba" and cup_final(e):
                continue
            games[slug] = dict(
                slug=slug, league=self.league, start=start_time(e), teams=codes(e)
            )
            if self.league == "nba":
                teams = competitors(e)
                games[slug].update(
                    season=e["season"]["year"],
                    team_ids=[str(teams[k]["team"]["id"]) for k in ("away", "home")],
                )
        return games

    def signal_key(self, g, cut):
        return g["slug"], tuple(g["teams"]), cut

    def read_signal(self, g, minutes):
        if self.league == "nba":
            return nba_match(g)
        match = nfl_match if self.league == "nfl" else nhl_match
        return match(g["start"], g["teams"])

    def quote(self, g, signal):
        # Refresh the actual spread and side prices inside the alert window.
        event = events(self.league, eastern(g["start"])).get(g["slug"])
        if not event or event["status"]["type"]["name"] != "STATUS_SCHEDULED":
            return None
        if start_time(event) != g["start"] or codes(event) != g["teams"]:
            return None
        if self.league == "nba" and (event["season"]["type"] != 2 or cup_final(event)):
            return None
        book = market(event, self.league)
        return ticket(g, signal, book) if book else None

    def embed(self, row):
        count = (
            f" · votes {len(row['reasons'])}–{row['against']}"
            if self.league in ("nfl", "nba")
            else ""
        )
        return discord.Embed(
            title=f"{self.label} paper · {row['label']} ({row['price']:+d}) · 1u",
            url=f"https://www.espn.com/{self.league}/game/_/gameId/{row['slug']}",
            colour=0x526999 if self.league == "nfl" else 0x15806B,
            description=f"vs {row['other']} · <t:{row['start']}:F>\n{row['provider']} via ESPN · T−{self.checks[0]}{count}\n"
            + "\n".join("• " + s for s in row["reasons"])
            + f"\nWin +{row['odds']-1:.2f}u · loss −1u",
        ).set_footer(text="Separate sportsbook simulation · No orders placed")

    def settlement(self, row):
        e = events(self.league, eastern(row["start"])).get(row["slug"])
        return settle_book(row, e) if e else None

    def result_message(self, row):
        done = [
            r for r in self.sent.values() if r.get("result") in ("won", "lost", "push")
        ]
        record = "–".join(
            str(sum(r["result"] == s for r in done)) for s in ("won", "lost", "push")
        )
        return (
            f"**{row['label']} ({row['price']:+d})** {row['result']} · {row['profit']:+.2f}u\n"
            f"{self.label} paper **{record}** W–L–P · **{sum(r['profit'] for r in done):+.2f}u**"
        )
