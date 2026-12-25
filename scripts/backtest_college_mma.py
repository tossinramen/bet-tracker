"""Offline moneyline research. Run python -m scripts.backtest_college_mma."""

import argparse
import csv
import gzip
import itertools
import json
import random
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean, median
from zoneinfo import ZoneInfo

from scripts.backtest_nfl import RATE, select
from signals import nhl_signals as nhl
from signals.markets import cost

SOURCE = Path(__file__).with_name("college_mma.jsonl.gz")
ET = ZoneInfo("America/New_York")
# Split entire days, keeping all fights from a card together.
SPLITS = {"ufc": "2026-07-01", "cbb": "2026-11-01", "cwbb": "2026-11-01"}
MIN_PICKS = {"ufc": 30, "cbb": 100, "cwbb": 30}


def load():
    groups = defaultdict(list)
    seen = set()
    with gzip.open(SOURCE, "rt", encoding="utf8") as f:
        for line in f:
            row = json.loads(line)
            slug = row["slug"]
            if slug in seen:
                raise ValueError(f"Duplicate event {slug}")
            seen.add(slug)
            sport = slug.split("-")[0]
            if (
                datetime.fromtimestamp(row["start"], ET).date().isoformat()
                != row["day"]
            ):
                raise ValueError(f"Inconsistent event date {slug}")
            groups[sport, row["day"] >= SPLITS[sport]].append(row)
    return groups


def decide(row, rule):
    """Only supply the live decision functions with information available at cutoff."""
    game = {k: row[k] for k in ("start", "slug", "teams")}
    game.update(
        fee=RATE, tokens=game["teams"], tickers=game["teams"], condition=game["slug"]
    )
    if rule == "NHL":
        for minute in ("60", "20"):
            k = row.get("kalshi", {}).get(minute)
            if not k:
                continue
            op, p, a, b, age = row["shots"][minute][:5]
            pick = nhl.decide(game, int(minute), (op, p, age), k, [a, b])
            if pick:
                return pick, minute
        return None
    if rule in ("NBA", "NFL"):
        minute = "nba" if rule == "NBA" else "60"
    else:
        minute = str(rule[0])
    shot = row["shots"].get(minute)
    if not shot:
        return None
    op, p, a, b, age = shot[:5]
    if isinstance(rule, tuple):
        if rule[3] and (age > 300 or a + b < 2000):
            return None
        rule = rule[:3]
    data = {
        "opening": op,
        f"price_{minute}": p,
        f"buys_a_{minute}": a,
        f"buys_b_{minute}": b,
    }
    pick = select(game, data, rule)
    return (pick, minute) if pick else None


def replay(rows, rule):
    bets = []
    for row in rows:
        decision = decide(row, rule)
        if not decision:
            continue
        pick, minute = decision
        side = row["teams"].index(pick["team"])
        win = side == row["winner"]
        price, units = pick["signal"], pick["units"]
        entry = cost(price + 0.01, RATE)
        # Later trades are diagnostics only. They never determine a selection.
        shot = row["shots"][minute]
        low = shot[6 + side]
        last_time, last = row["last"]
        if last_time >= row["start"]:
            raise ValueError(f"In-play trade in {row['slug']}")
        bets.append(
            dict(
                day=row["day"],
                slug=row["slug"],
                team=pick["team"],
                minutes=20 if minute == "nba" else int(minute),
                price=price,
                share=shot[2 + side] / sum(shot[2:4]),
                age_seconds=shot[4],
                buy_dollars=sum(shot[2:4]),
                units=units,
                won=win,
                net=units * (win / entry - 1),
                stress=units * (win / cost(price + 0.02, RATE) - 1),
                buy_at_cap=low is not None and low <= price + 0.01 + 1e-9,
                first_buy_by_tip_seconds=(
                    row.get("first_buy_by_tip_seconds")
                    if rule == "NHL" and minute == "60"
                    else None
                ),
                close_minus_cost=(1 - last if side else last) - entry,
            )
        )
    return bets


def summary(bets):
    risk = sum(b["units"] for b in bets)
    net = sum(b["net"] for b in bets)
    stress = sum(b["stress"] for b in bets)
    winners = sorted((b["net"] for b in bets if b["won"]), reverse=True)
    observed = [b for b in bets if b["buy_at_cap"]]
    return dict(
        picks=len(bets),
        days=len({b["day"] for b in bets}),
        wins=len(winners),
        losses=len(bets) - len(winners),
        risk=risk,
        net=net,
        roi=net / risk if risk else None,
        stress=stress,
        ex3=net - sum(winners[:3]),
        observed=len(observed),
        observed_net=sum(b["net"] for b in observed),
        median_age_seconds=median(b["age_seconds"] for b in bets) if bets else None,
        close_minus_cost=mean(b["close_minus_cost"] for b in bets) if bets else None,
    )


def screen(rows, minimum):
    """Rank by net units at +2 cents in the earlier sample only."""
    grid = itertools.product(
        (120, 60, 30, 20, 10, 5),
        (2, 3, 4, 5),
        ("flat", "weighted", "extremes"),
        (False, True),
    )
    results = {rule: summary(replay(rows, rule)) for rule in grid}
    eligible = [
        r for r, s in results.items() if s["picks"] >= minimum and s["days"] >= 10
    ]
    best = max(eligible, key=lambda r: results[r]["stress"], default=None)
    return best, results


def interval(bets):
    """Resample entire event dates to account for picks on the same card or slate."""
    dates = defaultdict(list)
    for b in bets:
        dates[b["day"]].append(b)
    grouped = [
        (sum(b["net"] for b in g), sum(b["units"] for b in g)) for g in dates.values()
    ]
    if len(grouped) < 2:
        return None, None
    rng = random.Random(635)
    samples = []
    for _ in range(5000):
        pnl, risk = zip(*rng.choices(grouped, k=len(grouped)))
        samples.append(sum(pnl) / sum(risk))
    samples.sort()
    return samples[125], samples[4874]


def write(path, rows):
    with path.open("w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        help="Directory for results, earlier screen and picks CSVs",
    )
    args = parser.parse_args()
    groups = load()
    summary_rows, all_bets, rankings, timing = [], [], [], []
    for sport in SPLITS:
        best, results = screen(groups[sport, False], MIN_PICKS[sport])
        rankings.extend(
            dict(sport=sport, rule=str(rule), **stats)
            for rule, stats in results.items()
        )
        print(sport, "earlier leader", best)
        rules = ["NBA", "NFL", "NHL"]
        if best:
            rules.append(best)
        for later in (False, True):
            rows = groups[sport, later]
            period = "later" if later else "earlier"
            for rule in rules:
                bets = replay(rows, rule)
                stats = summary(bets)
                lo, hi = interval(bets)
                key = dict(sport=sport, period=period, rule=str(rule))
                if rule == "NHL":
                    for minutes in (60, 20):
                        subset = [b for b in bets if b["minutes"] == minutes]
                        timing.append(dict(**key, minutes=minutes, **summary(subset)))
                        if sport == "cbb" and minutes == 60:
                            by_tip = [
                                b
                                for b in subset
                                if b["first_buy_by_tip_seconds"] is not None
                            ]
                            print("  Men's 60m, buy by tip", period, summary(by_tip))
                summary_rows.append(
                    dict(
                        **key,
                        events=len(rows),
                        with_nba_history=sum("nba" in r["shots"] for r in rows),
                        with_60m_history=sum("60" in r["shots"] for r in rows),
                        matched_kalshi=sum("kalshi" in r for r in rows),
                        **stats,
                        roi_low=lo,
                        roi_high=hi,
                    )
                )
                all_bets.extend(dict(**key, **b) for b in bets)
                print(
                    f"  {period} {rule} {stats['wins']}-{stats['losses']} "
                    f"{stats['net']:+.2f}u on {stats['risk']}u | +2c {stats['stress']:+.2f}u | "
                    f"ex3 {stats['ex3']:+.2f}u | observed {stats['observed']} {stats['observed_net']:+.2f}u"
                )
    if args.output:
        args.output.mkdir(parents=True, exist_ok=True)
        write(args.output / "results.csv", summary_rows)
        write(args.output / "picks.csv", all_bets)
        write(args.output / "screen.csv", rankings)
        write(args.output / "timing.csv", timing)


if __name__ == "__main__":
    main()
