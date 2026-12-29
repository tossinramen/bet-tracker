"""Public market discovery, price history and settlement. No trading credentials."""

import datetime as dt
import json
import re
import threading
import time

import requests

KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
GAMMA = "https://gamma-api.polymarket.com/events"
TRADES = "https://data-api.polymarket.com/v2/trades"
BOOK = "https://clob.polymarket.com/book"


_local = threading.local()


def session():
    if not hasattr(_local, "session"):
        _local.session = requests.Session()
        _local.session.mount("https://", requests.adapters.HTTPAdapter(max_retries=1))
    return _local.session


def get(url, **params):
    r = session().get(url, params=params, timeout=12)
    r.raise_for_status()
    return r.json()


# The latest full listing per sport, so the trend trackers do not download it a second time.
LISTED = {}


def listed(sport, age=600):
    at, games = LISTED.get(sport, (0, None))
    return games if time.time() - at < age else schedule(sport)


def schedule(sport="nba", *, tag_slug=None, **filters):
    """Discover listed games, keeping the league slug separate from its API tag."""
    games = {}
    for offset in range(0, 2000, 100):
        page = get(
            GAMMA,
            tag_slug=tag_slug or sport,
            closed="false",
            limit=100,
            offset=offset,
            **filters
        )
        for e in page:
            slug = e.get("slug", "")
            if not re.fullmatch(
                re.escape(sport) + r"-[a-z0-9]+-[a-z0-9]+-\d{4}-\d\d-\d\d", slug
            ):
                continue
            m = next(
                (
                    x
                    for x in e.get("markets", [])
                    if x.get("sportsMarketType") == "moneyline"
                ),
                None,
            )
            if not m or not m.get("gameStartTime") or not m.get("acceptingOrders"):
                continue
            start = int(
                dt.datetime.fromisoformat(
                    m["gameStartTime"].replace("Z", "+00:00")
                ).timestamp()
            )
            if start <= time.time():
                continue
            teams = json.loads(m["outcomes"])
            tokens = json.loads(m["clobTokenIds"])
            if len(teams) != 2 or len(tokens) != 2:
                continue
            games[slug] = dict(
                slug=slug,
                start=start,
                condition=m["conditionId"],
                teams=teams,
                tokens=tokens,
                fee=(
                    float((m.get("feeSchedule") or {}).get("rate", 0.05))
                    if m.get("feesEnabled", True)
                    else 0
                ),
            )
        if len(page) < 100:
            break
    if not tag_slug and not filters:
        LISTED[sport] = (time.time(), games)
    return games


def cost(p, rate):
    return p + rate * p * (1 - p)


def trade_history(game):
    """Read once at T−20. Incomplete pages cannot establish opening or buy share."""
    args = dict(condition=game["condition"], limit=1000)
    for _ in range(300):
        data = get(TRADES, **args)
        yield from data["data"]
        cursor = data["pagination"].get("next_cursor")
        if not cursor:
            if data["pagination"].get("has_more"):
                raise ValueError("Missing trade history cursor")
            return
        args["cursor"] = cursor
    raise ValueError("Incomplete trade history")


def settle(r):
    if r["kind"] == "PROP":
        m = get(KALSHI + "/markets/" + r["ticker"])["market"]
        if m.get("status") not in ("finalized", "settled"):
            return None
        if m.get("result") in ("yes", "no"):
            return float(m["result"] == "no")
        if m.get("result") in ("void", "canceled", "cancelled"):
            return "void"
        if m.get("settlement_value_dollars") is not None:
            return 1 - float(m["settlement_value_dollars"])
        return None
    for e in get(GAMMA, slug=r["slug"]):
        for m in e.get("markets", []):
            if m.get("conditionId") != r["condition"] or not m.get("closed"):
                continue
            prices = [float(p) for p in json.loads(m.get("outcomePrices") or "[]")]
            if sorted(prices) == [0.0, 1.0] or prices == [0.5, 0.5]:
                return prices[json.loads(m["outcomes"]).index(r["team"])]
    return None
