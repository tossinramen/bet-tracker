"""Pregame NBA alerts. Read-only public market data, no order placement."""

import asyncio
import datetime as dt
import json
import logging
import math
import time
from pathlib import Path

import discord

from .markets import BOOK, KALSHI, cost, get, schedule, settle, trade_history
from . import nba_agree
from .injuries import BLOCKED
from .moneyline import buy_share_pick, send_pick

log = logging.getLogger(__name__)

ML_RULE = "buy_share_4c_t20"
ML_LEAD = 20 * 60
PROP_SERIES = {
    "reb": "KXNBAREB",
    "ast": "KXNBAAST",
    "pts": "KXNBAPTS",
    "pra": "KXNBAPRA",
}
PROP_GAME_CAP = 4
GRACE = 180
CARD_SECONDS = 45


def signal_from_trades(game, trades):
    cutoff = game["start"] - ML_LEAD
    buys = [0.0, 0.0]
    points = []
    for r in trades:
        ts = int(r["timestamp"])
        if ts >= cutoff or r["outcome"] not in game["teams"]:
            continue
        side = game["teams"].index(r["outcome"])
        price = float(r["price"])
        if not 0 <= price <= 1:
            raise ValueError("Invalid trade price")
        points.append((ts, price if side == 0 else 1 - price))
        if r["side"] == "BUY":
            buys[side] += float(r["size"]) * price
    if len(points) < 10 or sum(buys) <= 0:
        return None
    # Match the historical tie break and the last fully completed trade minute.
    points.sort()
    opening = sum(p for _, p in points[:10]) / 10
    minutes = {ts // 60 * 60 + 60: round(p, 4) for ts, p in points}
    closed = [p for end, p in minutes.items() if end <= cutoff]
    if len(closed) < 10:
        return None
    return buy_share_signal(game, opening, closed[-1], buys)


def buy_share_signal(game, opening, p, buys):
    return buy_share_pick(
        game, opening, p, buys, rule=ML_RULE, lead=ML_LEAD, min_move=0.04
    )


def moneyline(game, signal):
    idx = game["teams"].index(signal["team"])
    book = get(BOOK, token_id=game["tokens"][idx])
    if book.get("market", "").lower() != game["condition"].lower():
        return None
    tick = float(book.get("tick_size") or 0.01)
    limit = round(math.floor(signal["limit"] / tick + 1e-9) * tick, 6)
    ask = min(
        (float(a["price"]) for a in book["asks"] if float(a["size"]) > 0), default=None
    )
    if ask is None or not 0 < ask <= limit + 1e-9:
        return None
    return dict(signal, ask=ask, limit=limit, all_in=cost(ask, game["fee"]))


def card_candidates(game, card):
    day = game["slug"][-10:]
    a, b = game["slug"].split("-")[1:3]
    rec = card.get("days", {}).get(day) or {}
    for i, p in enumerate(rec.get("picks") or [], 1):
        if p["gid"].lower() != f"{day}_{a}_{b}" or p["cat"] not in PROP_SERIES:
            continue
        if p["side"] != "under" or p.get("result") or p.get("actual") is not None:
            continue
        if not 0 < float(p.get("pb") or 0) < 1:
            continue
        yield i, p


def prop_quote(p, markets, norm):
    """Exact event/athlete/stat and half-point line only. An under buys NO."""
    if float(p["line"]) % 1 != 0.5:
        return None
    matches = [
        m
        for m in markets
        if norm(m["title"].split(":")[0]) == norm(p["n"])
        and m.get("floor_strike") is not None
        and float(m["floor_strike"]) == p["line"]
        and m["ticker"].rsplit("-", 1)[-1] == str(int(p["line"] + 0.5))
        and m.get("status") == "active"
    ]
    if len(matches) != 1:
        return None
    m = matches[0]
    bid = float(m.get("yes_bid_dollars") or 0)
    ask = float(m.get("yes_ask_dollars") or 0)
    if not 0 < bid <= ask < 1:
        return None
    no = 1 - bid
    price = cost(no, 0.07)
    probability = float(p["pb"])
    edge = probability / price - 1
    if edge <= 1e-9:
        return None
    # Stronger tier limited to categories with broad enough matched history.
    units = 2 if edge >= 0.05 - 1e-9 and p["cat"] in ("reb", "ast") else 1
    stat = {"ast": "assists", "reb": "rebounds", "pra": "PTS+REB+AST", "pts": "points"}[
        p["cat"]
    ]
    return dict(
        kind="PROP",
        rule="under20",
        label=f"{p['n']} under {p['line']} {stat}",
        ticker=m["ticker"],
        ask=no,
        all_in=price,
        units=units,
        model=probability,
        ev=edge,
        cat=p["cat"],
        pid=str(p["pid"]),
        line=p["line"],
        gid=p["gid"],
    )


def prop_markets(game, cat):
    day, a, b = game["slug"][-10:], *game["slug"].split("-")[1:3]
    date = dt.date.fromisoformat(day).strftime("%y%b%d").upper()
    series = PROP_SERIES[cat]
    for pair in (a + b, b + a):
        ticker = f"{series}-{date}{pair.upper()}"
        markets = get(KALSHI + "/markets", event_ticker=ticker, limit=1000)["markets"]
        if markets:
            return [m for m in markets if m["ticker"].startswith(ticker + "-")]
    return []


def embed(game, r):
    units = r["units"]
    title = f"{units:g}u · {r['label']}" if units else f"PASS · 0u · {r['label']}"
    pair = " vs ".join(game["slug"].split("-")[1:3]).upper()
    lines = [f"**{pair}** · <t:{game['start']}:F>"]
    if r["kind"] == "ML":
        lines += [
            f"**20 min before tip** · {100*r['op']:.2f}¢ → {100*r['signal']:.2f}¢ "
            f"(+{100*(r['signal']-r['op']):.2f}¢ from open)",
            f"Buy dollars **{r['share']:.2%}** · ${r['side_buys']:,.0f} of ${r['total_buys']:,.0f}",
            f"Polymarket ask **{100*r['ask']:.2f}¢** · max **{100*r['limit']:.2f}¢**",
            f"Odds at ask **{1/r['all_in']:.3f}** after est. fees · cancel unfilled orders at tip",
        ]
        if r.get("agreement") == "agree":
            lines.append(
                f"**Spread trend agrees** · raised from {units - nba_agree.EXTRA:g}u to {units:g}u"
            )
        url = "https://polymarket.com/event/" + game["slug"]
    else:
        lines += [
            f"Model #{r['rank']} · blended probability **{r['model']:.1%}** · T−20",
            f"Kalshi **NO** ask **{r['ask']*100:.2f}¢** · use this price or better",
            f"Projected return {r['ev']:+.1%} · model estimate {r['ev']*units:+.3f}u",
            f"`{r['ticker']}`",
        ]
        if r.get("warning"):
            lines.append("⚠ " + r["warning"])
        url = None
    if units:
        lines.append(
            f"Break-even {r['all_in']:.1%} incl. est. fees · win **+{units*(1/r['all_in']-1):.2f}u** / loss **−{units:g}u**"
        )
    e = discord.Embed(
        title=title,
        description="\n".join(lines),
        url=url,
        colour=0x24896B if units else 0x839095,
    )
    e.set_footer(
        text="NBA • Alert estimates use quoted prices. Actual fills may differ."
    )
    return e


class NBAAlerts:
    def __init__(
        self, data_dir, channel_id, card, injuries, norm, legacy, prop_channel_id=None
    ):
        self.file = Path(data_dir) / "nba_alerts.json"
        self.channel_id = channel_id
        self.prop_channel_id = prop_channel_id or channel_id
        self.card, self.injuries, self.norm, self.legacy = card, injuries, norm, legacy
        self.partner = None  # the NBA spread tracker, set in main.py
        self.sent = None
        self.games = {}
        self.signals = {}
        self.refresh_at = self.grade_at = self.card_at = 0
        self.picks = None
        self.lock = asyncio.Lock()
        self.limit = asyncio.Semaphore(5)

    def save(self):
        temp = self.file.with_suffix(".tmp")
        temp.write_text(json.dumps(self.sent), encoding="utf8")
        temp.replace(self.file)

    async def call(self, fn, *args):
        async with self.limit:
            return await asyncio.to_thread(fn, *args)

    async def publish(self, bot, g, key, r, deadline):
        if not r or key in self.sent:
            return
        channel_id = self.prop_channel_id if r["kind"] == "PROP" else self.channel_id
        channel = bot.get_channel(channel_id) or await bot.fetch_channel(channel_id)
        if time.time() > deadline or time.time() >= g["start"]:
            return
        message = embed(g, r)
        # Reserve before sending. A timed-out send may already have reached Discord.
        self.sent[key] = {
            **r,
            "start": g["start"],
            "condition": g["condition"],
            "slug": g["slug"],
            "posted": int(time.time()),
            "channel_id": channel_id,
            "status": "sending",
        }
        self.save()
        try:
            msg = await send_pick(channel, message, r["units"])
        except discord.HTTPException as exc:
            if exc.status < 500:
                del self.sent[key]
                self.save()
            raise
        self.sent[key].update(
            message_id=msg.id, status="pending" if r["units"] else "pass"
        )
        self.save()
        log.info("NBA alert %s sent (%su)", key, r["units"])

    async def ml_signal(self, g):
        cutoff = g["start"] - ML_LEAD
        # Only the book may change during the short retry window.
        cache_key = (g["condition"], cutoff, g["fee"])
        if cache_key not in self.signals:
            self.signals[cache_key] = await self.call(
                signal_from_trades, g, trade_history(g)
            )
        return self.signals[cache_key]

    async def opinion(self, slug):
        """The team the price move backs at T-20, or None. Raises if unreadable."""
        g = self.games[slug]
        if time.time() < g["start"] - ML_LEAD:
            raise ValueError("Before the price-move check")
        signal = await self.ml_signal(g)
        return signal and signal["team"]

    async def scan_ml(self, bot, g, legacy):
        slug = g["slug"]
        key = "ml:" + slug
        cutoff = g["start"] - ML_LEAD
        if slug in legacy or key in self.sent or not 0 <= time.time() - cutoff <= GRACE:
            return
        try:
            signal = await self.ml_signal(g)
            if signal:
                verdict = await nba_agree.compare(
                    self.partner, slug, signal["team"], cutoff
                )
                alert = verdict and await self.call(moneyline, g, signal)
                if not alert:
                    return
                if verdict == "conflict":
                    self.sent[key] = nba_agree.skipped(
                        dict(
                            alert,
                            start=g["start"],
                            condition=g["condition"],
                            slug=slug,
                        )
                    )
                    self.save()
                    return
                alert["agreement"] = verdict
                if verdict == "agree":
                    alert["units"] += nba_agree.EXTRA
                await self.publish(bot, g, key, alert, cutoff + GRACE)
        except Exception:
            log.exception("NBA moneyline scan failed for %s", slug)

    async def scan_props(self, bot, due):
        if not due:
            return
        if self.picks is None or time.time() - self.card_at >= CARD_SECONDS:
            self.picks = await self.call(self.card)
            self.card_at = time.time()
        pending = [(g, i, p) for g in due for i, p in card_candidates(g, self.picks)]
        if not pending:
            return
        try:
            injuries = await self.call(self.injuries, self.norm)
        except Exception as exc:
            log.warning("NBA props held, no injury data: %s", exc)
            return
        market_keys = {(g["slug"], p["cat"]): g for g, i, p in pending}
        batches = await asyncio.gather(
            *(self.call(prop_markets, g, cat) for (_, cat), g in market_keys.items()),
            return_exceptions=True,
        )
        markets = dict(zip(market_keys, batches))
        alerts = []
        for g, i, p in pending:
            ms = markets[g["slug"], p["cat"]]
            if isinstance(ms, Exception):
                log.warning("NBA prop market unavailable: %s", ms)
                continue
            if not {c.upper() for c in g["slug"].split("-")[1:3]} <= injuries["teams"]:
                log.warning("NBA prop held, %s not in injury data", g["slug"])
                continue
            status = injuries["status"].get(self.norm(p["n"]), "")
            if status in BLOCKED:
                log.info("NBA prop skipped, %s is %s", p["n"], status)
                continue
            r = prop_quote(p, ms, self.norm)
            if not r:
                continue
            if status == "questionable":
                r["warning"] = "Check availability before entry. Questionable."
            r.update(rank=i, ts=g["start"] - 1200)
            alerts.append((g, r))
        for g, r in sorted(alerts, key=lambda x: -x[1]["ev"]):
            used = sum(
                x["units"]
                for x in self.sent.values()
                if x["slug"] == g["slug"] and x["kind"] == "PROP"
            )
            key = f"prop:{g['slug']}:{r['pid']}"
            if used + r["units"] <= PROP_GAME_CAP:
                await self.publish(bot, g, key, r, r["ts"] + GRACE)

    async def grade(self, bot):
        now = time.time()
        for r in list(self.sent.values()):
            if r["status"] not in ("pending", "graded") or now < r["start"] + 4 * 3600:
                continue
            try:
                if r["status"] == "pending":
                    price = await self.call(settle, r)
                    if price is None:
                        continue
                    net = (
                        0 if price == "void" else r["units"] * (price / r["all_in"] - 1)
                    )
                    r.update(status="graded", profit=net)
                    self.save()
                channel_id = r.get("channel_id", self.channel_id)
                channel = bot.get_channel(channel_id) or await bot.fetch_channel(
                    channel_id
                )
                msg = channel.get_partial_message(r["message_id"])
                total = sum(
                    a["profit"]
                    for a in self.sent.values()
                    if a.get("profit") is not None
                    and a["kind"] == r["kind"]
                    and (
                        r["kind"] != "ML"
                        or (a.get("rule") == ML_RULE) == (r.get("rule") == ML_RULE)
                    )
                )
                group = r["kind"]
                if group == "ML":
                    group = "ML buy share" if r.get("rule") == ML_RULE else "ML legacy"
                await msg.reply(
                    f"**{r['label']}** · {r['profit']:+.2f}u at alert price · NBA {group} {total:+.2f}u",
                    mention_author=False,
                    allowed_mentions=discord.AllowedMentions.none(),
                )
                r["status"] = "done"
                self.save()
            except discord.NotFound:
                r["status"] = "message missing"
                self.save()
            except Exception:
                log.exception("NBA settlement failed for %s", r["label"])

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
                    self.games = await self.call(schedule)
                    self.refresh_at = now + 300
                    self.signals = {
                        k: v for k, v in self.signals.items() if now <= k[1] + GRACE
                    }
                except Exception:
                    log.exception("NBA schedule unavailable")
            games = sorted(
                (g for g in self.games.values() if g["start"] > now),
                key=lambda g: g["start"],
            )
            legacy = {r["slug"] for r in self.legacy() if r.get("sport") == "nba"}
            due = [g for g in games if ML_LEAD - GRACE <= g["start"] - now <= ML_LEAD]
            tasks = [self.scan_ml(bot, g, legacy) for g in due]
            tasks.append(self.scan_props(bot, due))
            if now >= self.grade_at:
                self.grade_at = now + 600
                tasks.append(self.grade(bot))
            for result in await asyncio.gather(*tasks, return_exceptions=True):
                if isinstance(result, Exception):
                    log.error("NBA alert task failed: %r", result)
            log.info(
                "NBA alerts checked %d scheduled games, %d in T-20 window",
                len(games),
                len(due),
            )
