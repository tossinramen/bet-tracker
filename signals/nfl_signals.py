"""Experimental NFL paper alerts. Entries are simulated at the displayed ask."""

import discord

from .markets import cost, schedule, trade_history
from .moneyline import (
    MIN_ODDS,
    MoneylineAlerts,
    buy_share_pick,
    cents,
    poly_quote,
    poly_snapshot,
    record,
)
from .trend_data import nfl_match
from .trend_rules import nfl_pick

MINUTES = 60
MOVE = 0.05
RULE = "buy_share_5c_t60"
TREND_RULE = "nfl_history_ml_v1"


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


def trend_signal(game, poly):
    codes = game["slug"].upper().split("-")[1:3]
    forms, week, division = nfl_match(game["start"], codes)
    prices = [round(poly[1], 6), round(1 - poly[1], 6)]
    pick = nfl_pick(forms, week, division, [p < 0.5 for p in prices], prices=prices)
    if not pick:
        return None
    side, reasons, against = pick
    p = prices[side]
    if (
        not 0.02 < p < 0.98
        or not 0 <= game["fee"] <= 1
        or cost(p + 0.01, game["fee"]) > 1 / MIN_ODDS
    ):
        return None
    return dict(
        rule=TREND_RULE,
        kind="ML",
        sport="nfl",
        slug=game["slug"],
        start=game["start"],
        minutes=MINUTES,
        ts=game["start"] - MINUTES * 60,
        condition=game["condition"],
        team=game["teams"][side],
        other=game["teams"][1 - side],
        token=game["tokens"][side],
        signal=p,
        units=1,
        age=poly[2],
        reasons=reasons,
        against=against,
    )


def read_signal(game, minutes):
    cutoff = game["start"] - minutes * 60
    poly, buys = poly_snapshot(game, trade_history(game), cutoff)
    primary = decide(game, poly, buys)
    if primary or not poly:
        return primary
    return trend_signal(game, poly)


def embed(row):
    if row["rule"] == TREND_RULE:
        return discord.Embed(
            title=f"NFL paper · Trend · {row['team']} ML · 1u",
            url="https://polymarket.com/event/" + row["slug"],
            colour=0x526999,
            description=(
                f"vs {row['other']} · <t:{row['start']}:F>\n"
                f"Historical rules voted **{len(row['reasons'])}–{row['against']}** at T−60\n"
                + "\n".join("• " + s for s in row["reasons"])
                + f"\nPolymarket ask **{cents(row['ask'])}** · cap {cents(row['limit'])}"
                + f" · **{1/row['all_in']:.3f}×** after fees"
            ),
        ).set_footer(text="Experimental · Original signal passed · No orders placed")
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

    def result_message(self, row):
        text = super().result_message(row)
        trends = [r for r in self.sent.values() if r.get("rule") == TREND_RULE]
        if trends:
            text += "\n" + record(trends, "Trend only")
        return text

    def games_for_alerts(self):
        return schedule(self.sport)
