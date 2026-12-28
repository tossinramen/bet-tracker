"""Men's college paper alerts and restricted strategy mentions, entirely offline."""

import datetime as dt
import json
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from scripts.backtest_college_mma import load
from signals import moneyline, nba_signals, ncaab_signals as n, nhl_signals

GAME = dict(
    slug="cbb-abc-xyz-2026-12-28",
    start=int(dt.datetime.fromisoformat("2026-12-29T01:00:00+00:00").timestamp()),
    teams=["Example State Tigers", "College Bears"],
    tokens=["a", "b"],
    condition="market",
    fee=0.05,
)
EVENT = "KXNCAAMBGAME-26DEC28ESTXYZ"
USER = "123456789012345678"


def event(ticker=EVENT):
    return dict(
        event_ticker=ticker,
        markets=[
            dict(ticker=ticker + "-XYZ", yes_sub_title="Other name", status="active"),
            dict(ticker=ticker + "-EST", yes_sub_title="Example St.", status="active"),
        ],
    )


class College(unittest.TestCase):
    def test_unique_match_date_and_team_order(self):
        games = {GAME["slug"]: GAME}
        self.assertEqual(
            n.match_games(games, [event()])[GAME["slug"]]["tickers"],
            [EVENT + "-EST", EVENT + "-XYZ"],
        )
        self.assertFalse(n.match_games(games, [event(), event(EVENT + "2")]))
        self.assertFalse(n.match_games(games, [event(EVENT.replace("DEC28", "DEC29"))]))
        self.assertFalse(n.match_games(games, [event(EVENT.replace("AMB", "AWB"))]))
        self.assertFalse(n.match_games({"cwbb-abc-xyz-2026-12-28": GAME}, [event()]))
        bad = event()
        bad["markets"][0]["status"] = "closed"
        self.assertFalse(n.match_games(games, [bad]))
        games["cbb-ab2-xyz-2026-12-28"] = GAME
        self.assertFalse(n.match_games(games, [event()]))

    def test_replay_only_early_signals(self):
        groups = load()
        for later, expected in [(False, 68), (True, 27)]:
            picks = []
            for row in groups["cbb", later]:
                if not row.get("kalshi", {}).get("60"):
                    continue
                op, p, a, b, age = row["shots"]["60"][:5]
                game = dict(
                    row,
                    condition=row["slug"],
                    tokens=row["teams"],
                    tickers=row["teams"],
                )
                with (
                    patch.object(nhl_signals, "trade_history", return_value=[]),
                    patch.object(
                        nhl_signals,
                        "poly_snapshot",
                        return_value=((op, p, age), [a, b]),
                    ),
                    patch.object(nhl_signals, "kalshi_trades", return_value=[]),
                    patch.object(
                        nhl_signals, "snapshot", return_value=row["kalshi"]["60"]
                    ),
                ):
                    pick = n.read_signal(game, 60)
                if pick:
                    self.assertEqual((pick["sport"], pick["units"]), ("ncaab", 2))
                    self.assertLess(pick["share"], 0.60)
                    picks.append(pick)
            self.assertEqual(len(picks), expected)
        self.assertIsNone(n.read_signal(GAME, 20))


class Delivery(unittest.IsolatedAsyncioTestCase):
    def assert_ping(self, kwargs):
        self.assertEqual(kwargs["content"], f"<@{USER}>")
        self.assertEqual(
            kwargs["allowed_mentions"].to_dict(), {"users": [int(USER)], "parse": []}
        )

    async def test_paper_retry_restart_and_silent_grade(self):
        bot = Mock()
        channel = bot.get_channel.return_value
        channel.send = AsyncMock(return_value=Mock(id=1))
        reply = channel.get_partial_message.return_value.reply = AsyncMock()
        cutoff = GAME["start"] - 3600
        game = n.match_games({GAME["slug"]: GAME}, [event()])[GAME["slug"]]
        signal = nhl_signals.decide(
            game, 60, (0.4, 0.45, 10), (0.4, 0.44, 30), [30, 70]
        )
        book = dict(
            market="market",
            asset_id="a",
            tick_size=".01",
            asks=[dict(price=0.47, size=80)],
        )
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, BET_SIGNAL_MENTION_USER_ID=USER),
            patch.object(n, "schedule", return_value={GAME["slug"]: GAME}),
            patch.object(nhl_signals, "read_signal", return_value=signal) as read,
            patch.object(moneyline, "time") as clock,
            patch.object(moneyline, "get", return_value=book),
            patch.object(moneyline, "settle", return_value=1),
        ):

            def service():
                return n.NCAABAlerts(tmp, 42, lambda series: [event()], lambda: [])

            svc = service()
            clock.time.return_value = cutoff
            await svc.tick(bot)
            channel.send.assert_not_awaited()
            book["asks"][0]["price"] = 0.46
            clock.time.return_value += 45
            await svc.tick(bot)
            fresh = service()
            await fresh.tick(bot)
            clock.time.return_value = GAME["start"] - 1200
            await fresh.tick(bot)
            read.assert_called_once()
            channel.send.assert_awaited_once()
            self.assert_ping(channel.send.await_args.kwargs)
            self.assertIn("NCAAB paper", channel.send.await_args.kwargs["embed"].title)
            clock.time.return_value = GAME["start"] + 15000
            await fresh.tick(bot)
            reply.assert_awaited_once()
            self.assertFalse(reply.await_args.kwargs["mention_author"])
            self.assertEqual(
                reply.await_args.kwargs["allowed_mentions"].to_dict(), {"parse": []}
            )
            self.assertEqual(fresh.file.name, "ncaab_alerts.json")
            row = json.loads(fresh.file.read_text())[GAME["slug"]]
            self.assertEqual((row["result"], row["ask_size"]), ("won", 80))

    async def test_staked_nba_picks_only_and_no_broad_mentions(self):
        bot = Mock()
        channel = bot.get_channel.return_value
        channel.send = AsyncMock(return_value=Mock(id=42))
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, BET_SIGNAL_MENTION_USER_ID=USER),
            patch.object(nba_signals, "time", Mock(time=lambda: GAME["start"] - 1200)),
            patch.object(nba_signals, "embed", return_value=Mock()),
        ):
            svc = nba_signals.NBAAlerts(tmp, 42, None, None, None, None)
            svc.sent = {}
            for key, units in [("ML", 2), ("PROP", 0.25), ("PASS", 0)]:
                await svc.publish(bot, GAME, key, dict(kind=key, units=units), GAME["start"])
                kwargs = channel.send.await_args.kwargs
                if units:
                    self.assert_ping(kwargs)
                else:
                    self.assertNotIn("content", kwargs)
            for invalid in ("", "@everyone", USER + " <@777>"):
                os.environ["BET_SIGNAL_MENTION_USER_ID"] = invalid
                await moneyline.send_pick(channel, Mock(), 1)
                self.assertNotIn("content", channel.send.await_args.kwargs)
