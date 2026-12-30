import asyncio
import datetime as dt
import json
import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock
from zoneinfo import ZoneInfo

import discord

from signals.nba_results import NBAResults

SOURCE = (Path(__file__).resolve().parents[1] / "main.py").read_text(encoding="utf8")
START = 1798588800


class Loops:
    @staticmethod
    def loop(**_):
        return lambda fn: fn


def load(folder, now, status, picks):
    block = SOURCE.split("NBA Top 20 sims\n")[2 if SOURCE.count("NBA Top 20 sims\n") > 1 else 1]
    block = block.split("NBA Top 5 tracker\n")[0].rsplit("\n", 1)[0]

    class Clock(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(now, tz)

    module = Mock(wraps=dt, datetime=Clock, date=dt.date, timedelta=dt.timedelta, timezone=dt.timezone)
    data = dict(season=2026, games={
        "nba-chi-atl-2026-12-29": dict(a="CHI", b="ATL", start=START, score=None),
        "nba-mia-dal-2026-12-29": dict(a="MIA", b="DAL", start=START + 3600, score=None),
        "nba-lal-bos-2026-12-30": dict(a="LAL", b="BOS", start=START + 86400, score=None),
    })
    Path(folder, "nba_results.json").write_text(json.dumps(data))
    channel = Mock(send=AsyncMock(return_value=Mock(id=7)))
    edit = channel.get_partial_message.return_value.edit = AsyncMock()
    env = dict(
        asyncio=asyncio, datetime=module, json=json, os=os, discord=discord, tasks=Loops, log=logging.getLogger("t"),
        NBA_TZ=ZoneInfo("America/New_York"), NBA_UPDATE_CHECK_MINUTES=5, NBA_PREGAME_MINUTES=60,
        NBA_TOP20_CHANNEL_ID=1, NBA_TOP20_FILE=str(Path(folder, "top.json")), NBA_TOP_SHOWN=5,
        NBA_TOP20_REMOVE={"out", "doubtful", "suspended"}, NBA_TOP20_WARN={"questionable", "day-to-day"},
        bot=Mock(get_channel=Mock(return_value=channel)),
        book_trends=[Mock(league="nba", results=NBAResults(folder))],
        fetch_prop_injuries=lambda norm: dict(status=status, teams={"CHI"}),
        nba_top5_history=lambda *a: [],
    )
    exec(block, env)
    env["fetch_nba_top20_log"] = lambda: {"days": {"2026-12-29": {"picks": picks}}}
    return env, channel, edit


def player(i, gid="2026-12-29_CHI_ATL"):
    return dict(pid=str(i), n=f"Player {i}", t=gid[11:14], gid=gid, cat="reb", side="under", line=5.5, o=-110, p=0.6)


class Top20Test(unittest.TestCase):
    def run_at(self, folder, now, status, picks):
        env, channel, edit = load(folder, now, status, picks)
        asyncio.run(env["nba_top20_loop"]())
        return channel, edit

    def test_posts_then_replaces_injured_players_without_espn(self):
        picks = [player(i) for i in range(1, 8)]
        with tempfile.TemporaryDirectory() as folder:
            channel, _ = self.run_at(folder, START - 7200, {}, picks)
            channel.send.assert_not_awaited()
            channel, _ = self.run_at(folder, START - 3000, {}, picks)
            self.assertIn("Player 5", channel.send.await_args.kwargs["embed"].description)
            channel, edit = self.run_at(
                folder, START - 2000, {"player 1": "suspended", "player 2": "questionable"}, picks)
            channel.send.assert_awaited_once()
            text = channel.send.await_args.args[0]
            self.assertIn("**Player 1**", text)
            self.assertIn("**Player 6**", text)
            self.assertIn("Questionable", text)
            edit.assert_awaited_once()

    def test_late_list_drops_started_games(self):
        picks = [player(1), player(2, "2026-12-29_MIA_DAL")]
        with tempfile.TemporaryDirectory() as folder:
            channel, _ = self.run_at(folder, START + 60, {}, picks)
            text = channel.send.await_args.kwargs["embed"].description
            self.assertNotIn("Player 1", text)
            self.assertIn("Player 2", text)


if __name__ == "__main__":
    unittest.main()
