"""Offline checks for the paper rules that use players and NHL rest."""

import datetime as dt
import gzip
from dataclasses import replace
import unittest
from unittest.mock import patch

from signals import book_trends, nfl_signals, trend_data
from signals.trend_rules import Form, nfl_pick, nhl_pick


class PlayerSignals(unittest.TestCase):
    def test_qb_stats_use_first_dropback_prior_starts_and_never_relief(self):
        header = "game_id,posteam,play_type,qb_dropback,qb_spike,epa,passer_player_id,rusher_player_id,qb_epa,sack"
        data = [
            header,
            "g,A,run,1,0,-1,NA,starter,-1,0",
            "g,A,pass,1,0,-2,starter,NA,-2,1",
            "g,A,pass,1,0,8,backup,NA,8,0",
            "g,A,pass,1,1,0,starter,NA,0,0",
        ]
        games = [
            dict(
                game_id="g",
                away_team="A",
                home_team="B",
                game_type="REG",
                gameday="2026-10-02",
            )
        ]
        totals = trend_data._passing(
            gzip.compress("\n".join(data).encode()), games, {"starter", "backup"}
        )
        self.assertEqual(totals["g", "A"], [5, 3])
        self.assertEqual(games[0]["_starts"], [["starter", 1, -3, 2]])
        games.append(dict(gameday="2026-10-09", _starts=[["starter", 8, 60, 30]]))
        previous = [dict(gameday="2025-12-01", _starts=[["starter", 2, -1, 26]])] * 3
        with patch.object(trend_data, "_prior_season", return_value=previous):
            self.assertEqual(
                trend_data._qb_form("starter", games, dt.date(2026, 10, 9)),
                (1, -6 / 80),
            )
            self.assertNotEqual(
                trend_data._qb_form("backup", games, dt.date(2026, 10, 9))[0], 1
            )

    def test_nfl_player_spread(self):
        a = Form(False, games=4, regular=True, qb_sacks=4)
        b = Form(True, games=4, regular=True, avg_win=0.6)

        def pick(first, second, div=False):
            return nfl_pick([first, second], 10, div, [False, True], -4)

        self.assertEqual(pick(a, b)[0], 0)
        self.assertIsNone(pick(a, b, True))
        self.assertIsNone(pick(a, replace(b, avg_win=0.5)))
        self.assertIsNone(pick(replace(a, regular=False), b))
        self.assertIsNone(pick(replace(a, games=3), b))
        self.assertIsNone(pick(replace(a, qb_sacks=3), b))

    def test_nfl_moneyline_votes_in_alert(self):
        a = Form(False, games=6, regular=True, last2=2)
        b = Form(True, games=7, regular=True, qb_epa4=-0.001, avg_win=0.6)
        g = dict(
            slug="nfl-buf-det-2026-11-15",
            start=1,
            fee=0.05,
            condition="abc",
            teams=["Bills", "Lions"],
            tokens=["1", "2"],
        )
        with patch.object(nfl_signals, "nfl_match", return_value=([a, b], 10, False)):
            row = nfl_signals.trend_signal(g, (0.5, 0.45, 10))
            self.assertEqual((row["team"], len(row["reasons"])), ("Bills", 1))
            self.assertIsNone(nfl_signals.trend_signal(g, (0.5, 0.24, 10)))
        self.assertIsNone(
            nfl_pick(
                [replace(a, qb_epa4=-1), replace(b, last2=2)],
                10,
                False,
                [False, True],
                prices=[0.8, 0.2],
            )
        )

    def test_nhl_away_pick_and_conflicting_votes(self):
        a = Form(False, games=5, last4=0)
        h = Form(True, games=4, last4=2, rest=1)
        g = dict(league="nhl", teams=["Senators", "Lightning"])
        board = dict(ml=[0.42, 0.58], spreads=None)
        row = book_trends.ticket(g, [a, h], board)
        self.assertEqual((row["side"], row["team"], row["units"]), (0, "Senators", 1))
        self.assertIsNone(nhl_pick([replace(a, rest=1), h], board["ml"]))
        self.assertIsNone(nhl_pick([a, replace(h, rest=2)], board["ml"]))
        self.assertIsNone(nhl_pick([a, h], [0.20, 0.8]))
        pick = nhl_pick([a, h], [0.55, 0.45])
        self.assertEqual((pick[0], len(pick[1])), (0, 2))
