"""NHL two-check moneylines. Discord alerts only, with a separate net results ledger."""

import datetime as dt
import logging
import math
from zoneinfo import ZoneInfo

import discord

from .markets import KALSHI, cost, get, schedule, trade_history
from .moneyline import MoneylineAlerts, cents, poly_quote, poly_snapshot, snapshot

log = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")
CHECKS = {60: 0.03, 20: 0.02}
KALSHI_RATE = 0.07


def games_for_alerts(kalshi_events, aliases):
    """Require an exact date and both team codes. Align contracts to Poly outcome order."""
    games = schedule("nhl")
    if not games:
        return {}
    markets = {}
    for event in kalshi_events("KXNHLGAME"):
        tickers = {
            m["ticker"].rsplit("-", 1)[1]: m["ticker"]
            for m in event["markets"]
            if m.get("status") == "active"
        }
        if len(tickers) == 2:
            markets[event["event_ticker"]] = tickers
    paired = {}
    for slug, game in games.items():
        day = dt.datetime.fromtimestamp(game["start"], ET).strftime("%y%b%d").upper()
        a, b = [aliases.get(c, c).upper() for c in slug.split("-")[1:3]]
        for pair in (a + b, b + a):
            match = markets.get("KXNHLGAME-" + day + pair)
            if match and set(match) == {a, b}:
                paired[slug] = dict(game, tickers=[match[a], match[b]])
                break
    return paired


def kalshi_trades(ticker, cutoff):
    params = dict(ticker=ticker, limit=1000, max_ts=cutoff + 1)
    for _ in range(200):
        data = get(KALSHI + "/markets/trades", **params)
        yield from data["trades"]
        if not data.get("cursor"):
            return
        params["cursor"] = data["cursor"]
    raise ValueError("Incomplete Kalshi history")


def decide(game, minutes, poly, kalshi, buys):
    if not poly or not kalshi or not all(math.isfinite(v) and v >= 0 for v in buys):
        return None
    p0, p, age = poly
    k0, k, kage = kalshi
    move, kmove = p - p0, k - k0
    if move * kmove <= 0 or min(abs(move), abs(kmove)) < CHECKS[minutes] - 1e-9:
        return None
    side = int(move < 0)
    total = sum(buys)
    if not total:
        return None
    share = buys[side] / total
    if (minutes == 60) != (share < 0.60):
        return None

    def align(value):
        return value if side == 0 else 1 - value

    if not (0 < align(p) < 0.98 and 0 < align(k) < 0.98):
        return None
    return dict(
        kind="ML",
        sport="nhl",
        slug=game["slug"],
        start=game["start"],
        condition=game["condition"],
        team=game["teams"][side],
        other=game["teams"][1 - side],
        minutes=minutes,
        units=2 if minutes == 60 else 1,
        signal=align(p),
        opening=align(p0),
        ksignal=align(k),
        kopening=align(k0),
        age=age,
        kage=kage,
        share=share,
        dollars=buys[side],
        total=total,
        ticker=game["tickers"][side],
        token=game["tokens"][side],
    )


def read_signal(game, minutes):
    cutoff = game["start"] - minutes * 60
    ps, buys = poly_snapshot(game, trade_history(game), cutoff)
    kalshi = []
    if not ps or abs(ps[1] - ps[0]) < CHECKS[minutes] - 1e-9:
        return None
    for side, ticker in enumerate(game["tickers"]):
        for t in kalshi_trades(ticker, cutoff):
            ts = int(
                dt.datetime.fromisoformat(
                    t["created_time"].replace("Z", "+00:00")
                ).timestamp()
            )
            p = float(t["yes_price_dollars"])
            if ts <= cutoff and 0 < p < 1:
                kalshi.append((ts, 1 - p if side else p))
    return decide(game, minutes, ps, snapshot(kalshi, cutoff), buys)


def kalshi_ask(ticker):
    # A resting NO bid is a marketable YES ask on this team contract.
    book = get(f"{KALSHI}/markets/{ticker}/orderbook", depth=1)["orderbook_fp"]
    bid = max(
        (
            (float(p), float(q))
            for p, q in book.get("no_dollars") or []
            if 0 < float(p) < 1 and float(q) > 0
        ),
        default=None,
    )
    return (round(1 - bid[0], 6), bid[1]) if bid else (None, None)


def quote(game, signal):
    try:
        kask, ksize = kalshi_ask(signal["ticker"])
    except Exception as exc:
        log.warning(
            "NHL Kalshi comparison unavailable for %s: %s", signal["ticker"], exc
        )
        kask, ksize = None, None
    row = poly_quote(game, signal)
    return dict(row, kask=kask, ksize=ksize) if row else None


def embed(s):
    e = discord.Embed(
        title=f"NHL · {s['team']} ML · {s['units']}u",
        url="https://polymarket.com/event/" + s["slug"],
        colour=0x15806B,
        description=f"vs {s['other']} · <t:{s['start']}:F>\n**{s['minutes']} min before puck drop**",
    )
    e.add_field(
        name="Opening → signal",
        inline=False,
        value=(
            f"Polymarket {cents(s['opening'])} → {cents(s['signal'])} (+{cents(s['signal']-s['opening'])})\n"
            f"Kalshi {cents(s['kopening'])} → {cents(s['ksignal'])} (+{cents(s['ksignal']-s['kopening'])})"
        ),
    )
    e.add_field(
        name="Polymarket buy dollars at signal",
        inline=False,
        value=(
            f"{s['team']} **{s['share']:.2%}** · ${s['dollars']:,.2f}\n"
            f"{s['other']} {1-s['share']:.2%} · ${s['total']-s['dollars']:,.2f}\n"
            f"Total ${s['total']:,.2f}"
        ),
    )
    e.add_field(
        name="Polymarket entry",
        inline=False,
        value=(
            f"**Ask {cents(s['ask'])}** · {s['ask_size']:,.2f} shares · **{1/s['all_in']:.3f}×** after fees\n"
            f"**Max {cents(s['limit'])}** · {1/cost(s['limit'],s['fee']):.3f}× after fees at limit\n"
            f"At ask, win **+{s['units']*(1/s['all_in']-1):.2f}u** / loss **−{s['units']}u**"
        ),
    )
    k = s["kask"]
    note = "No live YES ask available"
    if k is not None:
        cap = round(s["ksignal"] + 0.01, 6)
        note = (
            f"YES ask {cents(k)} · {s['ksize']:,.2f} contracts · {1/cost(k,KALSHI_RATE):.3f}× after fees"
            f" · cap {cents(cap)}" + (" · above cap" if k > cap else "")
        )
    e.add_field(name="Kalshi comparison only", value=note, inline=False)
    e.set_footer(
        text="NHL • Estimated fees • Grade uses the Polymarket ask • Quotes can change"
    )
    e.timestamp = dt.datetime.fromtimestamp(s["quoted"], dt.timezone.utc)
    return e


class NHLAlerts(MoneylineAlerts):
    sport = "nhl"
    label = "NHL"
    checks = CHECKS
    read_signal = staticmethod(read_signal)
    quote = staticmethod(quote)
    embed = staticmethod(embed)

    def __init__(self, data_dir, channel_id, kalshi_events, aliases, legacy):
        super().__init__(data_dir, channel_id, legacy)
        self.kalshi_events, self.aliases = kalshi_events, aliases

    def games_for_alerts(self):
        return games_for_alerts(self.kalshi_events, self.aliases)
