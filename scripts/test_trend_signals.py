"""Paper trend decisions, source alignment, restart safety and grading."""

import datetime as dt
import json
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from signals import book_trends as book, moneyline, nfl_signals, trend_data
from signals.trend_rules import Form, nfl_pick, nhl_reasons, nba_pick
from signals.nba_trends import NBAForm
from scripts.trends import espn_nba

START = 1798320600
GAME = dict(
    slug="nfl-cin-ind-2026-12-26",
    start=START,
    teams=["Bengals", "Colts"],
    tokens=["a", "b"],
    condition="contract",
    fee=0.05,
)
FORMS = [Form(False, prev_allowed=13, pass_rate=0.1), Form(True, allowed=20)]


class Rules(unittest.TestCase):
    def test_nba_boundaries_and_both_sides(self):
        self.assertEqual(nba_pick([101, 110], 220, [2.2, 1.8]), (0, 0.45))
        self.assertEqual(nba_pick([113, 108], 219.5, [2.2, 1.8]), (1, 0.55))
        for avg, total, odds in [
            ([100, 100], 210, [2, 2]),
            ([100, 110], 220.5, [2, 2]),
            ([100, 110], 215, [2.21, 1.79]),
            ([100, 110], 215, [1.79, 2.21]),
            ([float("nan"), 110], 215, [2, 2]),
            ([100, 110], 0, [2, 2]),
        ]:
            self.assertIsNone(nba_pick(avg, total, odds))

    def test_nba_average_and_cup_exclusion(self):
        def event(day, score, headline=""):
            return dict(
                id=str(day),
                date=f"2026-12-{day}T22:00Z",
                season={"year": 2027},
                seasonType={"type": 2},
                competitions=[
                    dict(
                        notes=[dict(headline=headline)],
                        status={"type": {"completed": True, "name": "STATUS_FINAL"}},
                        competitors=[
                            {"team": {"id": "1"}, "score": {"value": 109}},
                            {"team": {"id": "2"}, "score": {"value": score}},
                        ],
                    )
                ],
            )

        games = [
            event(10, 101),
            event(11, 105, "NBA Cup - Semifinals"),
            event(13, 140, "NBA Cup Championship"),
            event(16, 150),
            event(17, 140),
        ]
        day = dt.date(2026, 12, 16)
        self.assertEqual(espn_nba.nba_allowed(games, "1", "16", day, 2027), 103)
        self.assertIsNone(espn_nba.nba_allowed(games[3:], "1", "16", day, 2027))
        with self.assertRaises(ValueError):
            espn_nba.nba_allowed(games, "1", "18", day, 2027)

    def test_base_has_priority_and_stale_is_a_pass(self):
        with patch.object(nfl_signals, "nfl_match") as match, patch.object(
            nfl_signals, "trade_history", return_value=[]
        ), patch.object(nfl_signals, "poly_snapshot") as snap:
            snap.return_value = ((0.5, 0.56, 0), [10, 90])
            self.assertEqual(
                nfl_signals.read_signal(GAME, 60)["rule"], nfl_signals.RULE
            )
            snap.return_value = (None, [10, 90])
            self.assertIsNone(nfl_signals.read_signal(GAME, 60))
            match.assert_not_called()
            match.return_value = (FORMS, 16, False)
            snap.return_value = ((0.42, 0.42, 0), [10, 90])
            result = nfl_signals.read_signal(GAME, 60)
            self.assertEqual(
                (result["token"], result["units"], result["signal"]), ("a", 1, 0.42)
            )
            self.assertIn(
                "Trend",
                nfl_signals.embed(
                    dict(result, ask=0.42, limit=0.43, all_in=0.43)
                ).title,
            )
            self.assertIsNone(nfl_signals.trend_signal(GAME, (0.02, 0.02, 0)))

    def test_both_sides_and_equal_votes(self):
        tied = [
            Form(False, prev_margin=20, pass_allowed=-0.1),
            Form(True, prev_margin=20, pass_allowed=-0.1),
        ]
        self.assertIsNone(nfl_pick(tied, 12, False, [False, False]))
        self.assertEqual(nfl_pick(FORMS, 16, False, [True, False], 3)[0], 0)
        self.assertIsNone(nfl_pick(FORMS, 16, False, [False, True], 3))

    def test_history_is_strictly_before_today(self):
        games = [
            dict(
                game_id="g1",
                home_team="IND",
                away_team="CIN",
                home_score="14",
                away_score="21",
                gameday="2026-12-19",
            ),
            dict(
                game_id="g2",
                home_team="CIN",
                away_team="IND",
                home_score="0",
                away_score="60",
                gameday="2026-12-26",
                week="16",
                div_game="0",
            ),
        ]
        stats = {
            ("g1", c): dict(
                passing_yards="248", passing_interceptions="1", fumbles_lost_total="2"
            )
            for c in ("IND", "CIN")
        }
        plays = {("g1", "CIN"): (3, 30), ("g1", "IND"): (-4, 25)}
        with patch.object(trend_data, "_nfl_data", return_value=(games, stats, plays)):
            (a, b), week, division = trend_data.nfl_match(START, ["CIN", "IND"])
            self.assertEqual(
                (a.avg_score, a.avg_win, a.prev_home, a.home, a.prev_giveaways),
                (21, 1, False, True, 3),
            )
            self.assertEqual(
                (a.pass_rate, b.pass_allowed, a.pass_allowed, week, division),
                (0.1, 0.1, -0.16, 16, False),
            )
            del plays["g1", "IND"]
            with self.assertRaises(KeyError):
                trend_data.nfl_match(START, ["CIN", "IND"])

    def test_nhl_calendar_and_home_side(self):
        fixtures = [
            dict(
                gameDate=f"2026-12-{day}",
                gameType=2,
                gameState="OFF",
                awayTeam=dict(abbrev="TBL", score=5 if day == 23 else 2),
                homeTeam=dict(abbrev="FLA", score=4),
            )
            for day in range(22, 27)
        ]
        with patch.object(trend_data, "get", return_value={"games": fixtures}):
            forms = trend_data.nhl_match(START, ["TB", "FLA"])
        self.assertEqual(len(nhl_reasons(*forms, True)), 2)
        self.assertEqual(len(nhl_reasons(*forms, False)), 1)
        g = dict(league="nhl", teams=["Lightning", "Panthers"])
        board = dict(ml=[0.42, 0.58], spreads=None, total=None)
        row = book.ticket(g, forms, board)
        self.assertEqual(
            (row["team"], row["label"], row["units"], len(row["reasons"])),
            ("Panthers", "Panthers ML", 1, 3),
        )
        self.assertTrue(any("3.5+" in s for s in row["reasons"]))
        self.assertIsNone(
            book.ticket(
                g,
                [Form(False, rest=2, last4=1), Form(True, avg_score=3.999)],
                board,
            )
        )
        self.assertEqual(trend_data.NHL_CODES["LAS"], "VGK")


class Delivery(unittest.IsolatedAsyncioTestCase):
    async def test_nba_t20_line_saved_and_graded(self):
        bot = Mock()
        channel = bot.get_channel.return_value
        channel.send = AsyncMock(return_value=Mock(id=77))
        reply = channel.get_partial_message.return_value.reply = AsyncMock()
        slug = "nba-nyk-bos-2026-12-26"
        games = {slug: dict(slug=slug, start=START, teams=["Knicks", "Celtics"])}
        board = dict(source="Polymarket", ml=[0.5, 0.5], spreads=[3, -3], total=220)
        price = dict(
            venue="Polymarket", condition="c", token="b", ask=0.51, fee=0.05, all_in=0.5225
        )
        with tempfile.TemporaryDirectory() as folder, patch.object(
            book, "listed", return_value=games
        ), patch.object(book.NBAResults, "sync"), patch.object(
            book.NBAResults, "record_line"
        ) as saved, patch.object(
            book.NBAResults, "match", return_value=[NBAForm(110), NBAForm(105)]
        ), patch.object(
            book.exchange, "board", return_value=board
        ), patch.object(
            book.exchange, "ticket", return_value=price
        ) as buy, patch.object(
            book.exchange, "settlement", return_value=1.0
        ), patch.object(
            moneyline, "time"
        ) as clock, patch.dict(
            "os.environ", BET_SIGNAL_MENTION_USER_ID="12345678901234567"
        ):
            clock.time.return_value = START - 3600
            engine = book.BookTrends(folder, 123, "nba")
            await engine.tick(bot)
            saved.assert_not_called()
            clock.time.return_value = START - 1200
            price["ask"] = 0.61
            await engine.tick(bot)
            channel.send.assert_not_awaited()
            price["ask"] = 0.51
            await engine.tick(bot)
            engine = book.BookTrends(folder, 123, "nba")
            await engine.tick(bot)
            channel.send.assert_awaited_once()
            saved.assert_called_with(slug, [3, -3])
            self.assertEqual(buy.call_args.args[2:], ("spread", 1))
            embed = channel.send.await_args.kwargs["embed"]
            self.assertEqual(
                channel.send.await_args.kwargs["content"], "<@12345678901234567>"
            )
            self.assertIn("Celtics -3", embed.title)
            self.assertIn("T−20", embed.description)
            self.assertIn("Polymarket ask **51¢**", embed.description)
            clock.time.return_value = START + 15000
            await engine.tick(bot)
            reply.assert_awaited_once()
            self.assertAlmostEqual(engine.sent[slug]["profit"], 1 / 0.5225 - 1)

    async def test_nfl_delivery_restart_and_push(self):
        bot = Mock()
        channel = bot.get_channel.return_value
        channel.send = AsyncMock(return_value=Mock(id=7))
        reply = channel.get_partial_message.return_value.reply = AsyncMock()
        # The slug carries the UTC date. The game is still matched by its start.
        slug = "nfl-cin-ind-2026-12-27"
        games = {slug: dict(slug=slug, start=START, teams=["Bengals", "Colts"])}
        board = dict(source="Kalshi", ml=[0.42, 0.58], spreads=[3, -3], total=None)
        price = dict(
            venue="Kalshi", ticker="KXNFLSPREAD-X-IND3", yes=False, ask=0.5, fee=0.07, all_in=0.5175
        )
        with tempfile.TemporaryDirectory() as folder, patch.object(
            book, "listed", return_value=games
        ), patch.object(
            book, "nfl_match", return_value=(FORMS, 16, False)
        ) as match, patch.object(
            book.exchange, "board", return_value=board
        ), patch.object(
            book.exchange, "ticket", return_value=price
        ), patch.object(
            book.exchange, "settlement", return_value="void"
        ), patch.object(
            moneyline, "time"
        ) as clock:
            clock.time.return_value = START - 3600
            await book.BookTrends(folder, 123, "nfl").tick(bot)
            other = book.BookTrends(folder, 123, "nfl")
            await other.tick(bot)
            channel.send.assert_awaited_once()
            match.assert_called_once_with(START, ["CIN", "IND"])
            embed = channel.send.await_args.kwargs["embed"]
            self.assertIn("Bengals +3", embed.title)
            self.assertIn("Kalshi ask", embed.description)
            clock.time.return_value = START + 15000
            await other.tick(bot)
            reply.assert_awaited_once()
            row = json.loads(other.file.read_text(encoding="utf8"))[slug]
            self.assertEqual((row["result"], row["profit"], row["status"]), ("void", 0, "done"))


if __name__ == "__main__":
    unittest.main()
