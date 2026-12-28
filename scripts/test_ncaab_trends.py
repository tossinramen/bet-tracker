"""Run python -m unittest scripts.test_ncaab_trends from the bot directory."""

import tempfile
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch

from signals import ncaab_trends as n

DAY = "2026-12-28"


def game(day, away, home, score=None, neutral=False):
    return dict(day=day, neutral=neutral, ids=[away, home], names=[away, home], score=score)


def season(last=(70, 72), wins=1, neutral=False, today=("Bad", "Good")):
    """Good plays at home four times and ends on `last`. Bad wins `wins` of five."""
    rows = [game(f"2026-12-0{i}", "X", "Good", [60, 80]) for i in range(1, 5)]
    rows.append(game("2026-12-20", "X", "Good", list(last)))
    rows += [game(f"2026-12-1{i}", "Y", "Bad", [60, 80] if i < wins else [80, 60]) for i in range(5)]
    return rows + [game(DAY, *today, neutral=neutral)]


class Rules(unittest.TestCase):
    def test_close_home_win(self):
        teams = ["Bad", "Good"]
        self.assertEqual(n.pick(season(), DAY, teams), (1, n.CLOSE_WIN))
        self.assertEqual(n.pick(season(), DAY, teams[::-1]), (0, n.CLOSE_WIN))
        self.assertEqual(n.pick(season((70, 73)), DAY, teams)[0], 1)
        self.assertIsNone(n.pick(season((70, 74)), DAY, teams))
        self.assertIsNone(n.pick(season((72, 70)), DAY, teams))
        self.assertIsNone(n.pick(season(today=("Good", "Bad")), DAY, teams))

    def test_opponent_limit_includes_forty_percent(self):
        self.assertTrue(n.pick(season(wins=2), DAY, ["Bad", "Good"]))
        self.assertIsNone(n.pick(season(wins=3), DAY, ["Bad", "Good"]))

    def test_neutral_site_uses_any_win(self):
        rows = season((60, 90), neutral=True)
        self.assertEqual(n.pick(rows, DAY, ["Bad", "Good"]), (1, n.NEUTRAL))
        self.assertIsNone(n.pick(season((90, 60), neutral=True), DAY, ["Bad", "Good"]))

    def test_one_known_name_is_enough_but_a_conflict_is_not(self):
        self.assertEqual(n.pick(season(), DAY, ["Bad U", "Good"])[0], 1)
        self.assertEqual(n.pick(season(), DAY, ["Good", "Bad U"])[0], 0)
        self.assertEqual(n.pick(season(), DAY, ["Bad", "Good U"])[0], 1)
        self.assertIsNone(n.pick(season(), DAY, ["Bad U", "Good U"]))
        self.assertIsNone(n.pick(season() + [game(DAY, "Q", "R")], DAY, ["Q", "Good"]))

    def test_missing_result_or_few_games_pass(self):
        self.assertIsNone(n.pick(season() + [game("2026-12-27", "Good", "Z")], DAY, ["Bad", "Good"]))
        self.assertIsNone(n.pick(season()[2:], DAY, ["Bad", "Good"]))

    def test_feed(self):
        head = "extra," + ",".join(n.FIELDS)
        rows = n.read_feed([head,
            '"a,b",2026-12-01,TRUE,true,STATUS_FINAL,1,2,H,A,70,65.0',
            "x,2026-12-02,false,false,STATUS_POSTPONED,1,2,H,A,0,0",
            "x,2026-12-03,false,false,STATUS_SCHEDULED,1,2,H,A,,"])
        self.assertEqual(rows[0], dict(day="2026-12-01", neutral=True, ids=["2", "1"],
                                       names=["A", "H"], score=[65, 70]))
        self.assertEqual((len(rows), rows[1]["score"]), (2, None))


class Delivery(unittest.IsolatedAsyncioTestCase):
    async def test_posts_one_unit_once(self):
        start = int(time.time()) + 3600 - 5
        g = dict(slug="cbb-bad-good", start=start, teams=["Bad", "Good"])
        day = n.eastern(start).isoformat()
        rows = [dict(r, day=day) if r["day"] == DAY else r for r in season()]
        rows = [dict(r, day="2020" + r["day"][4:]) if r["score"] else r for r in rows]
        ticket = dict(venue="Polymarket", condition="c", token="t", ask=0.7, ask_size=9, fee=0, all_in=0.7)
        bot = Mock()
        bot.get_channel.return_value.send = send = AsyncMock(return_value=Mock(id=3))
        with (tempfile.TemporaryDirectory() as folder, patch.object(n, "upcoming", lambda: {g["slug"]: g}),
              patch.object(n, "download", lambda d: rows), patch.object(n.exchange, "poly_event", Mock()),
              patch.object(n.exchange, "poly_board", Mock()),
              patch.object(n.exchange, "poly_ticket", Mock(return_value=ticket)) as quote):
            svc = n.NCAABTrends(folder, 5)
            await svc.tick(bot)
            await svc.tick(bot)
            send.assert_awaited_once()
            row = svc.sent[g["slug"]]
            self.assertEqual((row["team"], row["units"], row["channel_id"]), ("Good", 1, 5))
            self.assertIn("1u", send.await_args.kwargs["embed"].title)
            quote.return_value = dict(ticket, all_in=0.95)
            self.assertIsNone(svc.quote(g, dict(side=1)))


if __name__ == "__main__":
    unittest.main()
