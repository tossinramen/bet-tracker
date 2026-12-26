"""NBA spread rules and T−20 quote handling. No network, orders or Discord posts."""

import datetime as dt
import json
import math
import unittest
from unittest.mock import patch
import requests
from signals import book_trends as book, trend_data
from signals.nba_trends import NBAForm, Prior, choose, form, votes

DAY = dt.date(2026, 12, 18)


class NBAPaper(unittest.TestCase):
    def test_five_game_window_and_missing_line(self):
        games = [
            Prior(DAY - dt.timedelta(days=i), 110, 105, -1, 17) for i in range(5, 0, -1)
        ]
        t = form(games, DAY)
        self.assertEqual(
            (t.cover5, t.allowed5, t.rest, t.last4, t.prev_tov), (4, 105, 1, 4, 17)
        )
        self.assertTrue(math.isnan(form(games[1:], DAY).cover5))
        self.assertTrue(
            math.isnan(
                form(
                    [Prior(DAY - dt.timedelta(days=6), 99, 90)] + games[1:], DAY
                ).cover5
            )
        )
        self.assertTrue(math.isnan(form([], DAY).win))

    def test_single_stake_many_votes_and_missing_total(self):
        t = NBAForm(allowed=105, win=0.7, margin=5, cover5=4, prev_tov=17, rest=2)
        o = NBAForm(allowed=110, win=0.35, margin=0, prev_cover=-1, rest=3)
        row = book.ticket(
            {"league": "nba", "teams": ["A", "B"]},
            [t, o],
            ("Book", [-150, 130], [-3, 3], [-105, -115], None),
        )
        self.assertEqual(row["rules"], ["record", "favorite", "rest", "defense"])
        self.assertEqual((row["side"], row["units"], row["against"]), (0, 1, 0))
        json.dumps(row, allow_nan=False)

    def test_both_sides_and_tie_abstain(self):
        same = NBAForm(win=0.4, last4=3, prev_margin=-1)
        self.assertEqual(votes([same, same], 222, [2, 2], [-2, 2]), [[], []])
        self.assertIsNone(choose([["record"], ["defense"]]))
        self.assertEqual(choose([["defense"], ["road", "close"]]), 1)
        self.assertIsNone(choose([[], []]))

    def test_road_and_close_boundaries(self):
        a = NBAForm(last2=0, rest=2)
        b = NBAForm(win=0.51, prev_margin=3, prev_cover=-0.5, rest=2)
        self.assertEqual(votes([a, b], 230, [2, 2], [1, -1]), [["road", "close"], []])
        self.assertEqual(votes([b, a], 230, [2, 2], [1, -1]), [[], ["close"]])
        self.assertEqual(votes([a, b], 229.5, [2, 2], [1, -1]), [["close"], []])
        push = NBAForm(win=0.51, prev_margin=3, prev_cover=0, rest=2)
        self.assertEqual(votes([a, push], 230, [2, 2], [1, -1]), [[], []])

    def test_summary_uses_team_total_and_signed_close(self):
        data = {
            "header": {"id": "100"},
            "pickcenter": [
                {"provider": {"name": "Live"}, "spread": 5},
                {
                    "provider": {"name": "DraftKings"},
                    "spread": 4,
                    "pointSpread": {
                        "home": {"close": {"line": "-3"}},
                        "away": {"close": {"line": "+3"}},
                    },
                },
            ],
            "boxscore": {
                "teams": [
                    {
                        "team": {"id": "20"},
                        "homeAway": "home",
                        "statistics": [
                            {"name": "turnovers", "displayValue": "16"},
                            {"name": "totalTurnovers", "displayValue": "17"},
                        ],
                    }
                ]
            },
        }
        with patch.object(trend_data, "get", return_value=data):
            self.assertEqual(
                trend_data._nba_summary.__wrapped__("100"), {"20": (-3, 17)}
            )
        self.assertEqual(
            trend_data._prior_lines([{"provider": {"name": "Book"}, "spread": 4}]),
            {"home": 4, "away": -4},
        )

    def test_missing_summaries_preserve_score_rules(self):
        histories = {"1": {"10": Prior(DAY - dt.timedelta(days=2), 110, 100)}}
        with patch.object(
            trend_data, "_nba_summary", side_effect=requests.Timeout
        ), self.assertLogs("signals.trend_data", level="WARNING"):
            trend_data._supplement(histories, {"10"})
        t = form(list(histories["1"].values()), DAY)
        self.assertTrue(math.isnan(t.prev_cover))
        self.assertEqual(
            votes([t, NBAForm(110)], 220, [2, 2], [1, -1]), [["nba_defense_220_v1"], []]
        )

    def test_turnover_comparison_and_handicap_limit(self):
        t = NBAForm(allowed5=109.9, turnovers=12)
        b = NBAForm(prev_cover=1, turnovers=13)
        self.assertEqual(votes([t, b], 225, [2, 2], [3, -3]), [["turnovers"], []])
        self.assertEqual(votes([t, b], 225, [2, 2], [3.5, -3.5]), [[], []])
        self.assertEqual(
            votes([t, NBAForm(prev_cover=1)], 225, [2, 2], [3, -3]), [[], []]
        )
