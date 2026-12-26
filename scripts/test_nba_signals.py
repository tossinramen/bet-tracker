"""Run python -m unittest scripts.test_nba_signals from the bot directory."""

import tempfile
import unittest
from unittest.mock import patch, AsyncMock, Mock
from signals import nba_signals as n

START = 20100
GAME = dict(
    slug="nba-phi-lal-2026-12-25",
    start=START,
    teams=["Sixers", "Lakers"],
    tokens=["a", "b"],
    fee=0.05,
    condition="c",
)
PICK = dict(
    pid="12",
    gid="2026-12-25_PHI_LAL",
    n="Demo Guard",
    side="under",
    cat="ast",
    line=4.5,
    pb=0.60,
)
MARKET = dict(
    title="Demo Guard: 5+ assists",
    ticker="KXNBAAST-26DEC25PHILAL-LALDEMO-5",
    floor_strike=4.5,
    status="active",
    yes_bid_dollars="0.45",
    yes_ask_dollars="0.46",
)


def trades():
    # First ten trades average 50¢. The last eligible trade moves to 54¢.
    return [
        dict(timestamp=i * 60, outcome="Sixers", side="BUY", size=2, price=0.50)
        for i in range(10)
    ] + [
        dict(
            timestamp=START - 1201, outcome="Lakers", side="BUY", size=100, price=0.46
        ),
        dict(
            timestamp=START - 1200, outcome="Sixers", side="BUY", size=10000, price=0.80
        ),
    ]


class Decisions(unittest.TestCase):
    def test_only_completed_minutes_and_pre_signal_dollars(self):
        x = trades()
        r = n.signal_from_trades(GAME, reversed(x))
        self.assertEqual((r["signal"], r["team"], r["units"]), (0.54, "Sixers", 2))
        self.assertAlmostEqual(r["share"], 10 / 56)
        self.assertIsNone(n.signal_from_trades(GAME, x[:8] + x[-2:]))
        self.assertIsNone(n.signal_from_trades(GAME, x[:10]))
        x[-2]["side"] = "SELL"
        self.assertEqual(n.signal_from_trades(GAME, x)["units"], 1)

    def test_no_early_crossing_or_reversal(self):
        x = trades()
        x.insert(
            -2,
            dict(
                timestamp=START - 1500,
                outcome="Sixers",
                side="SELL",
                price=0.62,
                size=20,
            ),
        )
        x[-2]["price"] = 0.47
        self.assertIsNone(n.signal_from_trades(GAME, x))

    def test_thresholds(self):
        def decision(share, p=0.54):
            return n.buy_share_signal(GAME, 0.5, p, [share, 100 - share])

        self.assertEqual(decision(39.99)["units"], 2)
        self.assertIsNone(decision(40))
        self.assertIsNone(decision(79.99))
        self.assertEqual(decision(80)["units"], 1)
        self.assertIsNone(decision(25, 0.5399))
        self.assertIsNone(decision(25, 0.82))
        self.assertEqual(decision(25, 0.81)["limit"], 0.82)
        self.assertIsNone(n.buy_share_signal(GAME, 0.5, 0.60, [0, 0]))
        self.assertIsNone(n.buy_share_signal(GAME, 0.5, 0.60, [float("nan"), 2]))

    @patch("signals.markets.get")
    def test_paginated(self, get):
        x = trades()
        get.side_effect = [
            dict(data=x[8:], pagination={"next_cursor": "older"}),
            dict(data=x[:8], pagination={}),
        ]
        r = n.signal_from_trades(GAME, n.trade_history(GAME))
        self.assertEqual(r["units"], 2)
        self.assertEqual(get.call_args.kwargs["cursor"], "older")

    def test_exact_prop_and_fee_edge(self):
        r = n.prop_quote(PICK, [MARKET], str.lower)
        self.assertEqual(r["units"], 0.5)
        self.assertAlmostEqual(r["all_in"], 0.55 + 0.07 * 0.55 * 0.45)
        self.assertEqual(
            n.prop_quote(dict(PICK, pb=0.57), [MARKET], str.lower)["units"], 0.25
        )
        self.assertIsNone(n.prop_quote(dict(PICK, pb=0.56), [MARKET], str.lower))
        for changes in [
            dict(title="Wrong: 5+"),
            dict(floor_strike=5.5),
            dict(yes_bid_dollars="0"),
            dict(yes_ask_dollars="0.43"),
            dict(status="closed"),
        ]:
            self.assertIsNone(n.prop_quote(PICK, [dict(MARKET, **changes)], str.lower))

    def test_card(self):
        rec = {
            "days": {
                "2026-12-25": {
                    "picks": [
                        PICK,
                        dict(PICK, side="over"),
                        dict(PICK, gid="2026-12-25_DEN_GSW"),
                        dict(PICK, result="L"),
                    ]
                }
            }
        }
        self.assertEqual(list(n.card_candidates(GAME, rec)), [(1, PICK)])

    @patch("signals.nba_signals.get")
    def test_price_cap_and_side(self, get):
        get.return_value = dict(market="c", asks=[dict(price=".59", size="10")])
        signal = n.buy_share_signal(GAME, 0.50, 0.42, [15, 85])
        r = n.moneyline(GAME, signal)
        self.assertEqual((r["team"], r["units"]), ("Lakers", 1))
        self.assertEqual(get.call_args.kwargs["token_id"], "b")
        self.assertAlmostEqual(r["all_in"], n.cost(0.59, 0.05))
        self.assertIn("85.00%", n.embed(GAME, r).description)
        get.return_value["asks"][0]["price"] = ".60"
        self.assertIsNone(n.moneyline(GAME, signal))
        get.return_value["asks"][0]["price"] = ".57"
        get.return_value["market"] = "other"
        self.assertIsNone(n.moneyline(GAME, signal))

    @patch("signals.markets.get")
    def test_settlement(self, get):
        get.return_value = {"market": dict(status="finalized", result="no")}
        self.assertEqual(n.settle(dict(kind="PROP", ticker="p")), 1)
        get.return_value = [
            {
                "markets": [
                    dict(
                        conditionId="c",
                        closed=True,
                        outcomes='["Sixers","Lakers"]',
                        outcomePrices='["0","1"]',
                    )
                ]
            }
        ]
        self.assertEqual(
            n.settle(dict(kind="ML", condition="c", slug=GAME["slug"], team="Sixers")),
            0,
        )


CLEAR = dict(
    teams={c.upper() for c in GAME["slug"].split("-")[1:3]}, status={}, source="lineups"
)


class Delivery(unittest.IsolatedAsyncioTestCase):
    async def test_persistent_dedup_and_independent_props(self):
        with tempfile.TemporaryDirectory() as data:

            def service():
                card = {"days": {"2026-12-25": {"picks": [PICK]}}}
                engine = n.NBAAlerts(
                    data, 123, lambda: card, lambda norm: CLEAR, str.lower, lambda: []
                )
                engine.games = {GAME["slug"]: GAME}
                engine.refresh_at = START
                return engine

            bot = Mock()
            send = bot.get_channel.return_value.send = AsyncMock(
                return_value=Mock(id=42)
            )
            with patch.object(n, "time", Mock(time=lambda: START - 1199)), patch.object(
                n, "trade_history", return_value=trades()
            ), patch.object(n, "prop_markets", return_value=[MARKET]), patch.object(
                n,
                "get",
                return_value=dict(market="c", asks=[dict(price=".54", size="50")]),
            ):
                await service().tick(bot)
                await service().tick(bot)
                self.assertEqual(send.await_count, 2)
                self.assertTrue(
                    all("u" in c.kwargs["embed"].title for c in send.await_args_list)
                )

    @patch("signals.nba_signals.trade_history")
    async def test_ml_window_retry_and_legacy(self, history):
        with tempfile.TemporaryDirectory() as data:
            bot = Mock()
            svc = n.NBAAlerts(data, 1585281249038045327, None, None, None, None)
            svc.sent = {}
            send = bot.get_channel.return_value.send = AsyncMock(
                return_value=Mock(id=4)
            )
            history.return_value = trades()
            t = START - n.ML_LEAD
            with patch.object(n, "time") as clock, patch.object(n, "get") as get:
                for now in [t - 600, t - 1, t + n.GRACE + 1, t + 600]:
                    clock.time.return_value = now
                    await svc.scan_ml(bot, GAME, set())
                clock.time.return_value = t
                await svc.scan_ml(bot, GAME, {GAME["slug"]})
                history.assert_not_called()
                get.return_value = dict(market="c", asks=[dict(price=0.56, size=10)])
                await svc.scan_ml(bot, GAME, set())
                send.assert_not_awaited()
                get.return_value["asks"][0]["price"] = 0.55
                await svc.scan_ml(bot, GAME, set())
                await svc.scan_ml(bot, GAME, set())
                history.assert_called_once()
                bot.get_channel.assert_called_once_with(1585281249038045327)
                send.assert_awaited_once()
                self.assertIn("2u", send.await_args.kwargs["embed"].title)

    async def test_props_need_current_injury_data(self):
        def down(norm):
            raise ValueError("No current NBA injury source")

        name = PICK["n"].lower()
        for source, posts in (
            (lambda norm: CLEAR, 1),
            (lambda norm: dict(CLEAR, status={name: "questionable"}), 1),
            (lambda norm: dict(CLEAR, status={name: "out"}), 0),
            (lambda norm: dict(CLEAR, status={name: "doubtful"}), 0),
            (lambda norm: dict(CLEAR, teams={"LAL"}), 0),
            (down, 0),
        ):
            with tempfile.TemporaryDirectory() as data, patch.object(
                n, "prop_markets", return_value=[MARKET]
            ), patch.object(n, "time", Mock(time=lambda: START - 1199)):
                engine = n.NBAAlerts(
                    data,
                    123,
                    lambda: {"days": {"2026-12-25": {"picks": [PICK]}}},
                    source,
                    str.lower,
                    lambda: [],
                )
                engine.sent = {}
                bot = Mock()
                send = bot.get_channel.return_value.send = AsyncMock(
                    return_value=Mock(id=9)
                )
                await engine.scan_props(bot, [GAME])
                self.assertEqual(send.await_count, posts)


if __name__ == "__main__":
    unittest.main()
