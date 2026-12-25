"""Offline NFL replay. Run python -m scripts.backtest_nfl from the project root."""

import argparse
import csv
import datetime as dt
import itertools
import random
import statistics
from collections import defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo

from signals import nba_signals as nba, nfl_signals as nfl, nhl_signals as nhl
from signals.markets import cost
from signals.moneyline import MIN_ODDS, buy_share_pick

SNAPSHOTS = Path(__file__).with_name("nfl_moneylines.csv")
ET = ZoneInfo("America/New_York")
RATE = 0.05


def load():
    seasons = defaultdict(list)
    seen = set()
    with SNAPSHOTS.open(newline="", encoding="utf8") as f:
        for row in csv.DictReader(f):
            slug = row.pop("slug")
            if slug in seen:
                raise ValueError(f"Duplicate game {slug}")
            seen.add(slug)
            start = int(row.pop("start"))
            day = dt.datetime.fromtimestamp(start, ET).date()
            season = day.year - int(day.month < 9)
            winner = int(row.pop("winner"))
            # These later trades can only be used to audit picks after selection.
            row.pop("min_buy_next_3m")
            row.pop("last_pregame")
            teams = slug.upper().split("-")[1:3]
            # Codes stand in for venue IDs. The replay never requests a live book.
            game = dict(
                slug=slug,
                start=start,
                teams=teams,
                fee=RATE,
                condition=slug,
                tokens=teams,
                tickers=teams,
            )
            data = {key: float(v) for key, v in row.items() if v}
            seasons[season].append((day, game, data, teams[winner]))
    return seasons


def snapshot(data, minute):
    # Stale and sparse observations were excluded when building the fixture.
    buys = [data[f"buys_{side}_{minute}"] for side in ("a", "b")]
    return (data["opening"], data[f"price_{minute}"], 0), buys


def select(game, data, rule):
    if rule == "NFL":
        return nfl.decide(game, *snapshot(data, nfl.MINUTES))
    if rule == "NBA":
        (opening, price, _), buys = snapshot(data, "nba")
        return nba.buy_share_signal(game, opening, price, buys)
    if rule == "NHL":
        for minute in (60, 20):
            poly, buys = snapshot(data, minute)
            if f"k_{minute}" not in data:
                continue
            kalshi = (data["k_open"], data[f"k_{minute}"], 0)
            pick = nhl.decide(game, minute, poly, kalshi, buys)
            if pick:
                return pick
        return None

    # Prior-season screen of single-venue alternatives.
    minute, cents, sizing = rule
    (opening, price, _), buys = snapshot(data, minute)
    if sizing == "extremes":
        return buy_share_pick(
            game,
            opening,
            price,
            buys,
            rule="screen",
            lead=minute * 60,
            min_move=cents / 100,
        )
    if abs(price - opening) < cents / 100 - 1e-9:
        return None
    side = int(price < opening)
    signal = 1 - price if side else price
    if not 0 < signal or cost(signal + 0.01, RATE) > 1 / MIN_ODDS:
        return None
    units = 2 if sizing == "weighted" and buys[side] / sum(buys) < 0.60 else 1
    return dict(team=game["teams"][side], units=units, signal=signal)


def replay(games, rule):
    bets = []
    for day, game, data, winner in games:
        pick = select(game, data, rule)
        if not pick:
            continue
        units, price = pick["units"], pick["signal"]
        won = pick["team"] == winner
        bets.append(
            dict(
                day=day,
                slug=game["slug"],
                team=pick["team"],
                units=units,
                price=price,
                won=won,
                net=units * (won / cost(price + 0.01, RATE) - 1),
                stress=units * (won / cost(price + 0.02, RATE) - 1),
            )
        )
    return bets


def stats(bets):
    if not bets:
        return "No picks"
    wins = sum(b["won"] for b in bets)
    risk = sum(b["units"] for b in bets)
    net = sum(b["net"] for b in bets)
    stress = sum(b["stress"] for b in bets)
    ex3 = net - sum(sorted((b["net"] for b in bets if b["won"]), reverse=True)[:3])
    return (
        f"{wins}-{len(bets)-wins} on {risk}u, {net:+.2f}u "
        f"({net/risk:+.1%}), +2c {stress:+.2f}u, excluding top 3 {ex3:+.2f}u"
    )


def audit(bets):
    """A same-side BUY inside the cap is evidence of activity, not a guaranteed fill."""
    with SNAPSHOTS.open(newline="", encoding="utf8") as f:
        rows = {row["slug"]: row for row in csv.DictReader(f)}
    for bet in bets:
        row = rows[bet["slug"]]
        low = row["min_buy_next_3m"]
        bet["buy_within_cap"] = bool(low) and float(low) <= bet["price"] + 0.01 + 1e-9
        bet["close_minus_cost"] = float(row["last_pregame"]) - cost(
            bet["price"] + 0.01, RATE
        )


def weekly_interval(bets):
    """Resample Thursday through Wednesday together to keep NFL slates intact."""
    weeks = defaultdict(list)
    for b in bets:
        weeks[(b["day"].toordinal() - 4) // 7].append(b)
    values = [
        (sum(b["net"] for b in group), sum(b["units"] for b in group))
        for group in weeks.values()
    ]
    rng = random.Random(125)
    samples = []
    for _ in range(10000):
        net, risk = zip(*rng.choices(values, k=len(values)))
        samples.append(sum(net) / sum(risk))
    samples.sort()
    return samples[250], samples[9749]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--picks", type=Path, help="Export individual NFL paper picks to CSV"
    )
    args = parser.parse_args()
    seasons = load()
    grid = itertools.product(
        (60, 30, 20, 10, 5), (2, 3, 4, 5), ("flat", "weighted", "extremes")
    )
    prior = {rule: replay(seasons[2025], rule) for rule in grid}
    for floor in (100, 60, 30):
        eligible = [rule for rule, bets in prior.items() if len(bets) >= floor]
        best = max(eligible, key=lambda rule: sum(b["stress"] for b in prior[rule]))
        print(
            f"Best 2025 stress result with >= {floor} picks: {best} | {stats(prior[best])}"
        )
        print(f"  Same rule in 2026 | {stats(replay(seasons[2026], best))}")

    picks = []
    for season, games in seasons.items():
        print(f"\n{season} season, {len(games)} games")
        for rule in ("NBA", "NHL"):
            print(rule, stats(replay(games, rule)))
        bets = replay(games, "NFL")
        print("NFL", stats(bets))
        lo, hi = weekly_interval(bets)
        print(f"NFL weekly bootstrap 95% ROI interval {lo:+.1%} to {hi:+.1%}")
        audit(bets)
        print(
            "NFL with observed buy inside cap",
            stats([b for b in bets if b["buy_within_cap"]]),
        )
        delta = statistics.mean(b["close_minus_cost"] for b in bets)
        print(f"Mean last pregame trade minus simulated cost {100*delta:+.2f}c")
        picks.extend(bets)
    if args.picks:
        with args.picks.open("w", newline="", encoding="utf8") as f:
            writer = csv.DictWriter(f, fieldnames=picks[0])
            writer.writeheader()
            writer.writerows(picks)


if __name__ == "__main__":
    main()
