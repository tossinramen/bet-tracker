"""Offline check of player and back-to-back votes against the archived selections.

Use the research inputs (historical starters and prices) to isolate rule parity.
"""

from dataclasses import replace

import pandas as pd

from signals.trend_rules import nfl_player_votes, nhl_votes, priced_votes
from .check_signals import pairs
from .player_data import DIR, OUT

NFL_RULES = [
    "QB off 4+ sacks vs winning nondivision",
    "QB EPA <0 vs won last two",
]
NHL_RULES = [
    "won >=3 of 4 & vs back to back & 3.5+ offense",
    "won <=1 of 4 & vs back to back & favorite",
    "won <=1 of 4 & vs back to back & road",
]


def check(sport, names):
    d = pd.read_parquet(DIR / f"{sport}.parquet").query("season>=2024")
    actual = {name: set() for name in names}
    for rows, forms in pairs(d):
        prices = [1 / r.ml for r in rows]
        if sport == "NFL":
            forms = [
                replace(
                    f,
                    regular=True,
                    games=r.n,
                    qb_epa4=r.eff4,
                    qb_sacks=r.prev_sacks,
                )
                for f, r in zip(forms, rows)
            ]
            ballots = []
            for i, r in enumerate(rows):
                a, b = forms[i], forms[1 - i]
                ballots.append(
                    nfl_player_votes(a, b, r.div_game, r.handicap)
                    | nfl_player_votes(a, b, r.div_game, None)
                )
            support = [list(v.values()) for v in ballots]
            money = priced_votes(ballots, prices)
            for i, r in enumerate(rows):
                if support[i][0] and not support[1 - i][0] and pd.notna(r.ats):
                    actual[names[0]].add((str(r.game_id), r.team))
            eligible = names[1:]
        else:
            forms = [
                replace(f, games=r.n)
                for f, r in zip(forms, rows)
            ]
            ballots = [
                nhl_votes(forms[i], forms[1 - i], prices[i] > prices[1 - i])
                for i in (0, 1)
            ]
            money = priced_votes(ballots, prices)
            eligible = names
        for i, r in enumerate(rows):
            for name, ok in zip(
                eligible, list(money[i].values())[-len(eligible) :], strict=True
            ):
                # The original team screen also rejected inconsistent book pairs.
                if sport == "NHL" and not 1 <= sum(prices) <= 1.2:
                    continue
                if ok and pd.notna(rows[1 - i].ml):
                    actual[name].add((str(r.game_id), r.team))

    player = pd.read_csv(DIR / "tickets.csv", dtype={"game_id": str})
    team = pd.read_csv(OUT / "tickets.csv", dtype={"game_id": str}, low_memory=False)
    tickets = pd.concat([player, team[(team.kind == "Search") & (team.season >= 2024)]])
    for name, found in actual.items():
        subset = tickets[(tickets.sport == sport) & (tickets.rule == name)]
        expected = set(zip(subset.game_id, subset.team))
        assert found == expected and expected, (name, list(found ^ expected)[:10])
        print(name, len(found), "matched")


if __name__ == "__main__":
    check("NFL", NFL_RULES)
    check("NHL", NHL_RULES)
