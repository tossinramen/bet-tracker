"""Run python -m unittest scripts.test_daily_record from the bot directory."""

import datetime as dt
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from signals import daily_record as d, nba_signals

DAY = dt.date(2026, 12, 27)


def at(day, hour):
    return int(dt.datetime(2026, 12, day, hour, tzinfo=d.ET).timestamp())


class DailyRecord(unittest.TestCase):
    def picks(self, ledgers):
        with tempfile.TemporaryDirectory() as folder:
            for name, rows in ledgers.items():
                Path(folder, name).write_text(json.dumps(dict(enumerate(rows))))
            return d.load(folder)

    def test_groups_days_and_skips(self):
        row = lambda day, hour, units=1, **k: dict(start=at(day, hour), units=units, **k)
        picks = self.picks({
            "nba_alerts.json": [
                row(23, 20, profit=5),  # before tracking began
                row(27, 20, profit=0.5, kind="ML"),
                row(27, 20, 0.25, profit=-0.25, kind="PROP"),
                row(27, 20, 0, status="pass", kind="ML"),
            ],
            "nba_ats_alerts.json": [row(26, 20, profit=-1)],
            "nfl_alerts.json": [row(27, 13, 2, profit=-2)],
            "nfl_ats_alerts.json": [row(27, 13, profit=0.9)],
            "ncaab_alerts.json": [row(28, 1, 2)],  # after midnight, unsettled
        })
        self.assertEqual(sorted(picks, key=str), sorted([
            ("NBA ML", DAY, 1, 0.5), ("NBA props", DAY, 0.25, -0.25),
            ("NBA ATS", dt.date(2026, 12, 26), 1, -1),
            ("NFL ML", DAY, 2, -2), ("NFL ATS", DAY, 1, 0.9), ("NCAAB", DAY, 2, None),
        ], key=str))
        card = d.embed(picks + [("NHL", dt.date(2026, 12, 28), 1, 9)], DAY)
        today, total = (f.value for f in card.fields)
        self.assertRegex(today, r"NBA ML +1-0 +\+0\.50u +\+50%")
        self.assertRegex(today, r"NBA ATS +0-0")
        self.assertRegex(total, r"NBA ML +1-0 +\+0\.50u +\+50%")
        self.assertRegex(total, r"NBA ATS +0-1 +-1\.00u +-100%")
        self.assertRegex(total, r"NFL ML +0-1 +-2\.00u +-100%")
        self.assertRegex(total, r"NFL ATS +1-0 +\+0\.90u +\+90%")
        self.assertRegex(total, r"Total +2-3 +-1\.85u +-35%")
        self.assertRegex(total, r"NHL +0-0")
        self.assertIn("1 pick not settled", card.footer.text)

    def test_void_is_not_a_result(self):
        self.assertRegex(d.line("NFL ML", [("NFL ML", DAY, 1, 0.0)]), r"NFL ML +0-0")

    def test_no_picks(self):
        self.assertIn("Total", d.embed([], DAY).fields[0].value)


class Channels(unittest.IsolatedAsyncioTestCase):
    async def test_props_split_and_old_picks_graded_where_posted(self):
        with tempfile.TemporaryDirectory() as folder:
            svc = nba_signals.NBAAlerts(folder, 1, None, None, None, None, 2)
            svc.sent, bot = {}, Mock()
            channel = bot.get_channel.return_value
            channel.send = AsyncMock(return_value=Mock(id=5))
            game = dict(start=int(time.time()) + 900, condition="c", slug="nba-a-b-2026-12-28")
            prop = dict(kind="PROP", units=0.25, label="x", all_in=0.5, ask=0.5, rank=1,
                        model=0.6, ev=0.1, ticker="t")
            await svc.publish(bot, game, "p", prop, time.time() + 60)
            bot.get_channel.assert_called_with(2)
            self.assertEqual(svc.sent["p"]["channel_id"], 2)
            svc.sent = {"m": dict(status="graded", start=0, kind="ML", profit=1.0,
                                  label="y", message_id=9, channel_id=77)}
            channel.get_partial_message.return_value.reply = AsyncMock()
            await svc.grade(bot)
            bot.get_channel.assert_called_with(77)
            self.assertEqual(svc.sent["m"]["status"], "done")


if __name__ == "__main__":
    unittest.main()
