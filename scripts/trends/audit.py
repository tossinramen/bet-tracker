"""Descriptive tests of the supplied claims. Never used to select a portfolio."""

import pandas as pd
from .games import other
from .markets import picks, metrics
from .download import CACHE


def nfl_claims(d):
    opp = other(d)
    scored = (d.season >= 2022) & (opp.prev_score >= 28)
    for label, x in [("own", d), ("opponent", opp)]:
        for threshold in (-0.10, -0.05, 0):
            yield f"{label} pass defense <= {threshold}", "ats", scored & (
                x.pass_allowed <= threshold
            )
    recent = d.season >= 2023
    yield "allowed 28+, nondivision vs winning", "ats", recent & (
        d.prev_allowed >= 28
    ) & (opp.avg_win > 0.5) & (d.div_game == 0)
    road = (
        (d.season >= 2018)
        & (d.team == "GB")
        & (d.coach == "Matt LaFleur")
        & (d.home == 0)
        & (d.div_game == 1)
    )
    yield "LaFleur road division all", "ats", road
    yield "LaFleur road division vs .500+", "ats", road & (opp.avg_win >= 0.5)
    yield "winning, 3+ turnovers, better pass EPA", "ats", recent & (
        d.avg_win > 0.5
    ) & (d.prev_giveaways >= 3) & (d.pass_rate > opp.pass_rate)
    yield "winning, under 14, 240+ passing yards", "ml", recent & (d.avg_win > 0.5) & (
        d.prev_score < 14
    ) & (d.avg_passing_yards >= 240)


def audit(d, sport):
    rows, tickets = [], []
    claims = nfl_claims(d) if sport == "nfl" else nhl_claims(d)
    for name, market, mask in claims:
        for side in ["back", "fade"] if sport == "nhl" else ["back"]:
            x = picks(d, market, mask if side == "back" else other(mask))
            tickets.append(x.assign(claim=name, side=side))
            for period, frame in [("all", x), *x.groupby("season")]:
                rows.append(
                    dict(
                        claim=name,
                        side=side,
                        market=market,
                        period=period,
                        **metrics(frame),
                    )
                )
    table = pd.DataFrame(rows)
    table.to_csv(CACHE / f"{sport}_claims.csv", index=False)
    pd.concat(tickets).to_csv(CACHE / f"{sport}_claim_picks.csv", index=False)
    print(table[table.period == "all"].round(3).to_string(index=False))


def nhl_claims(d):
    opp = other(d)
    away = d.home == 0
    yield "road, won 1 of 4, vs 4+ goals", "ml", (d.season >= 2021) & away & (
        d.last4 == 1
    ) & (opp.avg_score >= 4)
    yield "road after home loss vs <2.7 allowed", "ml", (d.season >= 2023) & away & (
        d.prev_home == 1
    ) & (d.prev_win == 0) & (opp.allowed < 2.7)
    yield "road back-to-back underdog", "ml", (d.season == 2026) & away & (
        d.rest == 1
    ) & (d.ml > opp.ml)
