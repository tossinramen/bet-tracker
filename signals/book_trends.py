"""Paper trend cards for spreads and NHL moneylines, priced and graded on Polymarket or Kalshi."""

import asyncio
import logging
import time

import discord

from . import exchange, nba_agree, nba_trends
from .markets import listed
from .moneyline import MoneylineAlerts, cents, grade_result
from .nba_results import NBAResults
from .trend_data import eastern, nfl_match, nhl_match
from .trend_rules import nfl_pick, nhl_pick

log = logging.getLogger(__name__)
NEED = {"nfl": ("ml", "spreads"), "nba": ("ml", "spreads"), "nhl": ("ml",)}


def games_by_start(league, games):
    """One listing per matchup and Eastern date. A relisted game keeps the slug with that date."""
    out = {}
    for slug, g in games.items():
        codes = [c.upper() for c in slug.split("-")[1:3]]
        day = eastern(g["start"]).isoformat()
        key = (frozenset(codes), day)
        if key in out and not slug.endswith(day):
            continue
        out[key] = dict(
            slug=slug, league=league, start=g["start"], teams=g["teams"], codes=codes
        )
    return {g["slug"]: g for g in out.values()}


def ticket(g, context, board):
    """Apply the fixed rules to one price board. Returns the side and reasons, or None."""
    ml, spreads = board["ml"], board["spreads"]
    dogs = [p < q for p, q in (ml, ml[::-1])]
    details = {}
    if g["league"] == "nfl":
        forms, week, division = context
        if forms[0].home == forms[1].home:
            raise ValueError("NFL venue mismatch")
        pick = nfl_pick(forms, week, division, dogs, spreads[0])
        if not pick:
            return None
        side, reasons, against = pick
    elif g["league"] == "nba":
        total = board["total"]
        odds = [1 / p for p in ml]
        votes = nba_trends.votes(
            context,
            total if exchange.finite(total) else float("nan"),
            odds,
            spreads,
        )
        side = nba_trends.choose(votes)
        if side is None:
            return None
        against = len(votes[1 - side])
        reasons = [nba_trends.LABELS[k] for k in votes[side]]
        details = dict(
            rule=votes[side][0] if len(votes[side]) == 1 else "nba_consensus",
            rules=votes[side],
            opposing_rules=votes[1 - side],
            total=total,
        )
    else:
        pick = nhl_pick(context, ml)
        if not pick:
            return None
        side, reasons, against = pick
    kind = "moneyline" if g["league"] == "nhl" else "spread"
    handicap = 0 if kind == "moneyline" else spreads[side]
    label = g["teams"][side] + (" ML" if kind == "moneyline" else f" {handicap:+g}")
    return dict(
        g,
        kind="ML" if kind == "moneyline" else "SPREAD",
        market=kind,
        side=side,
        team=g["teams"][side],
        other=g["teams"][1 - side],
        label=label,
        handicap=handicap,
        ml=[round(p, 4) for p in ml],
        units=1,
        reasons=reasons,
        against=against,
        **details,
    )


class BookTrends(MoneylineAlerts):
    def __init__(self, data_dir, channel_id, league):
        self.league = league
        self.sport = "nhl_trend" if league == "nhl" else f"{league}_ats"
        self.label = "NHL trend ML" if league == "nhl" else f"{league.upper()} ATS"
        self.checks = (20,) if league == "nba" else (60,)
        super().__init__(data_dir, channel_id, lambda: [])
        # One event is about 2 MB, so only two games are read at a time.
        self.limit = asyncio.Semaphore(2)
        self.results = NBAResults(data_dir) if league == "nba" else None
        self.partner = None  # the NBA price-move tracker, set in main.py
        self.sides = {}

    def games_for_alerts(self):
        games = games_by_start(self.league, listed(self.league))
        if self.results:
            self.results.sync(games)
        return games

    def signal_key(self, g, cut):
        return g["slug"], tuple(g["teams"]), cut

    def read_signal(self, g, minutes):
        if self.league == "nba":
            # Save tonight's spread first. Later games need it even if this one is a pass.
            board = exchange.board(g, ("spreads",))
            if board:
                self.results.record_line(g["slug"], board["spreads"])
            return self.results.match(g)
        match = nfl_match if self.league == "nfl" else nhl_match
        return match(g["start"], g["codes"])

    def quote(self, g, signal):
        board = exchange.board(g, NEED[self.league])
        row = board and ticket(g, signal, board)
        if not row:
            return None
        price = exchange.ticket(g, board, row["market"], row["side"])
        # A main spread trades near even. A distant ask means the book is empty or has moved.
        if not price or (row["kind"] == "SPREAD" and not 0.40 <= price["ask"] <= 0.60):
            return None
        return dict(row, **price, quoted=int(time.time()))

    async def opinion(self, slug):
        """The team the rules back at the current line, or None. Raises if unreadable."""
        if slug in (self.sent or {}):
            return self.sent[slug]["team"]
        if slug in self.sides:
            return self.sides[slug]
        g = self.games[slug]
        context = await self.call(self.read_signal, g, self.checks[0])
        board = await self.call(exchange.board, g, NEED[self.league])
        if not board:
            raise ValueError("No usable line")
        row = ticket(g, context, board)
        # Keep the first side, so a line moving mid-check cannot reverse the answer.
        return self.sides.setdefault(slug, row["team"]) if row else None

    async def review(self, g, row, cut):
        if self.league != "nba":
            return row
        if self.sides.setdefault(g["slug"], row["team"]) != row["team"]:
            return None
        verdict = await nba_agree.compare(self.partner, g["slug"], row["team"], cut)
        if verdict == "conflict":
            return nba_agree.skipped(row)
        return verdict and dict(row, agreement=verdict)

    def embed(self, row):
        count = f" · votes {len(row['reasons'])}–{row['against']}"
        url = (
            "https://polymarket.com/event/" + row["slug"]
            if row["venue"] == "Polymarket"
            else "https://kalshi.com/markets/"
            + row["ticker"].split("-")[0].lower()
        )
        return discord.Embed(
            title=f"{self.label} paper · {row['label']} · 1u",
            url=url,
            colour=0x526999 if self.league == "nfl" else 0x15806B,
            description=f"vs {row['other']} · <t:{row['start']}:F>\n"
            f"{row['venue']} ask **{cents(row['ask'])}** · T−{self.checks[0]}{count}\n"
            + "\n".join("• " + s for s in row["reasons"])
            + ("\n**Price move agrees**" if row.get("agreement") == "agree" else "")
            + f"\n**{1/row['all_in']:.3f}×** after fees · win +{1/row['all_in']-1:.2f}u · loss −1u",
        ).set_footer(text="Paper pick · No orders placed")

    def settlement(self, row):
        price = exchange.settlement(row)
        return grade_result(row, price) if price is not None else None

    def result_message(self, row):
        done = [r for r in self.sent.values() if r.get("result") in ("won", "lost")]
        wins = sum(r["result"] == "won" for r in done)
        return (
            f"**{row['label']}** {row['result']} · {row['profit']:+.2f}u at {cents(row['ask'])}\n"
            f"{self.label} paper **{wins}–{len(done)-wins}** · **{sum(r['profit'] for r in done):+.2f}u** after fees"
        )
