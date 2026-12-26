"""Pregame snapshots, bot replay and grading."""

import numpy as np
import pandas as pd
from scripts import backtest_nfl
from signals.markets import cost
from .games import other


def nfl_quotes():
    for games in backtest_nfl.load().values():
        for day, game, data, winner in games:
            pick = backtest_nfl.select(game, data, "NFL")
            (_, price, _), buys = backtest_nfl.snapshot(data, 60)
            yield quote(
                day.isoformat(),
                game["teams"],
                winner,
                data["opening"],
                price,
                buys,
                pick,
            )


def quote(day, teams, winner, opening, price, buys, pick):
    out = []
    for i, team in enumerate(teams):
        p = price if i == 0 else 1 - price
        op = opening if i == 0 else 1 - opening
        bot = pick and pick["team"] == team
        out.append(
            dict(
                day=day,
                team=team,
                opp=teams[1 - i],
                winner=winner,
                price=round(p, 6),
                move=p - op,
                share=buys[i] / sum(buys) if sum(buys) else np.nan,
                bot_units=pick["units"] if bot else 0,
                bot_price=pick["signal"] if bot else np.nan,
                bot_time=pick["minutes"] if bot else 0,
            )
        )
    return out


def exchange(d, quotes):
    q = pd.DataFrame([row for pair in quotes for row in pair])
    keys = ["day", "team", "opp"]
    x = d.merge(q, on=keys, validate="1:1")
    assert x.game_id.eq(other(x.game_id)).all()
    assert ((x.winner == x.team) == (x.margin > 0)).all()
    print("Matched", len(x) // 2, "of", len(q) // 2, "local markets")
    x["poly"] = 1 / cost(x.price + 0.01, 0.05)
    x["poly_worse"] = 1 / cost(x.price + 0.02, 0.05)
    x["bot"] = 1 / cost(x.bot_price + 0.01, 0.05)
    x["bot_worse"] = 1 / cost(x.bot_price + 0.02, 0.05)
    return x


def grade(d, market):
    line = d.cover if market == "ats" else d.margin
    odds = d[market]
    worse = d[market + "_worse"] if market in ("poly", "bot") else 1 + (odds - 1) * 0.95
    eligible = odds.notna()
    if market == "poly":
        eligible &= (d.price > 0.02) & (odds >= 1.20)
    profit = np.where(line > 0, odds - 1, np.sign(line))
    stress = np.where(line > 0, worse - 1, np.sign(line))
    return pd.DataFrame(
        dict(
            eligible=eligible,
            odds=odds,
            net=profit,
            stress=stress,
            result=np.sign(line),
        ),
        index=d.index,
    )


def picks(d, market, mask=None):
    g = grade(d, market)
    take = g.eligible if mask is None else g.eligible & mask
    x = d.loc[take, ["game_id", "day", "season", "team", "opp"]].join(
        g.drop(columns="eligible")
    )
    x["units"] = d.loc[take, "bot_units"] if market == "bot" else 1
    x["minute"] = (
        d.loc[take, "bot_time"]
        if market == "bot"
        else ((20 if "three" in d else 60) if market == "poly" else 0)
    )
    x["market"] = market
    for key in ("net", "stress"):
        x[key] *= x.units
    return x


def metrics(x):
    risk, net = x.units.sum(), x.net.sum()
    path = x.groupby("day").net.sum().cumsum()
    return dict(
        bets=len(x),
        wins=(x.result > 0).sum(),
        losses=(x.result < 0).sum(),
        pushes=(x.result == 0).sum(),
        risk=risk,
        net=net,
        roi=net / risk if risk else np.nan,
        stress=x.stress.sum(),
        ex3=net - x.net.nlargest(3).clip(lower=0).sum(),
        drawdown=(path.cummax().clip(lower=0) - path).max(),
    )


def nhl_quotes():
    import json
    from signals import nhl_signals
    from .download import ROOT

    path = ROOT.parent / "bet-research/strategy"

    def load(name):
        with (path / f"nhl_{name}.jsonl").open(encoding="utf8") as file:
            return {r["slug"]: r for r in map(json.loads, file)}

    aliases = {
        "CAL": "CGY",
        "LAS": "VGK",
        "MON": "MTL",
        "NJ": "NJD",
        "SJ": "SJS",
        "TB": "TBL",
        "UTAH": "UTA",
    }
    index = json.loads((path / "nhl_extended.json").read_bytes())
    poly = load("poly") | load("poly_extra")
    kal = load("kal")

    def snap(feed, minute):
        shot = feed["shots"].get(str(minute))
        if shot and shot[1] <= 21600 and shot[2] >= 15:
            return (feed["op"], shot[0], shot[1]), shot[3:5]
        return None, None

    for slug in sorted(poly.keys() & kal.keys()):
        g = index[slug]
        if "tickers" not in g:
            continue
        teams = [aliases.get(t, t) for t in slug.upper().split("-")[1:3]]
        game = dict(g, teams=teams, tokens=teams, condition=slug)
        p, buys = snap(poly[slug], 60)
        if p is None:
            continue
        pick = None
        for minute in (60, 20):
            point, dollars = snap(poly[slug], minute)
            k, _ = snap(kal[slug], minute)
            pick = nhl_signals.decide(game, minute, point, k, dollars)
            if pick:
                break
        yield quote(g["day"], teams, teams[g["winner"]], p[0], p[1], buys, pick)


def nba_quotes():
    import json
    from signals import nba_signals
    from .download import ROOT

    path = ROOT.parent / "bet-research/strategy"
    snaps = pd.read_csv(path / "checkpoints.csv")
    expected = pd.read_csv(path / "share_picks.csv").set_index("slug")
    flow = {}
    for name in ["flow_sample", "extra_flow"]:
        with (path / (name + ".jsonl")).open(encoding="utf8") as f:
            for row in map(json.loads, f):
                flow[row["slug"]] = row["t20"]["usd"]
    slugs = set(snaps[snaps.mins == 20].slug)
    for r in snaps[snaps.mins == 20].itertuples():
        day = (
            pd.Timestamp(r.start, unit="s", tz="UTC")
            .tz_convert("America/New_York")
            .date()
        )
        teams = r.slug.upper().split("-")[1:3]
        price = round(1 - r.price if r.side else r.price, 4)
        opening = price + (1 if r.side else -1) * r.move / 100
        # The local archive has exact T-20 dollars on every move that can trigger the bot.
        if r.move >= 4 - 1e-7 and r.slug not in flow:
            raise ValueError(r.slug)
        buys = flow.get(r.slug, [0.0, 0.0])
        game = dict(start=r.start, teams=teams, fee=0.05)
        pick = nba_signals.buy_share_signal(game, opening, price, buys)
        assert bool(pick) == (r.slug in expected.index), r.slug
        if pick:
            assert (
                pick["units"] == expected.loc[r.slug, "units"]
                and abs(pick["signal"] - expected.loc[r.slug, "price"]) < 1e-6
            )
            pick["minutes"] = 20
        if day.isoformat() != r.day and r.slug[:-10] + day.isoformat() in slugs:
            continue
        yield quote(
            day.isoformat(),
            teams,
            teams[r.side if r.win else 1 - r.side],
            opening,
            price,
            buys,
            pick,
        )
