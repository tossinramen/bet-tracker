"""Shared Polymarket snapshots, quotes, delivery and grading for moneyline alerts."""

import asyncio
import json
import logging
import math
import os
import re
import time
from pathlib import Path

import discord

from .markets import BOOK, cost, get, settle

log = logging.getLogger(__name__)
GRACE = 180
MIN_ODDS = 1.20


async def send_pick(channel, message, units):
    """Allow only the configured user's mention, and only on a new staked pick."""
    user_id = os.getenv("BET_SIGNAL_MENTION_USER_ID", "").strip()
    if units > 0 and re.fullmatch(r"[1-9][0-9]{16,19}", user_id):
        user = discord.Object(id=int(user_id))
        return await channel.send(
            content=f"<@{user.id}>",
            embed=message,
            allowed_mentions=discord.AllowedMentions(
                users=[user], roles=False, everyone=False, replied_user=False
            ),
        )
    return await channel.send(
        embed=message, allowed_mentions=discord.AllowedMentions.none()
    )


def snapshot(points, cutoff):
    # The bot's opening average and last trade both break second-level ties by price.
    points.sort()
    if len(points) < 15 or points[-1][0] < cutoff - 6 * 3600:
        return None
    return sum(p for _, p in points[:10]) / 10, points[-1][1], cutoff - points[-1][0]


def poly_snapshot(game, trades, cutoff):
    poly, buys = [], [0.0, 0.0]
    for t in trades:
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
    return snapshot(poly, cutoff), buys


def buy_share_pick(game, opening, p, buys, *, rule, lead, min_move):
    if not 0 <= opening <= 1 or not 0.02 < p < 0.98:
        return None
    if abs(p - opening) < min_move - 1e-9:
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
    if not 0 <= game["fee"] <= 1 or cost(limit, game["fee"]) > 1 / MIN_ODDS:
        return None
    return dict(
        rule=rule,
        ts=game["start"] - lead,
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


def poly_quote(game, signal):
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
        quoted=int(time.time()),
    )


def cents(p):
    return f"{100*p:.2f}".rstrip("0").rstrip(".") + "¢"


def grade_result(row, price):
    if price == "void" or price == 0.5:
        return "void", 0.0
    if price not in (0, 1):
        raise ValueError("Unknown settlement")
    return ("won" if price else "lost"), row["units"] * (price / row["all_in"] - 1)


def record(rows, label):
    done = [r for r in rows if r.get("result") in ("won", "lost")]
    wins = sum(r["result"] == "won" for r in done)
    return f"{label} ML **{wins}–{len(done)-wins}** · **{sum(r['profit'] for r in done):+.2f}u** after estimated fees"


class MoneylineAlerts:
    """One alert per game. Each sport supplies its schedule, checks and message."""

    def __init__(self, data_dir, channel_id, legacy):
        self.file = Path(data_dir) / f"{self.sport}_alerts.json"
        self.channel_id = channel_id
        self.legacy = legacy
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

    def signal_key(self, g, cut):
        return (
            g["condition"],
            tuple(g.get("tickers", ())),
            tuple(g["tokens"]),
            g["fee"],
            cut,
        )

    async def scan(self, bot, g, m):
        slug = g["slug"]
        cut = g["start"] - 60 * m
        if slug in self.sent or not 0 <= time.time() - cut <= GRACE:
            return
        key = self.signal_key(g, cut)
        try:
            if key not in self.signals:
                self.signals[key] = await self.call(self.read_signal, g, m)
            signal = self.signals[key]
            if signal is None:
                return
            channel = bot.get_channel(self.channel_id) or await bot.fetch_channel(
                self.channel_id
            )
            row = await self.call(self.quote, g, signal)
            if not row or time.time() > cut + GRACE or slug in self.sent:
                return
            row = await self.review(g, row, cut)
            if not row or time.time() > cut + GRACE or slug in self.sent:
                return
            if row.get("status") == "skipped":
                self.sent[slug] = row
                self.save()
                return
            message = self.embed(row)
            # Reserve before sending so an ambiguous timeout cannot create a second pick.
            row.update(
                status="sending", posted=int(time.time()), channel_id=self.channel_id
            )
            self.sent[slug] = row
            self.save()
            try:
                msg = await send_pick(channel, message, row["units"])
            except discord.HTTPException as exc:
                if exc.status < 500:
                    del self.sent[slug]
                    self.save()
                raise
            row.update(status="pending", message_id=msg.id)
            self.save()
            log.info(f"{self.label} alert %s at T-%s (%su)", slug, m, row["units"])
        except Exception:
            log.exception(f"{self.label} check failed for %s at T-%s", slug, m)

    async def review(self, g, row, cut):
        """Last look before posting. None retries on the next pass."""
        return row

    def settlement(self, row):
        price = settle(row)
        return grade_result(row, price) if price is not None else None

    def result_message(self, row):
        return (
            f"**{row['team']} ML** {row['result']} · {row['profit']:+.2f}u at {cents(row['ask'])} ask\n"
            + record(self.sent.values(), self.label)
        )

    async def grade(self, bot):
        for row in list(self.sent.values()):
            if (
                row["status"] not in ("pending", "graded")
                or time.time() < row["start"] + 4 * 3600
            ):
                continue
            try:
                if row["status"] == "pending":
                    result = await self.call(self.settlement, row)
                    if result is None:
                        continue
                    outcome, net = result
                    row.update(result=outcome, profit=net, status="graded")
                    self.save()
                # Reply where the pick was posted, even if the sport has moved channels since.
                channel_id = row.get("channel_id", self.channel_id)
                channel = bot.get_channel(channel_id) or await bot.fetch_channel(
                    channel_id
                )
                msg = channel.get_partial_message(row["message_id"])
                try:
                    await msg.reply(
                        self.result_message(row),
                        mention_author=False,
                        allowed_mentions=discord.AllowedMentions.none(),
                    )
                    row["status"] = "done"
                except discord.NotFound:
                    row["status"] = "message missing"
                self.save()
            except Exception:
                log.exception(f"{self.label} settlement failed for %s", row["slug"])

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
                    self.games = await self.call(self.games_for_alerts)
                    self.refresh_at = now + 300
                    self.signals = {
                        k: s for k, s in self.signals.items() if now <= k[-1] + GRACE
                    }
                    log.info(f"{self.label} alerts found %d games", len(self.games))
                except Exception:
                    log.exception(f"{self.label} schedule refresh failed")
            legacy = {r["slug"] for r in self.legacy() if r.get("sport") == self.sport}
            now = time.time()
            tasks = [
                self.scan(bot, g, m)
                for g in self.games.values()
                for m in self.checks
                if g["slug"] not in legacy and 0 <= now - (g["start"] - 60 * m) <= GRACE
            ]
            if now >= self.grade_at:
                self.grade_at = now + 600
                tasks.append(self.grade(bot))
            await asyncio.gather(*tasks)
