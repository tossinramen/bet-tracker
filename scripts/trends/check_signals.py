"""Check frozen production decisions against the saved research picks offline."""

from dataclasses import fields
import pandas as pd
from signals.trend_rules import Form, nfl_pick, nhl_reasons
from .download import CACHE


def pairs(d):
    rows = iter(d.itertuples())
    for a, h in zip(rows, rows, strict=True):
        assert a.game_id == h.game_id and not a.home and h.home
        yield (a, h), [
            Form(
                **{
                    f.name: getattr(row, f.name)
                    for f in fields(Form)
                    if hasattr(row, f.name)
                }
            )
            for row in (a, h)
        ]


def check_nfl(market):
    poly = market == "poly"
    d = pd.read_parquet(
        CACHE / ("nfl_matched.parquet" if poly else "nfl_history.parquet")
    )
    selected = set()
    for (a, h), forms in pairs(d):
        if poly:
            dogs = [a.price < 0.5, h.price < 0.5]
        else:
            dogs = [a.ml > h.ml, h.ml > a.ml]
        pick = nfl_pick(forms, a.week, a.div_game, dogs, None if poly else a.handicap)
        if not pick:
            continue
        row = (a, h)[pick[0]]
        if poly and (row.price <= 0.02 or row.poly < 1.2 or a.bot_units or h.bot_units):
            continue
        if not poly and pd.isna(row.ats):
            continue
        selected.add((row.game_id, row.team))
    expected = (
        pd.read_csv(CACHE / "nfl_additions.csv")
        if poly
        else pd.read_csv(CACHE / "nfl_book_picks.csv").query(
            "market=='ats' and strategy=='basket'"
        )
    )
    compare(market, selected, expected)


def compare(label, selected, expected):
    target = set(zip(expected.game_id, expected.team))
    assert target == selected, (label, list(target ^ selected)[:10])
    print(label, len(selected), "matched")


def check_nhl():
    d = pd.read_parquet(CACHE / "nhl_history.parquet")
    picks = pd.read_csv(CACHE / "nhl_claim_picks.csv").query("side=='fade'")
    selected = [set(), set()]
    for (a, h), forms in pairs(d):
        if pd.isna(h.ml):
            continue
        for rule in nhl_reasons(*forms, a.ml > h.ml):
            i = int(rule.startswith("Road"))
            if a.season >= (2026 if i else 2021):
                selected[i].add((a.game_id, h.team))
    for i, prefix in enumerate(["road, won", "road back"]):
        compare(prefix, selected[i], picks[picks.claim.str.startswith(prefix)])


if __name__ == "__main__":
    check_nfl("poly")
    check_nfl("ats")
    check_nhl()
