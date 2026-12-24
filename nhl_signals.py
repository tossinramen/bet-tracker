"""NHL two-check moneylines. Discord alerts only, with a separate net results ledger."""

import asyncio
import datetime as dt
import json
import logging
import math
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import discord

from nba_signals import BOOK, KALSHI, cost, get, schedule, settle, trade_history

log = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")
GRACE = 180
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


def snapshot(points, cutoff):
    # The bot's opening average and last trade both break second-level ties by price.
    points.sort()
    if len(points) < 15 or points[-1][0] < cutoff - 6 * 3600:
        return None
    return sum(p for _, p in points[:10]) / 10, points[-1][1], cutoff - points[-1][0]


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
    poly, kalshi, buys = [], [], [0.0, 0.0]
    for t in trade_history(game):
        ts = int(t["timestamp"])
        if ts > cutoff or t["outcome"] not in game["teams"]:
            continue
        side = game["teams"].index(t["outcome"])
        p = float(t["price"])
        if not 0 <= p <= 1:
            raise ValueError("Bad Polymarket trade price")
        poly.append((ts, 1 - p if side else p))
        if t["side"] == "BUY":
            buys[side] += p * float(t["size"])
    ps = snapshot(poly, cutoff)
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
    book = get(BOOK, token_id=signal["token"])
    if (
        book["market"].lower() != signal["condition"].lower()
        or str(book["asset_id"]) != signal["token"]
    ):
        return None
    tick = float(book["tick_size"])
    if not 0 < tick < 1:
        return None
    # Snap down to an exchange tick without ever chasing the live ask.
    limit = round(math.floor((signal["signal"] + 0.01) / tick + 1e-9) * tick, 8)
    offers = [
        (float(a["price"]), float(a["size"]))
        for a in book["asks"]
        if 0 < float(a["price"]) < 1 and float(a["size"]) > 0
    ]
    if not offers:
        return None
    ask = min(p for p, _ in offers)
    if ask > limit + 1e-9:
        return None
    qty = sum(q for p, q in offers if p == ask)
    rate = game["fee"]
    return dict(
        signal,
        ask=ask,
        ask_size=qty,
        limit=limit,
        fee=rate,
        all_in=cost(ask, rate),
        kask=kask,
        ksize=ksize,
        quoted=int(time.time()),
    )


def cents(p):
    return f"{100*p:.2f}".rstrip("0").rstrip(".") + "¢"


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


def grade_result(row, price):
    if price == "void" or price == 0.5:
        return "void", 0.0
    if price not in (0, 1):
        raise ValueError("Unknown settlement")
    return ("won" if price else "lost"), row["units"] * (price / row["all_in"] - 1)


def record(rows):
    done = [r for r in rows if r.get("result") in ("won", "lost")]
    wins = sum(r["result"] == "won" for r in done)
    return f"NHL ML **{wins}–{len(done)-wins}** · **{sum(r['profit'] for r in done):+.2f}u** after estimated fees"


class NHLAlerts:
    def __init__(self, data_dir, channel_id, kalshi_events, aliases, legacy):
        self.file = Path(data_dir) / "nhl_alerts.json"
        self.channel_id = channel_id
        self.kalshi_events, self.aliases, self.legacy = kalshi_events, aliases, legacy
        self.sent = None
        self.games = {}
        self.signals = {}
        self.refresh_at = self.grade_at = 0
        self.limit = asyncio.Semaphore(4)
        self.lock = asyncio.Lock()

    def save(self):
        temp = self.file.with_suffix(".tmp")
        temp.write_text(json.dumps(self.sent), encoding="utf8")
        temp.replace(self.file)

    async def call(self, fn, *args):
        async with self.limit:
            return await asyncio.to_thread(fn, *args)

    async def scan(self, bot, g, m):
        slug = g["slug"]
        cut = g["start"] - 60 * m
        if slug in self.sent or not 0 <= time.time() - cut <= GRACE:
            return
        key = (g["condition"], tuple(g["tickers"]), cut)
        try:
            if key not in self.signals:
                self.signals[key] = await self.call(read_signal, g, m)
            signal = self.signals[key]
            if signal is None:
                return
            channel = bot.get_channel(self.channel_id) or await bot.fetch_channel(
                self.channel_id
            )
            row = await self.call(quote, g, signal)
            if not row or time.time() > cut + GRACE or slug in self.sent:
                return
            message = embed(row)
            # Reserve before sending so an ambiguous timeout cannot create a second pick.
            row.update(status="sending", posted=int(time.time()))
            self.sent[slug] = row
            self.save()
            try:
                msg = await channel.send(
                    embed=message, allowed_mentions=discord.AllowedMentions.none()
                )
            except discord.HTTPException as exc:
                if exc.status < 500:
                    del self.sent[slug]
                    self.save()
                raise
            row.update(status="pending", message_id=msg.id)
            self.save()
            log.info("NHL alert %s at T-%s (%su)", slug, m, row["units"])
        except Exception:
            log.exception("NHL check failed for %s at T-%s", slug, m)

    async def grade(self, bot):
        for row in list(self.sent.values()):
            if (
                row["status"] not in ("pending", "graded")
                or time.time() < row["start"] + 4 * 3600
            ):
                continue
            try:
                if row["status"] == "pending":
                    price = await self.call(settle, row)
                    if price is None:
                        continue
                    outcome, net = grade_result(row, price)
                    row.update(result=outcome, profit=net, status="graded")
                    self.save()
                channel = bot.get_channel(self.channel_id) or await bot.fetch_channel(
                    self.channel_id
                )
                msg = channel.get_partial_message(row["message_id"])
                try:
                    await msg.reply(
                        f"**{row['team']} ML** {row['result']} · {row['profit']:+.2f}u at {cents(row['ask'])} ask\n"
                        + record(self.sent.values()),
                        mention_author=False,
                        allowed_mentions=discord.AllowedMentions.none(),
                    )
                    row["status"] = "done"
                except discord.NotFound:
                    row["status"] = "message missing"
                self.save()
            except Exception:
                log.exception("NHL settlement failed for %s", row["slug"])

    async def tick(self, bot):
        async with self.lock:
            if self.sent is None:
                self.sent = (
                    json.loads(self.file.read_text(encoding="utf8"))
                    if self.file.exists()
                    else {}
                )
            now = time.time()
            if now >= self.refresh_at:
                try:
                    self.games = await self.call(
                        games_for_alerts, self.kalshi_events, self.aliases
                    )
                    self.refresh_at = now + 300
                    self.signals = {
                        k: s for k, s in self.signals.items() if now <= k[-1] + GRACE
                    }
                    log.info(
                        "NHL alerts matched %d games on both venues", len(self.games)
                    )
                except Exception:
                    log.exception("NHL schedule refresh failed")
            legacy = {r["slug"] for r in self.legacy() if r.get("sport") == "nhl"}
            now = time.time()
            tasks = [
                self.scan(bot, g, m)
                for g in self.games.values()
                for m in CHECKS
                if g["slug"] not in legacy and 0 <= now - (g["start"] - 60 * m) <= GRACE
            ]
            if now >= self.grade_at:
                self.grade_at = now + 600
                tasks.append(self.grade(bot))
            await asyncio.gather(*tasks)
