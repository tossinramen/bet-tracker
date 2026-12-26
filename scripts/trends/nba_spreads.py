"""Reprice local NBA picks against the spread. Run with --fetch to cache ESPN odds."""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
import numpy as np
import requests
from .download import CACHE
from .games import LOCAL, decimal, other
from .markets import picks, metrics
from .search import search, strategies
from .run import intervals

ODDS = CACHE / "nba_spread_prices.jsonl"


def games():
    d = pd.read_parquet(CACHE / "nba_history.parquet")
    cols = [
        "date",
        "home",
        "away",
        "home_pts",
        "away_pts",
        "home_line",
        "espn_id",
        "book",
    ]
    prices = pd.concat(
        pd.read_parquet(f, columns=cols + ["completed", "season_type"]).query(
            "completed and season_type=='reg'"
        )[cols]
        for f in sorted((LOCAL / "nba/data/sim").glob("lines_*.parquet"))
    )
    prices = prices.rename(
        columns=dict(
            date="day",
            home="home_team",
            away="away_team",
            home_pts="home_score",
            away_pts="away_score",
        )
    )
    if prices.empty:
        raise ValueError("No NBA closing lines")
    d = d.merge(
        prices,
        how="left",
        on=["day", "home_team", "away_team", "home_score", "away_score"],
        validate="m:1",
    )
    assert d.game_id.eq(other(d.game_id)).all()
    d["handicap"] = d.home_line * (2 * d.home - 1)
    d["cover"] = d.margin + d.handicap
    d["ats"] = np.where(d.cover.notna(), 1 + 100 / 110, np.nan)
    print("Games with lines", d.ats.count() // 2, flush=True)
    return d


def fetch(pair):
    eid, book = pair
    url = f"https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/{eid}/competitions/{eid}/odds"
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=12)
            if r.status_code == 404:
                break
            r.raise_for_status()
            for item in r.json()["items"]:
                if item["provider"]["name"] != book:
                    continue
                row = dict(espn_id=eid, book=book)
                if not item["homeTeamOdds"].get("close") and not item[
                    "awayTeamOdds"
                ].get("close"):
                    # Some archived events only expose the non-live book's top-level spread.
                    return dict(
                        row,
                        home_line=float(item["spread"]),
                        away_line=-float(item["spread"]),
                        home_price=float(item["homeTeamOdds"]["spreadOdds"]),
                        away_price=float(item["awayTeamOdds"]["spreadOdds"]),
                        fallback=True,
                    )
                for side in ("home", "away"):
                    v = item[side + "TeamOdds"]["close"]
                    row[side + "_line"] = float(
                        v["pointSpread"]["american"].replace("PK", "0")
                    )
                    row[side + "_price"] = float(
                        v["spread"]["american"].replace("EVEN", "100")
                    )
                return row
            break
        except (KeyError, TypeError, ValueError, AttributeError):
            break
        except requests.RequestException:
            time.sleep(2**attempt)
    return None


def actual(t, download):
    quotes = {}
    if ODDS.exists():
        for row in map(json.loads, ODDS.read_text().splitlines()):
            quotes[row["espn_id"]] = row
    if download:
        todo = [
            (k, b)
            for k, b in t[["espn_id", "book"]]
            .drop_duplicates()
            .itertuples(index=False, name=None)
            if k not in quotes
        ]
        print("Fetching", len(todo), "closing prices", flush=True)
        with ODDS.open("a") as out, ThreadPoolExecutor(4) as pool:
            for i, row in enumerate(pool.map(fetch, todo)):
                if row:
                    quotes[row["espn_id"]] = row
                    print(json.dumps(row), file=out, flush=True)
                if i % 100 == 99:
                    print(i + 1, "checked", len(quotes), "prices", flush=True)

    def match(r):
        v = quotes.get(r.espn_id)
        if (
            v
            and v["book"] == r.book
            and v["home_line"] == r.home_line == -v["away_line"]
        ):
            return v["home_price" if r.home else "away_price"]
        return np.nan

    return decimal(
        pd.Series([match(r) for r in t.itertuples()], index=t.index, dtype=float)
    )


def run(download):
    d = games()
    rules = search(d, "nba", "ats")
    print("ATS rules", rules, flush=True)
    plays = strategies(d, "nba", "ats", rules)
    # Existing historical moneyline basket and the actual exchange bot's side.
    prev = pd.read_csv(CACHE / "nba_ml_leaders.csv")
    plays["ML rules"] = strategies(
        d, "nba", "ats", [s.split(" & ") for s in prev[prev.selected].rule]
    )["basket"]
    bot = pd.read_csv(CACHE / "nba_exchange_picks.csv", dtype={"game_id": str}).query(
        "strategy=='bot'"
    )
    mask = d.set_index(["game_id", "team"]).index.isin(
        bot.set_index(["game_id", "team"]).index
    )
    plays["bot sides"] = picks(d, "ats", mask)
    if len(plays["bot sides"]) != len(bot):
        raise ValueError("Not all original bot picks matched the saved spreads")
    weighted = plays["bot sides"].copy()
    weighted["units"] = weighted.game_id.map(bot.set_index("game_id").units)
    for col in ("net", "stress"):
        weighted[col] *= weighted.units
    plays["bot stakes"] = weighted
    t = pd.concat(
        [
            f[f.season >= 2025]
            .assign(strategy=k)
            .join(
                d[
                    [
                        "home",
                        "home_line",
                        "handicap",
                        "margin",
                        "cover",
                        "espn_id",
                        "book",
                    ]
                ]
            )
            for k, f in plays.items()
        ],
        ignore_index=True,
    )
    assert not t.duplicated(["strategy", "game_id"]).any()
    t["espn_id"] = t.espn_id.astype(int)
    t["archived"] = actual(t, download)
    rows = []
    for strategy, x in t.groupby("strategy"):
        for period, f in [("test", x), *x.groupby("season")]:
            for source, price in [("-110", f.odds), ("archive", f.archived)]:
                b = f[price.notna()].copy()
                b["net"] = b.units * np.where(
                    b.result > 0, price.loc[b.index] - 1, b.result
                )
                b["stress"] = np.where(b.result > 0, b.net * 0.95, b.net)
                days = d[d.season.isin(f.season)].day
                rows.append(
                    dict(
                        strategy=strategy,
                        period=period,
                        price=source,
                        **metrics(b),
                        **intervals(days, b),
                    )
                )
    table = pd.DataFrame(rows)
    t["archived_net"] = t.units * np.where(
        t.archived.isna(), np.nan, np.where(t.result > 0, t.archived - 1, t.result)
    )
    t.to_csv(CACHE / "nba_ats_picks.csv", index=False)
    table.to_csv(CACHE / "nba_ats.csv", index=False)
    if t.archived.notna().all():
        workbook(table, t)
    else:
        print(
            "Incomplete price coverage. Use --fetch to retrieve the missing archived prices."
        )
    print(table.round(3).to_string(index=False))


def workbook(table, tickets):
    from .workbook import sheet, Workbook, load_workbook

    wb = Workbook()
    wb.remove(wb.active)
    names = {
        "ML rules": "Historical ML rules",
        "bot sides": "Bot at 1u",
        "bot stakes": "Bot at original stakes",
        "basket": "10 ATS rules",
        "leader": "First ATS rule",
    }
    cols = {
        "strategy": "Strategy",
        "period": "Season",
        "risk": "Stake u",
        "net": "Net u",
        "roi": "ROI %",
        "roi_low": "ROI low %",
        "roi_high": "ROI high %",
        "stress": "Worse u",
        "drawdown": "Drawdown u",
    }
    for price, title in [("archive", "Recorded prices"), ("-110", "Flat -110")]:
        summary = (
            table[table.price == price]
            .drop(columns="price")
            .replace({"strategy": names, "period": {"test": "Both"}})
        )
        sheet(
            wb,
            title,
            "NBA spreads   /   "
            + title
            + "   •   2025–26 and partial 2026–27    •    95% weekly ROI intervals",
            summary.rename(columns=cols),
        )
    rules = pd.read_csv(CACHE / "nba_ats_leaders.csv").query("selected")
    sheet(
        wb,
        "ATS rules",
        "Selected in training order    /    Stressed profit at -110 with 5% less on wins",
        rules[
            ["rule", "train_n", "train_stress", "validation_n", "validation_stress"]
        ].rename(
            columns={
                "rule": "Conditions",
                "train_n": "Training bets",
                "train_stress": "Training u",
                "validation_n": "Validation bets",
                "validation_stress": "Validation u",
            }
        ),
    )
    data = tickets[
        [
            "strategy",
            "day",
            "team",
            "opp",
            "handicap",
            "margin",
            "cover",
            "units",
            "book",
            "archived",
            "archived_net",
            "net",
            "rules",
        ]
    ]
    sheet(
        wb,
        "Picks",
        "Filter to one strategy    /    Handicaps and margins are from the selected team’s perspective",
        data.replace({"strategy": names}).rename(
            columns={
                "archived": "Decimal odds",
                "archived_net": "Recorded net u",
                "net": "Flat -110 net u",
            }
        ),
    )
    target = CACHE / "NBA spread research.xlsx"
    wb.save(target)
    saved = load_workbook(target, read_only=True)
    assert saved["Picks"].max_row == len(data) + 2
    saved.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    run(parser.parse_args().fetch)
