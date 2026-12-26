"""Main spread, total and moneyline from Polymarket, with Kalshi as the price backup."""

import datetime as dt
import json
import logging
import math

from .markets import BOOK, GAMMA, KALSHI, cost, get, settle
from .trend_data import ET

log = logging.getLogger(__name__)
KALSHI_RATE = 0.07
SERIES = {"nba": "KXNBA", "nfl": "KXNFL", "nhl": "KXNHL"}
# Polymarket slug code to Kalshi ticker code. Identical codes are omitted.
KALSHI_CODES = {
    "nba": {},
    "nfl": {"LA": "LAR", "JAX": "JAC", "WSH": "WAS"},
    "nhl": {"MON": "MTL", "LAK": "LA", "CAL": "CGY", "LAS": "VGK", "UTAH": "UTA"},
}


def middle(bid, ask):
    """Midpoint of a usable two-sided quote."""
    try:
        bid, ask = float(bid), float(ask)
    except (TypeError, ValueError):
        return None
    return (bid + ask) / 2 if 0 < bid <= ask < 1 and ask - bid <= 0.06 + 1e-9 else None


def main_line(rows):
    """The (line, price, market) trading closest to even. Alternates are not main lines."""
    rows = [r for r in rows if r[1] is not None and (2 * r[0]).is_integer()]
    best = min(rows, key=lambda r: (abs(r[1] - 0.5), abs(r[0])), default=None)
    return best if best and abs(best[1] - 0.5) <= 0.08 else None


def poly_event(slug):
    for e in get(GAMMA, slug=slug):
        if e.get("slug") == slug:
            return e
    return None


def game_start(event):
    for m in event.get("markets", []):
        if m.get("sportsMarketType") == "moneyline" and m.get("gameStartTime"):
            return int(
                dt.datetime.fromisoformat(
                    m["gameStartTime"].replace("Z", "+00:00")
                ).timestamp()
            )
    return None


def poly_board(g, event):
    """Prices ordered like g["teams"]. `sides` holds what is needed to buy each team."""
    live = [
        m
        for m in event.get("markets", [])
        if m.get("active") and m.get("acceptingOrders") and not m.get("closed")
    ]
    ml = [m for m in live if m.get("sportsMarketType") == "moneyline"]
    if len(ml) != 1 or json.loads(ml[0]["outcomes"]) != g["teams"]:
        return None
    p = middle(ml[0].get("bestBid"), ml[0].get("bestAsk"))
    if p is None:
        return None
    board = dict(
        source="Polymarket", ml=[p, 1 - p], spreads=None, total=None, spread=None
    )
    rows = []
    for m in live:
        kind = m.get("sportsMarketType")
        if kind not in ("spreads", "totals") or m.get("line") is None:
            continue
        rows.append(
            (kind, float(m["line"]), middle(m.get("bestBid"), m.get("bestAsk")), m)
        )
    total = main_line([r[1:] for r in rows if r[0] == "totals"])
    spread = main_line(
        [
            r[1:]
            for r in rows
            if r[0] == "spreads"
            and sorted(json.loads(r[3]["outcomes"])) == sorted(g["teams"])
        ]
    )
    if total:
        board["total"] = total[0]
    if spread:
        line, _, m = spread
        first = json.loads(m["outcomes"])[0] == g["teams"][0]
        board["spreads"] = [line, -line] if first else [-line, line]
        board["spread"] = m
    board["moneyline"] = ml[0]
    return board


def poly_ticket(g, board, kind, side):
    """The live ask for one team. The settlement fields match signals.markets.settle."""
    m = board[kind]
    token = json.loads(m["clobTokenIds"])[
        json.loads(m["outcomes"]).index(g["teams"][side])
    ]
    book = get(BOOK, token_id=token)
    if (
        book["market"].lower() != m["conditionId"].lower()
        or str(book["asset_id"]) != token
    ):
        return None
    offers = [
        (float(a["price"]), float(a["size"]))
        for a in book["asks"]
        if 0 < float(a["price"]) < 1 and float(a["size"]) > 0
    ]
    if not offers:
        return None
    ask = min(p for p, _ in offers)
    fee = float((m.get("feeSchedule") or {}).get("rate", 0.05))
    if m.get("feesEnabled") is False:
        fee = 0
    return dict(
        venue="Polymarket",
        condition=m["conditionId"],
        token=token,
        ask=ask,
        ask_size=sum(q for p, q in offers if p == ask),
        fee=fee,
        all_in=cost(ask, fee),
    )


def kalshi_event(g, kind):
    """Try both team orders on the game's Eastern date."""
    day = dt.datetime.fromtimestamp(g["start"], ET).strftime("%y%b%d").upper()
    a, b = kalshi_codes(g)
    for pair in (a + b, b + a):
        ticker = f"{SERIES[g['league']]}{kind}-{day}{pair}"
        try:
            data = get(f"{KALSHI}/events/{ticker}", with_nested_markets="true")
        except Exception as exc:
            if getattr(getattr(exc, "response", None), "status_code", None) == 404:
                continue
            raise
        return [m for m in data["event"]["markets"] if m.get("status") == "active"]
    return []


def kalshi_codes(g):
    names = KALSHI_CODES[g["league"]]
    return [names.get(c, c) for c in g["codes"]]


def kalshi_board(g):
    codes = kalshi_codes(g)

    def code(m):
        return m["ticker"].rsplit("-", 1)[1].rstrip("0123456789")

    def mid(m):
        return middle(m.get("yes_bid_dollars"), m.get("yes_ask_dollars"))

    games = {code(m): m for m in kalshi_event(g, "GAME")}
    if set(games) != set(codes):
        return None
    prices = [mid(games[c]) for c in codes]
    if None in prices:
        return None
    board = dict(
        source="Kalshi",
        ml=[p / sum(prices) for p in prices],
        spreads=None,
        total=None,
        spread=None,
        moneyline=[(games[c]["ticker"], True) for c in codes],
    )
    if g["league"] == "nhl":
        return board
    rows = [
        (-float(m["floor_strike"]), mid(m), m)
        for m in kalshi_event(g, "SPREAD")
        if m.get("floor_strike") is not None and code(m) in codes
    ]
    spread = main_line(rows)
    if spread:
        line, _, m = spread
        first = code(m) == codes[0]
        board["spreads"] = [line, -line] if first else [-line, line]
        board["spread"] = [(m["ticker"], first), (m["ticker"], not first)]
    if g["league"] == "nba":
        total = main_line(
            [
                (float(m["floor_strike"]), mid(m), m)
                for m in kalshi_event(g, "TOTAL")
                if m.get("floor_strike") is not None
            ]
        )
        board["total"] = total[0] if total else None
    return board


def kalshi_ticket(g, board, kind, side):
    ticker, yes = board[kind][side]
    m = get(f"{KALSHI}/markets/{ticker}")["market"]
    ask = float(m["yes_ask_dollars"]) if yes else 1 - float(m["yes_bid_dollars"])
    if m.get("status") != "active" or not 0 < ask < 1:
        return None
    ask = round(ask, 6)
    return dict(
        venue="Kalshi",
        ticker=ticker,
        yes=yes,
        ask=ask,
        fee=KALSHI_RATE,
        all_in=cost(ask, KALSHI_RATE),
    )


def board(g, need):
    """`need` lists required fields. Kalshi is read only if Polymarket cannot supply them."""
    for name, read in (
        ("Polymarket", lambda: poly_board(g, poly_event(g["slug"]) or {})),
        ("Kalshi", lambda: kalshi_board(g)),
    ):
        try:
            b = read()
        except Exception as exc:
            log.warning("%s prices unavailable for %s: %s", name, g["slug"], exc)
            continue
        if b and all(b.get(k) is not None for k in need):
            return b
        log.info("%s has no usable %s for %s", name, "/".join(need), g["slug"])
    return None


def ticket(g, b, kind, side):
    return (poly_ticket if b["source"] == "Polymarket" else kalshi_ticket)(
        g, b, kind, side
    )


def settlement(row):
    """1, 0, "void" or None while open."""
    if row["venue"] == "Polymarket":
        return settle(row)
    m = get(f"{KALSHI}/markets/{row['ticker']}")["market"]
    if m.get("status") not in ("finalized", "settled"):
        return None
    if m.get("result") in ("yes", "no"):
        return float((m["result"] == "yes") == row["yes"])
    return "void"


def finite(v):
    return v is not None and math.isfinite(v)
