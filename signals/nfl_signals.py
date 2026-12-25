"""Experimental NFL paper alerts. Entries are simulated at the displayed ask."""

import discord

from .markets import schedule, trade_history
from .moneyline import MoneylineAlerts, buy_share_pick, cents, poly_quote, poly_snapshot

MINUTES = 60
MOVE = 0.05
RULE = "buy_share_5c_t60"


def decide(game, poly, buys):
    if not poly:
        return None
    opening, price, age = poly
    pick = buy_share_pick(
        game, opening, price, buys, rule=RULE, lead=60 * MINUTES, min_move=MOVE
    )
    if not pick:
        return None
    side = game["teams"].index(pick["team"])
    return dict(
        pick,
        sport="nfl",
        slug=game["slug"],
        start=game["start"],
        condition=game["condition"],
        token=game["tokens"][side],
        other=game["teams"][1 - side],
        age=age,
        minutes=MINUTES,
    )


def read_signal(game, minutes):
    cutoff = game["start"] - minutes * 60
    poly, buys = poly_snapshot(game, trade_history(game), cutoff)
    return decide(game, poly, buys)


def embed(row):
    return discord.Embed(
        title=f"NFL paper · {row['team']} ML · {row['units']}u",
        url="https://polymarket.com/event/" + row["slug"],
        colour=0x526999,
        description=(
            f"vs {row['other']} · <t:{row['start']}:F>\n"
            f"**{row['minutes']} min before kickoff** · {cents(row['op'])} → {cents(row['signal'])}\n"
            f"Buy dollars **{row['share']:.2%}** · ${row['side_buys']:,.0f} of ${row['total_buys']:,.0f}\n"
            f"Polymarket ask **{cents(row['ask'])}** · cap {cents(row['limit'])}\n"
            f"Simulated odds **{1/row['all_in']:.3f}×** after estimated fees"
        ),
    ).set_footer(text="Experimental · Graded at the quoted ask · No orders placed")


class NFLAlerts(MoneylineAlerts):
    sport = "nfl"
    label = "NFL paper"
    checks = (MINUTES,)
    read_signal = staticmethod(read_signal)
    quote = staticmethod(poly_quote)
    embed = staticmethod(embed)

    def games_for_alerts(self):
        return schedule(self.sport)
