"""Archive Polymarket taker prints from T-65 minutes to the start. Public data, resumable.

python -m scripts.market_research.fetch_trades nfl|nhl|nba
NBA is limited to games the bot picked because those markets are far more active.
Rows are [timestamp, outcome index, taker side, price, size].
"""
import json
import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
BR = ROOT.parent / "bet-research"
OUT = BR / "fills"
TRADES = "https://data-api.polymarket.com/v2/trades"
GAMMA = "https://gamma-api.polymarket.com/events"
local = threading.local()


def get(url, **params):
    if not hasattr(local, "s"):
        local.s = requests.Session()
    for i in range(5):
        try:
            r = local.s.get(url, params=params, timeout=25)
            if r.ok:
                return r.json()
            time.sleep(12 if r.status_code == 429 else 2**i)
        except (requests.RequestException, ValueError):
            time.sleep(2**i)
    return None


def games(sport):
    if sport == "nhl":
        idx = json.loads((BR / "strategy/nhl_extended.json").read_bytes())
        return [dict(g, slug=k) for k, g in idx.items()]
    if sport == "nba":
        want = set(pd.read_csv(BR / "strategy/share_picks.csv").slug)
        return [
            g
            for f in ("season2526_day", "data_oct")
            for g in json.loads((BR / f"{f}.json").read_bytes())
            if g["slug"] in want
        ]
    known = {g["slug"]: g for g in json.loads((BR / "poly_nfl.json").read_bytes())}
    n = pd.read_csv(ROOT / "scripts/nfl_moneylines.csv")
    return [
        known.get(r.slug) or dict(slug=r.slug, start=r.start, cond=None)
        for r in n.itertuples()
    ]


def condition(g):
    for e in get(GAMMA, slug=g["slug"]) or []:
        for m in e.get("markets", []):
            if m.get("sportsMarketType") == "moneyline" or m.get("slug") == g["slug"]:
                return m["conditionId"]


def one(g):
    cond = g.get("cond") or condition(g)
    if not cond:
        return None
    start, rows, cursor = int(g["start"]), [], None
    for page in range(300):
        d = get(TRADES, condition=cond, limit=1000, **({"cursor": cursor} if cursor else {}))
        if d is None:
            return None
        for t in d["data"]:
            if start - 3900 <= t["timestamp"] < start:
                rows.append(
                    [t["timestamp"], t["outcome_index"], t["side"], round(t["price"], 4), round(t["size"], 2)]
                )
        cursor = d["pagination"].get("next_cursor")
        if not cursor or not d["data"] or d["data"][-1]["timestamp"] < start - 3900:
            return dict(slug=g["slug"], start=start, pages=page + 1, trades=sorted(rows))
    return None


def main(sport):
    OUT.mkdir(exist_ok=True)
    dest = OUT / f"{sport}.jsonl"
    done = {json.loads(l)["slug"] for l in dest.open()} if dest.exists() else set()
    todo = [g for g in games(sport) if g["slug"] not in done]
    random.Random(7).shuffle(todo)
    t, bad = time.time(), 0
    with dest.open("a") as f, ThreadPoolExecutor(6) as ex:
        for i, r in enumerate(ex.map(one, todo), 1):
            if r:
                print(json.dumps(r, separators=(",", ":")), file=f, flush=True)
            else:
                bad += 1
            if i % 50 == 0 or i == len(todo):
                print(sport, i, "/", len(todo), "failed", bad, round(time.time() - t), "s", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
