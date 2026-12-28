"""Check the paper vote against the literal claims and reprice changes vs v1."""

from dataclasses import replace

import numpy as np
import pandas as pd

from signals.trend_rules import nfl_pick, nfl_review_votes
from .check_signals import pairs
from .markets import metrics, picks
from .player_data import DIR, CACHE, nfl
from .situations import football, other


def verify():
    d = nfl()
    d["regular"] = d.game_type.eq("REG")
    d["postseason"] = d.game_type.isin(["WC", "DIV", "CON", "SB"])
    d["road_after_road_monday"] = (
        d.home.eq(0)
        & d.prev_home.eq(0)
        & d.prev_weekday.eq("Monday")
        & d.location.eq("Home")
        & d.prev_location.eq("Home")
    )
    d["listed_prescott"] = d.team.eq("DAL") & d.qb.eq("Dak Prescott")
    expected = [m for k, _, _, m in football(d) if k == "Claim"]
    dak = next(
        mask
        for _, name, _, mask in football(d)
        if name == "Dak vs winning nondivision incl playoffs"
    )
    road = (
        (d.season >= 2011) & d.road_after_road_monday & (d.rest < 7) & (d.handicap > 0)
    )
    targets = [
        other(dak & (d.handicap < 0)),
        expected[3],
        other(expected[2]),
        other(road),
    ]
    actual = []
    for rows, forms in pairs(d):
        for i in (0, 1):
            a, b = forms[i], forms[1 - i]
            game = rows[i]
            line = nfl_review_votes(a, b, game.week, game.div_game, game.handicap)
            money = nfl_review_votes(
                a, b, game.week, game.div_game, opp_dog=rows[1 - i].handicap > 0
            )
            actual.append([*line.values(), *money.values()])
    observed = np.array(actual, dtype=bool)
    for j, first in enumerate([2016, 2009, 2022, 2011]):
        np.testing.assert_array_equal(observed[:, j] & (d.season >= first), targets[j])
    games = []
    for label, mask, market in zip(
        ["Prescott", "Rebound", "Rest", "Monday"], targets, ["ats", "ats", "ml", "ml"]
    ):
        t = picks(d, market, mask)
        t["strategy"] = label
        t["handicap"] = d.handicap.loc[t.index]
        t["margin"] = d.margin.loc[t.index]
        t["game_type"] = d.game_type.loc[t.index]
        games.append(t)
    pd.concat(games).to_csv(DIR / "paper_games.csv", index=False)
    print("Verified raw matches", [int(t.sum()) for t in targets])
    print(
        "Earlier rest-rule games",
        metrics(picks(d, "ml", observed[:, 2] & (d.season < 2022))),
    )
    full = d.set_index(["game_id", "team"])
    results = []
    for market, source in [("ats", "history"), ("poly", "matched")]:
        old = pd.read_parquet(CACHE / f"nfl_{source}.parquet")
        old = old[old.season >= 2025].reset_index(drop=True)
        fresh = full.loc[old.set_index(["game_id", "team"]).index].reset_index()
        for col in (
            "regular",
            "postseason",
            "road_after_road_monday",
            "listed_prescott",
            "prev_week",
            "prev_handicap",
            "last4",
            "rest",
        ):
            old[col] = fresh[col]
        decisions = np.zeros((len(old), 2), bool)
        for (away, home), forms in pairs(old):
            if market == "poly" and (away.bot_units or home.bot_units):
                continue
            dogs = (
                [away.price < 0.5, home.price < 0.5]
                if market == "poly"
                else [away.ml > home.ml, home.ml > away.ml]
            )
            for j, active in enumerate(
                ([replace(f, regular=False, postseason=False) for f in forms], forms)
            ):
                pick = nfl_pick(
                    active,
                    away.week,
                    away.div_game,
                    dogs,
                    None if market == "poly" else away.handicap,
                )
                if pick:
                    decisions[away.Index + pick[0], j] = True
        for j, name in enumerate(["Original", "With review"]):
            for year in [2025, 2026]:
                t = picks(old, market, decisions[:, j] & old.season.eq(year))
                results.append(
                    dict(market=market, season=year, version=name, **metrics(t))
                )
    out = pd.DataFrame(results)
    print(out.round(3).to_string(index=False))
    out.to_csv(DIR / "paper_comparison.csv", index=False)


if __name__ == "__main__":
    verify()
