"""Offline NFL signal, Discord paper delivery and replay checks."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from scripts import backtest_nfl as replay
from signals import markets, moneyline, nfl_signals as nfl

GAME = dict(
    slug="nfl-chi-gb-2026-12-25",
    start=1798221600,
    teams=["Bears", "Packers"],
    tokens=["a", "b"],
    condition="condition",
    fee=0.05,
)
CUTOFF = GAME["start"] - 3600


def trades():
    return [
        dict(timestamp=CUTOFF - 20 + i, outcome="Bears", side="BUY", price=0.5, size=2)
        for i in range(14)
    ] + [
        dict(timestamp=CUTOFF, outcome="Packers", side="SELL", price=0.55, size=1000),
        dict(timestamp=CUTOFF + 1, outcome="Bears", side="BUY", price=0.75, size=5000),
    ]


class Decisions(unittest.TestCase):
    def test_move_share_and_fee_limits(self):
        def pick(share, p=0.55):
            return nfl.decide(GAME, (0.50, p, 0), [share, 100 - share])

        self.assertEqual(pick(39.99)["units"], 2)
        self.assertIsNone(pick(40))
        self.assertIsNone(pick(79.99))
        self.assertEqual(pick(80)["units"], 1)
        self.assertIsNone(pick(80, 0.54999))
        self.assertIsNone(pick(80, 0.82))
        self.assertIsNone(nfl.decide(GAME, (0.5, 0.55, 0), [0, 0]))
        self.assertIsNone(nfl.decide(GAME, (0.5, 0.55, 0), [float("nan"), 5]))

    def test_cutoff_opposite_side_sells_and_stale_data(self):
        with patch.object(nfl, "trade_history", return_value=reversed(trades())):
            row = nfl.read_signal(GAME, 60)
        self.assertEqual(
            (row["team"], row["token"], row["signal"]), ("Packers", "b", 0.55)
        )
        self.assertEqual((row["share"], row["total_buys"], row["units"]), (0, 14, 2))
        self.assertEqual(row["ts"], CUTOFF)
        for sample in (
            trades()[:14],
            [dict(t, timestamp=CUTOFF - 21601) for t in trades()],
        ):
            with patch.object(nfl, "trade_history", return_value=sample):
                self.assertIsNone(nfl.read_signal(GAME, 60))

    def test_incomplete_history_rejected(self):
        page = dict(data=trades(), pagination=dict(has_more=True))
        with patch.object(markets, "get", return_value=page):
            with self.assertRaises(ValueError):
                nfl.read_signal(GAME, 60)


class Delivery(unittest.IsolatedAsyncioTestCase):
    async def test_ask_retry_restart_and_grading(self):
        bot = Mock()
        channel = bot.get_channel.return_value
        channel.send = AsyncMock(return_value=Mock(id=7))
        reply = channel.get_partial_message.return_value.reply = AsyncMock()
        book = dict(
            market="condition",
            asset_id="b",
            tick_size=".01",
            asks=[dict(price=0.57, size=500)],
        )
        with (
            tempfile.TemporaryDirectory() as data,
            patch.object(
                nfl, "schedule", return_value={GAME["slug"]: GAME}
            ) as schedule,
            patch.object(nfl, "trade_history", return_value=trades()) as read,
            patch.object(moneyline, "time") as clock,
            patch.object(moneyline, "get", return_value=book),
            patch.object(moneyline, "settle", return_value=0.5),
        ):
            engine = nfl.NFLAlerts(data, 123, lambda: [])
            clock.time.return_value = CUTOFF - 1
            await engine.tick(bot)
            schedule.assert_called_once_with("nfl")
            read.assert_not_called()
            clock.time.return_value = CUTOFF
            await engine.tick(bot)
            channel.send.assert_not_awaited()
            book["asks"][0]["price"] = 0.56
            clock.time.return_value += 45
            await engine.tick(bot)
            fresh = nfl.NFLAlerts(data, 123, lambda: [])
            await fresh.tick(bot)
            read.assert_called_once()
            channel.send.assert_awaited_once()
            self.assertIn("NFL paper", channel.send.await_args.kwargs["embed"].title)
            clock.time.return_value = GAME["start"] + 15000
            await fresh.tick(bot)
            reply.assert_awaited_once()
            self.assertIn("NFL paper ML", reply.await_args.args[0])
            row = json.loads((Path(data) / "nfl_alerts.json").read_text())[GAME["slug"]]
            self.assertEqual(
                (row["result"], row["profit"], row["ask"]), ("void", 0, 0.56)
            )


class Backtest(unittest.TestCase):
    def test_transferred_rules(self):
        seasons = replay.load()
        for season, rule, count, profit in [
            (2025, "NBA", 38, 1.89),
            (2026, "NBA", 39, 5.33),
            (2025, "NHL", 123, -4.37),
            (2026, "NHL", 92, -14.53),
        ]:
            bets = replay.replay(seasons[season], rule)
            self.assertEqual(len(bets), count)
            self.assertAlmostEqual(sum(b["net"] for b in bets), profit, places=2)

    def test_nhl_first_qualifying_check_wins(self):
        data = dict(
            opening=0.5,
            price_60=0.54,
            buys_a_60=20,
            buys_b_60=80,
            price_20=0.46,
            buys_a_20=10,
            buys_b_20=90,
            k_open=0.5,
            k_60=0.54,
            k_20=0.46,
        )
        game = dict(GAME, tickers=["first", "second"])
        early = replay.select(game, data, "NHL")
        self.assertEqual((early["team"], early["minutes"]), ("Bears", 60))
        del data["k_60"]
        late = replay.select(game, data, "NHL")
        self.assertEqual((late["team"], late["minutes"]), ("Packers", 20))

    def test_offline_candidate(self):
        seasons = replay.load()
        for season, count, n, wins, risk, net in [
            (2025, 284, 31, 21, 48, 8.77),
            (2026, 223, 37, 24, 53, 6.49),
        ]:
            games = seasons[season]
            self.assertEqual(len(games), count)
            bets = replay.replay(games, "NFL")
            self.assertEqual(len({b["slug"] for b in bets}), n)
            self.assertEqual(sum(b["won"] for b in bets), wins)
            self.assertEqual(sum(b["units"] for b in bets), risk)
            self.assertAlmostEqual(sum(b["net"] for b in bets), net, places=2)
            self.assertEqual(bets, replay.replay(games, (60, 5, "extremes")))
            replay.audit(bets)
            observed = [b for b in bets if b["buy_within_cap"]]
            self.assertEqual(len(observed), {2025: 24, 2026: 27}[season])
