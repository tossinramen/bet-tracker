"""Reconcile the saved tickets and stress-test the NFL add-on at later prices."""

import json
import numpy as np
import pandas as pd
from signals.markets import cost
from scripts import backtest_nfl

from .download import CACHE
from .markets import metrics


def check(sport):
    tickets = pd.read_csv(CACHE / f"{sport}_exchange_picks.csv", dtype={"game_id": str})
    summary = pd.read_csv(CACHE / f"{sport}_exchange.csv")
    assert not tickets.duplicated(["game_id", "strategy"]).any()
    for line in summary.itertuples():
        t = tickets[tickets.strategy == line.strategy]
        if line.season != "pooled":
            t = t[t.season == int(line.season)]
        assert len(t) == line.bets and np.isclose(t.units.sum(), line.risk)
        pnl = t.units * np.where(t.result > 0, t.odds - 1, -1)
        assert np.allclose(pnl, t.net) and np.isclose(pnl.sum(), line.net)
        if line.strategy.startswith("bot+"):
            baseline = tickets[
                (tickets.strategy == "bot")
                & (tickets.minute == (20 if sport == "nba" else 60))
            ]
            if line.season != "pooled":
                baseline = baseline[baseline.season == int(line.season)]
            kept = t[t.market == "bot"]
            assert set(baseline.game_id) <= set(kept.game_id)
    print(sport, len(tickets), "tickets reconciled")
    return tickets


def nfl_prices(tickets):
    """Keep selection fixed and use later trades only to audit possible price drift."""
    adds = tickets[
        (tickets.strategy == "bot+transfer") & (tickets.market == "poly")
    ].copy()
    prices = []
    for games in backtest_nfl.load().values():
        for day, game, data, _ in games:
            for i, team in enumerate(game["teams"]):
                values = {
                    f"p{m}": (1 - data[f"price_{m}"] if i else data[f"price_{m}"])
                    for m in (60, 30, 20, 10, 5)
                }
                prices.append(dict(day=day.isoformat(), team=team, **values))
    x = adds.merge(pd.DataFrame(prices), on=["day", "team"], validate="1:1")
    assert len(x) == len(adds)
    assert np.allclose(x.odds, 1 / cost(x.p60.round(6) + 0.01, 0.05))
    x["drift_cents"] = 100 * (x.p5 - 1 / x.odds)
    x.to_csv(CACHE / "nfl_additions.csv", index=False)
    results = []
    for season, t in [("pooled", x), *x.groupby("season")]:
        for minute in (60, 30, 20, 10, 5):
            price = t[f"p{minute}"].round(6)
            odds = 1 / cost(price + 0.01, 0.05)
            valid = (price > 0.02) & (odds >= 1.2)
            net = (t.result > 0) * odds - 1
            stress = (t.result > 0) / cost(price + 0.02, 0.05) - 1
            bets = t.assign(net=net, stress=stress)[valid]
            results.append(
                dict(
                    period=season,
                    entry=minute,
                    **metrics(bets),
                    avg_drift_cents=t.drift_cents.mean(),
                )
            )
    table = pd.DataFrame(results)
    print(table.round(3).to_string(index=False))
    table.to_csv(CACHE / "nfl_price_checks.csv", index=False)


if __name__ == "__main__":
    for sport in ["nfl", "nhl", "nba"]:
        x = check(sport)
        if sport == "nfl":
            nfl_prices(x)
    print(
        "Distinct samples in the original seven market studies",
        sum(
            json.loads(f.read_text())["distinct"]
            for f in CACHE.glob("*_counts.json")
            if f.name != "nba_ats_counts.json"
        ),
    )
