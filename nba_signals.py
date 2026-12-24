"""Pregame NBA alerts. Read-only public market data, no order placement."""

import asyncio
import datetime as dt
import json
import logging
import math
import re
import time
from pathlib import Path

import discord
import requests

KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
GAMMA = "https://gamma-api.polymarket.com/events"
TRADES = "https://data-api.polymarket.com/v2/trades"
BOOK = "https://clob.polymarket.com/book"
log = logging.getLogger(__name__)

ML_RULE = "buy_share_4c_t20"
ML_LEAD = 20 * 60
MIN_ODDS = 1.20
PROP_SERIES = {
    "reb": "KXNBAREB",
    "ast": "KXNBAAST",
    "pts": "KXNBAPTS",
    "pra": "KXNBAPRA",
}
PROP_GAME_CAP = 1.0
GRACE = 180


def get(url, **params):
    r = requests.get(url, params=params, timeout=12)
    r.raise_for_status()
    return r.json()


def schedule(sport="nba"):
    """Discover all listed games in one paginated pass, including days beyond tomorrow."""
    games = {}
    for offset in range(0, 2000, 100):
        page = get(GAMMA, tag_slug=sport, closed="false", limit=100, offset=offset)
        for e in page:
            slug = e.get("slug", "")
            if not re.fullmatch(
                re.escape(sport) + r"-[a-z]+-[a-z]+-\d{4}-\d\d-\d\d", slug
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
            return
        args["cursor"] = cursor
    raise ValueError("Incomplete trade history")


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
    if not 0.02 < p < 0.98 or abs(p - opening) < 0.04 - 1e-9:
        return None
    idx = int(p < opening)
    signal = round(1 - p if idx else p, 6)
    op = 1 - opening if idx else opening
    total = sum(buys)
    if total <= 0 or not all(math.isfinite(v) and v >= 0 for v in buys):
        return None
    share = buys[idx] / total
    if share < 0.40:
        units = 2
    elif share >= 0.80:
        units = 1
    else:
        return None
    limit = round(signal + 0.01, 6)
    if cost(limit, game["fee"]) > 1 / MIN_ODDS:
        return None
    return dict(
        rule=ML_RULE,
        ts=game["start"] - ML_LEAD,
        op=op,
        signal=signal,
        limit=limit,
        share=share,
        side_buys=buys[idx],
        total_buys=total,
        units=units,
        team=game["teams"][idx],
        kind="ML",
        label=game["teams"][idx] + " ML",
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
    units = 0.5 if edge >= 0.05 - 1e-9 and p["cat"] in ("reb", "ast") else 0.25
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


class NBAAlerts:
    def __init__(self, data_dir, channel_id, card, injuries, norm, legacy):
        self.file = Path(data_dir) / "nba_alerts.json"
        self.channel_id = channel_id
        self.card, self.injuries, self.norm, self.legacy = card, injuries, norm, legacy
        self.sent = None
        self.games = {}
        self.signals = {}
        self.refresh_at = self.grade_at = 0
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
        channel = bot.get_channel(self.channel_id) or await bot.fetch_channel(
            self.channel_id
        )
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
            "status": "sending",
        }
        self.save()
        try:
            msg = await channel.send(
                embed=message, allowed_mentions=discord.AllowedMentions.none()
            )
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

    async def scan_ml(self, bot, g, legacy):
        slug = g["slug"]
        key = "ml:" + slug
        cutoff = g["start"] - ML_LEAD
        if slug in legacy or key in self.sent or not 0 <= time.time() - cutoff <= GRACE:
            return
        try:
            # Only the book may change during the short retry window.
            cache_key = (g["condition"], cutoff, g["fee"])
            if cache_key not in self.signals:
                self.signals[cache_key] = await self.call(
                    signal_from_trades, g, trade_history(g)
                )
            signal = self.signals[cache_key]
            if signal:
                alert = await self.call(moneyline, g, signal)
                await self.publish(bot, g, key, alert, cutoff + GRACE)
        except Exception:
            log.exception("NBA moneyline scan failed for %s", slug)

    async def scan_props(self, bot, due):
        if not due:
            return
        card = await self.call(self.card)
        pending = [(g, i, p) for g in due for i, p in card_candidates(g, card)]
        if not pending:
            return
        try:
            injuries = await self.call(self.injuries)
        except Exception as exc:
            log.warning("NBA injury data unavailable for prop check: %s", exc)
            injuries = {}
        statuses = {
            self.norm(inj.get("athlete", {}).get("displayName", "")): str(
                inj.get("status") or ""
            ).lower()
            for team in injuries.values()
            for inj in team
        }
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
            status = statuses.get(self.norm(p["n"]), "")
            if status in ("out", "doubtful", "suspended", "inactive"):
                continue
            r = prop_quote(p, ms, self.norm)
            if not r:
                continue
            if len(injuries) < 15 or status in ("questionable", "day-to-day"):
                r["warning"] = "Check availability before entry. " + (
                    status.title() if status else "Injury feed unavailable."
                )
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
                channel = bot.get_channel(self.channel_id) or await bot.fetch_channel(
                    self.channel_id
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
