"""Paper trend decisions, source alignment, restart safety and grading."""

import datetime as dt
import json
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from signals import book_trends as book, moneyline, nfl_signals, trend_data
from signals.trend_rules import Form, nfl_pick, nhl_reasons, nba_pick
from signals.nba_trends import NBAForm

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


def scoreboard():
    return dict(
        id="41",
        date="2026-12-26T21:30Z",
        season={"type": 2},
        status={"type": {"name": "STATUS_SCHEDULED", "completed": False}},
        competitions=[
            dict(
                competitors=[
                    dict(homeAway="home", team={"abbreviation": "IND"}, score="17"),
                    dict(homeAway="away", team={"abbreviation": "CIN"}, score="14"),
                ],
                odds=[
                    dict(
                        provider={"name": "Test Book"},
                        moneyline={
                            "home": {"close": {"odds": "-140"}},
                            "away": {"close": {"odds": "+120"}},
                        },
                        pointSpread={
                            "home": {"close": {"line": "-3", "odds": "-108"}},
                            "away": {"close": {"line": "+3", "odds": "-112"}},
                        },
                    )
                ],
            )
        ],
    )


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
        self.assertEqual(trend_data.nba_allowed(games, "1", "16", day, 2027), 103)
        self.assertIsNone(trend_data.nba_allowed(games[3:], "1", "16", day, 2027))
        with self.assertRaises(ValueError):
            trend_data.nba_allowed(games, "1", "18", day, 2027)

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
        g = dict(league="nhl", teams=["TB", "FLA"])
        row = book.ticket(g, forms, ("Book", [140, -160], [0, 0], [140, -160]))
        self.assertEqual(
            (row["team"], row["price"], row["units"], len(row["reasons"])),
            ("FLA", -160, 1, 2),
        )
        self.assertIsNone(
            book.ticket(
                g,
                [Form(False, rest=2, last4=1), Form(True, avg_score=3.999)],
                ("Book", [140, -160], [0, 0], [140, -160]),
            )
        )

    def test_grades_at_saved_line(self):
        e = scoreboard()
        g = dict(slug=e["id"], teams=book.codes(e), league="nfl")
        row = book.ticket(g, (FORMS, 16, False), book.market(e, "nfl"))
        self.assertIsNone(book.settle_book(row, e))
        e["status"]["type"] = dict(name="STATUS_FINAL", completed=True)
        self.assertEqual(book.settle_book(row, e), ("push", 0.0))
        e["competitions"][0]["competitors"][1]["score"] = "20"
        self.assertAlmostEqual(book.settle_book(row, e)[1], 100 / 112)
        e["competitions"][0]["competitors"][1]["score"] = "10"
        self.assertEqual(book.settle_book(row, e), ("lost", -1))
        e["status"]["type"]["name"] = "STATUS_CANCELED"
        self.assertEqual(book.settle_book(row, e), ("void", 0.0))
        e["competitions"][0]["odds"][0]["pointSpread"]["home"]["close"]["line"] = "-4"
        self.assertIsNone(book.market(e, "nfl"))


class Delivery(unittest.IsolatedAsyncioTestCase):
    async def test_nba_paper_t20_and_grading(self):
        bot = Mock()
        channel = bot.get_channel.return_value
        channel.send = AsyncMock(return_value=Mock(id=77))
        reply = channel.get_partial_message.return_value.reply = AsyncMock()
        e = scoreboard()
        e["season"]["year"] = 2027
        c = e["competitions"][0]
        for t, num, team in zip(c["competitors"], ["1", "2"], ["BOS", "NYK"]):
            t["team"].update(id=num, abbreviation=team)
        offer = c["odds"][0]
        offer["moneyline"]["home"]["close"]["odds"] = "-110"
        offer["moneyline"]["away"]["close"]["odds"] = "-110"
        self.assertIsNone(
            book.ticket(
                dict(league="nba", teams=["NYK", "BOS"]),
                [NBAForm(110), NBAForm(105)],
                book.market(e, "nba"),
            )
        )
        offer["overUnder"] = 220
        with tempfile.TemporaryDirectory() as folder, patch.object(
            book, "events", return_value={"41": e}
        ), patch.object(
            book, "nba_match", return_value=[NBAForm(110), NBAForm(105)]
        ) as form, patch.object(
            moneyline, "time"
        ) as clock:
            clock.time.return_value = START - 3600
            engine = book.BookTrends(folder, 123, "nba")
            await engine.tick(bot)
            form.assert_not_called()
            clock.time.return_value = START - 1200
            await engine.tick(bot)
            engine = book.BookTrends(folder, 123, "nba")
            await engine.tick(bot)
            channel.send.assert_awaited_once()
            embed = channel.send.await_args.kwargs["embed"]
            self.assertIn("BOS -3 (-108)", embed.title)
            self.assertIn("T−20", embed.description)
            self.assertEqual(engine.file.name, "nba_ats_alerts.json")
            self.assertEqual(engine.sent["41"]["probability"], 0.5)
            clock.time.return_value = START + 15000
            c["competitors"][0]["score"] = "118"
            c["competitors"][1]["score"] = "114"
            e["status"]["type"] = dict(name="STATUS_FINAL", completed=True)
            offer["pointSpread"]["home"]["close"]["line"] = "-9"
            await engine.tick(bot)
            reply.assert_awaited_once()
            self.assertAlmostEqual(engine.sent["41"]["profit"], 100 / 108)

    async def test_delivery_restart_and_reply(self):
        bot = Mock()
        channel = bot.get_channel.return_value
        channel.send = AsyncMock(return_value=Mock(id=7))
        reply = channel.get_partial_message.return_value.reply = AsyncMock()
        e = scoreboard()
        with tempfile.TemporaryDirectory() as folder, patch.object(
            book, "events", return_value={"41": e}
        ), patch.object(
            book, "nfl_match", return_value=(FORMS, 16, False)
        ), patch.object(
            moneyline, "time"
        ) as clock:
            clock.time.return_value = START - 3600
            engine = book.BookTrends(folder, 123, "nfl")
            await engine.tick(bot)
            other = book.BookTrends(folder, 123, "nfl")
            await other.tick(bot)
            channel.send.assert_awaited_once()
            self.assertIn(
                "CIN +3 (-112)", channel.send.await_args.kwargs["embed"].title
            )
            clock.time.return_value = START + 15000
            e["status"]["type"] = dict(name="STATUS_FINAL", completed=True)
            await other.tick(bot)
            reply.assert_awaited_once()
            self.assertIn("push", reply.await_args.args[0])
            self.assertEqual(
                json.loads(other.file.read_text(encoding="utf8"))["41"]["status"],
                "done",
            )
