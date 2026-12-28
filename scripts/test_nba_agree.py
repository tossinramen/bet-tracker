"""NBA price move against spread trend: agree, conflict and unknown. No network or posts."""

import json
import tempfile
import unittest
from contextlib import ExitStack
from unittest.mock import AsyncMock, Mock, patch

from scripts.test_nba_signals import GAME, START, trades
from signals import book_trends as book
from signals import moneyline, nba_agree, nba_signals
from signals.nba_trends import NBAForm

SLUG = GAME["slug"]
KEY = "ml:" + SLUG
# The price move backs the Sixers (first team) at 2u. Fewer points allowed decides the trend.
SIXERS, LAKERS = [NBAForm(105), NBAForm(110)], [NBAForm(110), NBAForm(105)]


class Agreement(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.folder = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.board = dict(source="Polymarket", ml=[0.5, 0.5], spreads=[1, -1], total=215)
        price = dict(venue="Polymarket", condition="s", ask=0.5, fee=0.05, all_in=0.5125)
        on = self.stack.enter_context
        self.clock = Mock(time=Mock(return_value=START - 1199))
        for module in (moneyline, nba_signals, nba_agree):
            on(patch.object(module, "time", self.clock))
        on(patch.object(book, "listed", return_value={SLUG: GAME}))
        on(patch.object(book.NBAResults, "sync"))
        on(patch.object(book.NBAResults, "record_line"))
        self.form = on(patch.object(book.NBAResults, "match", return_value=SIXERS))
        self.read = on(patch.object(book.exchange, "board", return_value=self.board))
        on(patch.object(book.exchange, "ticket", return_value=price))
        self.trades = on(
            patch.object(nba_signals, "trade_history", side_effect=lambda g: trades())
        )
        self.ask = dict(price=".54", size="50")
        on(patch.object(nba_signals, "get", return_value=dict(market="c", asks=[self.ask])))
        self.bot = Mock()
        self.send = self.bot.get_channel.return_value.send = AsyncMock(
            return_value=Mock(id=1)
        )
        self.make()

    def make(self):
        self.ml = nba_signals.NBAAlerts(
            self.folder, 1, lambda: {}, None, str.lower, lambda: []
        )
        self.ml.games, self.ml.refresh_at = {SLUG: GAME}, START
        self.ats = book.BookTrends(self.folder, 2, "nba")
        self.ats.games, self.ats.refresh_at = {SLUG: dict(GAME, league="nba", codes=["PHI", "LAL"])}, START
        self.ml.partner, self.ats.partner = self.ats, self.ml

    async def both(self, flip=False):
        for t in (self.ats, self.ml) if flip else (self.ml, self.ats):
            await t.tick(self.bot)

    def titles(self):
        return sorted(c.kwargs["embed"].title for c in self.send.await_args_list)

    async def test_agree_raises_only_the_moneyline_in_either_order(self):
        for flip in (False, True):
            self.send.reset_mock()
            for f in (self.ml.file, self.ats.file):
                f.unlink(missing_ok=True)
            self.make()
            await self.both(flip)
            await self.both(flip)
            self.assertEqual(
                self.titles(), ["3u · Sixers ML", "NBA ATS paper · Sixers +1 · 1u"]
            )
            text = "".join(c.kwargs["embed"].description for c in self.send.await_args_list)
            self.assertIn("raised from 2u to 3u", text)
            self.assertIn("Price move agrees", text)
            self.assertEqual(self.ml.sent[KEY]["units"], 3)
            self.assertEqual(self.ats.sent[SLUG]["units"], 1)

    async def test_conflict_posts_neither_and_survives_restart(self):
        self.form.return_value = LAKERS
        for flip in (False, True):
            await self.both(flip)
            self.make()
        await self.both()
        self.send.assert_not_awaited()
        a = json.loads(self.ml.file.read_text(encoding="utf8"))[KEY]
        b = json.loads(self.ats.file.read_text(encoding="utf8"))[SLUG]
        self.assertEqual((a["team"], a["units"], a["skipped_units"], a["status"]), ("Sixers", 0, 2, "skipped"))
        self.assertEqual((b["team"], b["units"], b["skipped_units"], b["status"]), ("Lakers", 0, 1, "skipped"))
        # Grading leaves both alone.
        self.clock.time.return_value = START + 20000
        await self.both()
        self.send.assert_not_awaited()

    async def test_conflict_counts_even_if_the_moneyline_price_is_gone(self):
        self.form.return_value = LAKERS
        self.ask["price"] = ".70"
        await self.both()
        self.send.assert_not_awaited()

    async def test_one_side_alone_is_unchanged(self):
        self.board["total"] = 230
        await self.both()
        self.assertEqual(self.titles(), ["2u · Sixers ML"])
        self.send.reset_mock()
        for f in (self.ml.file, self.ats.file):
            f.unlink(missing_ok=True)
        self.board["total"] = 215
        self.trades.side_effect = lambda g: trades()[:10]
        self.make()
        await self.both()
        self.assertEqual(self.titles(), ["NBA ATS paper · Sixers +1 · 1u"])

    async def test_unreadable_side_waits_then_posts_normal_size(self):
        self.read.return_value = None
        await self.both()
        self.send.assert_not_awaited()
        self.clock.time.return_value = START - 1200 + nba_agree.WAIT + 1
        await self.both()
        self.assertEqual(self.titles(), ["2u · Sixers ML"])

    async def test_no_partner(self):
        self.ml.partner = None
        await self.ml.tick(self.bot)
        self.assertEqual(self.titles(), ["2u · Sixers ML"])


if __name__ == "__main__":
    unittest.main()
