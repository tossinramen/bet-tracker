"""Run python -m scripts.trends.run nfl (then nhl) from the repo root."""

import argparse
import json

import numpy as np
import pandas as pd

from . import games, markets
from .audit import audit
from .conditions import conditions
from .download import CACHE
from .markets import exchange, metrics, picks
from .search import run_book, search, strategies


def combined(bot, extra):
    """Prefer the earliest signal, with bot priority at the same cutoff."""
    ordered = pd.concat([bot, extra]).sort_values(
        "minute", ascending=False, kind="stable"
    )
    return ordered.drop_duplicates("game_id").sort_values(["day", "game_id"])


def week(day):
    return (pd.to_datetime(day) - pd.Timestamp("1970-01-01")).dt.days // 7


def intervals(days, x, baseline=None):
    """Paired Thursday-week bootstrap, including zero weeks from the matched slate."""
    if x.empty:
        return {}
    weeks = sorted(week(days).unique())

    def blocks(frame):
        return (
            frame.groupby(week(frame.day))[["net", "units"]]
            .sum()
            .reindex(weeks, fill_value=0)
            .to_numpy()
        )

    rng = np.random.default_rng(123)
    weights = rng.multinomial(len(weeks), np.ones(len(weeks)) / len(weeks), size=40000)

    def samples(frame):
        net, risk = (weights @ blocks(frame)).T
        return net, np.divide(net, risk, out=np.full(len(net), np.nan), where=risk > 0)

    net, roi = samples(x)
    out = {
        "weeks": len(weeks),
        "roi_low": np.nanquantile(roi, 0.025),
        "roi_high": np.nanquantile(roi, 0.975),
    }
    if baseline is not None:
        bn, br = samples(baseline)
        out.update(
            delta=x.net.sum() - baseline.net.sum(),
            equal_risk_delta=x.net.sum() / x.units.sum() * baseline.units.sum()
            - baseline.net.sum(),
            delta_low=np.quantile(net - bn, 0.025),
            delta_high=np.quantile(net - bn, 0.975),
            # Bonferroni one-sided bounds: 5 comparisons x 3 sports x 2 endpoints.
            adj_delta_low=np.quantile(net - bn, 0.05 / 30),
            adj_roi_delta_low=np.nanquantile(roi - br, 0.05 / 30),
        )
    return out


def run_exchange(x, sport):
    if sport == "nfl":
        assert len(x) == 1014
    rules = search(x, sport, "poly")
    plays = strategies(x, sport, "poly", rules)
    # Transfer the historical ML basket without using current sportsbook lines.
    sheet = pd.read_csv(CACHE / f"{sport}_ml_leaders.csv")
    available = conditions(x, sport, "poly")
    shared = [s.split(" & ") for s in sheet[sheet.selected].rule]
    shared = [r for r in shared if all(k in available for k in r)]
    (CACHE / f"{sport}_transfer.json").write_text(json.dumps(shared, indent=2))
    plays["transfer"] = strategies(x, sport, "poly", shared)["basket"]
    bot = picks(x, "bot")
    bot["rules"] = "Bot"
    plays["bot+basket"] = combined(bot, plays["basket"])
    plays["bot+transfer"] = combined(bot, plays["transfer"])
    rows, tickets = [], []
    for name, frame in {"bot": bot, **plays}.items():
        assert not frame.game_id.duplicated().any()
        tickets.append(frame.assign(strategy=name))
        periods = list(x.groupby("season"))
        if name in ("bot", "transfer", "bot+transfer"):
            periods.append(("pooled", x))
        for season, slate in periods:
            base = bot if season == "pooled" else bot[bot.season == season]
            selected = frame if season == "pooled" else frame[frame.season == season]
            r = dict(
                strategy=name, season=season, games=len(slate) // 2, **metrics(selected)
            )
            r.update(intervals(slate.day, selected, base))
            r["passes"] = bool(
                name != "bot"
                and season == 2026
                and r["net"] > 0
                and r["stress"] > 0
                and r.get("adj_delta_low", -1) > 0
                and r.get("adj_roi_delta_low", -1) > 0
                and r["delta"] > 0
                and r["equal_risk_delta"] > 0
            )
            rows.append(r)
    result = pd.DataFrame(rows)
    result.to_csv(CACHE / f"{sport}_exchange.csv", index=False)
    pd.concat(tickets).to_csv(CACHE / f"{sport}_exchange_picks.csv", index=False)
    print(result[result.season == 2026].round(3).to_string(index=False), flush=True)


def run(sport, saved=False):
    history = CACHE / f"{sport}_history.parquet"
    matched = CACHE / f"{sport}_matched.parquet"
    if saved:
        d, x = pd.read_parquet(history), pd.read_parquet(matched)
    else:
        d = getattr(games, sport)()
        x = exchange(d, getattr(markets, sport + "_quotes")())
        d.to_parquet(history, index=False)
        x.to_parquet(matched, index=False)
    if sport != "nba":
        audit(d, sport)
    run_book(d, sport)
    table = pd.read_csv(CACHE / f"{sport}_book.csv")
    bets = pd.read_csv(CACHE / f"{sport}_book_picks.csv")
    for i, row in table[table.period == "test"].iterrows():
        b = bets[
            (bets.strategy == row.strategy)
            & (bets.market == row.market)
            & (bets.season >= 2025)
        ]
        for key, value in intervals(d[d.season >= 2025].day, b).items():
            table.loc[i, key] = value
    table.to_csv(CACHE / f"{sport}_book.csv", index=False)
    run_exchange(x, sport)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sport", choices=["nfl", "nhl", "nba"])
    parser.add_argument(
        "--saved", action="store_true", help="Reuse the local paired input snapshots"
    )
    args = parser.parse_args()
    run(args.sport, args.saved)
