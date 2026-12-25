"""Offline checks for hockey decisions, live price handling and Discord delivery."""

import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
from signals import moneyline, nhl_signals as n

START = 1798326000
CHANNEL = 1585281249038045327
GAME = dict(
    slug="nhl-mon-tor-2026-12-26",
    start=START,
    teams=["Canadiens", "Leafs"],
    tokens=["tok0", "tok1"],
    condition="c",
    fee=0.05,
    tickers=["MTL", "TOR"],
)
POLY = (0.50, 0.53, 10)
KAL = (0.48, 0.51, 6)


def signal(m=60):
    return n.decide(GAME, m, POLY, KAL, [59, 41] if m == 60 else [60, 40])


def book(p=0.54):
    return dict(
        asset_id="tok0",
        market="c",
        tick_size="0.01",
        asks=[
            dict(price=0.99, size=99),
            dict(price=p, size=50),
            dict(price=0.5, size=0),
        ],
    )


def offered(m=60):
    with patch.object(n, "kalshi_ask", return_value=(0.52, 34)), patch.object(
        moneyline, "get", return_value=book()
    ):
        return n.quote(GAME, signal(m))


class Decisions(unittest.TestCase):
    def test_boundary(self):
        self.assertEqual(signal()["units"], 2)
        self.assertEqual(signal(20)["units"], 1)
        self.assertIsNone(n.decide(GAME, 60, POLY, KAL, [60, 40]))
        self.assertIsNone(n.decide(GAME, 20, POLY, KAL, [59.99, 40.01]))
        self.assertIsNone(n.decide(GAME, 60, POLY, KAL, [0, 0]))
        self.assertIsNone(n.decide(GAME, 20, POLY, (0.5, 0.480, 1), [80, 20]))
        self.assertIsNone(n.decide(GAME, 60, POLY, (0.5, 0.529, 1), [20, 80]))
        self.assertIsNone(n.decide(GAME, 20, (0.5, 0.5199, 1), KAL, [80, 20]))
        self.assertIsNone(n.decide(GAME, 20, POLY, None, [80, 20]))
        self.assertIsNone(moneyline.snapshot([(1, 0.5)] * 14, 1))
        self.assertIsNone(moneyline.snapshot([(1, 0.5)] * 15, 21602))

    def test_team_two(self):
        r = n.decide(GAME, 20, (0.5, 0.48, 6), (0.44, 0.42, 7), [19, 81])
        self.assertEqual(
            (r["units"], r["team"], r["ticker"], r["token"]),
            (1, "Leafs", "TOR", "tok1"),
        )
        self.assertAlmostEqual(r["share"], 0.81)
        self.assertAlmostEqual(r["ksignal"], 0.58)

    def test_team_alignment_and_date(self):
        tag = dt.datetime.fromtimestamp(START, n.ET).strftime("%y%b%d").upper()
        ev = "KXNHLGAME-" + tag + "TORMTL"
        markets = [dict(ticker=ev + "-" + c, status="active") for c in ("TOR", "MTL")]
        with patch.object(n, "schedule", return_value={GAME["slug"]: GAME}):
            fetch = lambda _: [dict(event_ticker=ev, markets=markets)]
            matched = n.games_for_alerts(fetch, {"mon": "mtl"})
            self.assertEqual(
                matched[GAME["slug"]]["tickers"], [ev + "-MTL", ev + "-TOR"]
            )
            markets[0]["status"] = "closed"
            self.assertFalse(n.games_for_alerts(fetch, {"mon": "mtl"}))

    def test_only_eligible_buys_and_no_future_trade(self):
        t = START - 3600
        p = [
            dict(
                outcome=GAME["teams"][i % 2],
                side="BUY",
                timestamp=t - 20 + i,
                price=0.5,
                size=2,
            )
            for i in range(14)
        ]
        p += [
            dict(outcome="Leafs", side="SELL", price=0.47, size=2000, timestamp=t),
            dict(
                outcome="Canadiens", side="BUY", price=0.01, size=9000, timestamp=t + 1
            ),
        ]
        k = [
            dict(
                created_time=dt.datetime.fromtimestamp(
                    t - 14 + i, dt.timezone.utc
                ).isoformat(),
                yes_price_dollars=price,
            )
            for i, price in enumerate([0.5] * 14 + [0.47, 0.9])
        ]
        with patch.object(n, "trade_history", return_value=reversed(p)), patch.object(
            n, "kalshi_trades", side_effect=[[], k]
        ):
            r = n.read_signal(GAME, 60)
        self.assertEqual((r["dollars"], r["total"], r["units"]), (7, 14, 2))
        self.assertAlmostEqual(r["signal"], 0.53)
        self.assertAlmostEqual(r["ksignal"], 0.53)

    def test_no_bid_and_ask(self):
        with patch.object(
            n, "get", return_value=dict(orderbook_fp={"no_dollars": [[".47", "51"]]})
        ):
            self.assertEqual(n.kalshi_ask("MTL"), (0.53, 51))
        with patch.object(n, "get", return_value=dict(orderbook_fp={})):
            self.assertEqual(n.kalshi_ask("MTL"), (None, None))

    def test_cap_and_fees(self):
        r = offered()
        self.assertEqual((r["limit"], r["ask"], r["ask_size"]), (0.54, 0.54, 50))
        self.assertAlmostEqual(r["all_in"], 0.54 + 0.05 * 0.54 * 0.46)
        card = str(n.embed(r).to_dict())
        for expected in [
            "2u",
            "59.00%",
            "$59.00",
            "$41.00",
            "$100.00",
            "54¢",
            "52¢",
            f"{1 / (.54 + .05 * .54 * .46):.3f}",
        ]:
            self.assertIn(expected, card)
        with patch.object(n, "kalshi_ask", return_value=(None, None)):
            for bad in [
                book(0.55),
                dict(book(), market="x"),
                dict(book(), asset_id="tok1"),
                dict(book(), asks=[]),
            ]:
                with patch.object(moneyline, "get", return_value=bad):
                    self.assertIsNone(n.quote(GAME, signal()))
            with patch.object(moneyline, "get", return_value=book(0.52)):
                x = n.quote(GAME, dict(signal(), signal=0.533))
                self.assertEqual(x["limit"], 0.54)
                self.assertAlmostEqual(x["all_in"], n.cost(0.52, 0.05))

    def test_net_and_void(self):
        x = offered()
        self.assertAlmostEqual(
            moneyline.grade_result(x, 1)[1], 2 * (1 / (0.54 + 0.05 * 0.54 * 0.46) - 1)
        )
        self.assertEqual(moneyline.grade_result(x, 0), ("lost", -2))
        self.assertEqual(moneyline.grade_result(x, 0.5), ("void", 0))
        self.assertIn(
            "1–1",
            moneyline.record(
                [
                    dict(result="won", profit=1),
                    dict(result="lost", profit=-2),
                    dict(result="void", profit=0),
                ],
                "NHL",
            ),
        )


class Delivery(unittest.IsolatedAsyncioTestCase):
    async def test_persistence_grading_channel_and_dedup(self):
        with tempfile.TemporaryDirectory() as tmp:

            def engine():
                s = n.NHLAlerts(tmp, CHANNEL, None, {}, lambda: [])
                s.games = {GAME["slug"]: GAME}
                s.refresh_at = START + 99999
                return s

            bot = Mock()
            ch = bot.get_channel.return_value
            ch.send = AsyncMock(return_value=Mock(id=55))
            reply = ch.get_partial_message.return_value.reply = AsyncMock()
            r = offered()
            with patch.object(moneyline, "time") as clock, patch.object(
                n.NHLAlerts, "read_signal", return_value=signal()
            ) as read, patch.object(
                n.NHLAlerts, "quote", side_effect=[None, r]
            ), patch.object(
                moneyline, "settle", return_value=1
            ):
                svc = engine()
                for offset in [4000, 3800, 3600, 3555, 1200]:
                    clock.time.return_value = START - offset
                    await svc.tick(bot)
                await engine().tick(bot)
                read.assert_called_once()
                ch.send.assert_awaited_once()
                bot.get_channel.assert_called_with(CHANNEL)
                clock.time.return_value = START + 14500
                await engine().tick(bot)
                await engine().tick(bot)
                reply.assert_awaited_once()
                self.assertIn("NHL ML **1–0**", reply.await_args.args[0])
                log = json.loads((Path(tmp) / "nhl_alerts.json").read_text())
                self.assertAlmostEqual(
                    log[GAME["slug"]]["profit"], moneyline.grade_result(r, 1)[1]
                )
                self.assertFalse((Path(tmp) / "nba_alerts.json").exists())

    async def test_late_fallback_only_if_early_not_sent(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc = n.NHLAlerts(tmp, CHANNEL, None, {}, lambda: [])
            svc.games = {GAME["slug"]: GAME}
            svc.refresh_at = START + 99999
            bot = Mock()
            bot.get_channel.return_value.send = AsyncMock(return_value=Mock(id=2))
            r = offered(20)
            with patch.object(moneyline, "time") as clock, patch.object(
                n.NHLAlerts, "read_signal", side_effect=[None, signal(20)]
            ) as read, patch.object(n.NHLAlerts, "quote", return_value=r):
                for offset in [3600, 1800, 1200]:
                    clock.time.return_value = START - offset
                    await svc.tick(bot)
                self.assertEqual(read.call_count, 2)
                self.assertEqual(svc.sent[GAME["slug"]]["units"], 1)
                bot.get_channel.return_value.send.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
