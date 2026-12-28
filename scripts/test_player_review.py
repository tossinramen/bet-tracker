"""Offline checks for the December NFL paper updates and player screens."""

from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

import numpy as np
import pandas as pd

from signals import trend_data
from signals.trend_rules import Form, nfl_pick, nfl_review_votes
from scripts.trends.player_data import lag
from scripts.trends.player_review import holm, rank


class ReviewTests(TestCase):
    def test_prescott_requires_dallas_favored_and_nondivision(self):
        dallas = Form(False, listed_prescott=True, postseason=True)
        opp = Form(True, avg_win=0.501, postseason=True)
        self.assertEqual(nfl_pick([dallas, opp], 19, False, [False, True], -3)[0], 1)
        self.assertEqual(nfl_pick([opp, dallas], 19, False, [True, False], 3)[0], 0)
        for line, division in [(0, False), (3, False), (-3, True)]:
            self.assertIsNone(
                nfl_pick([dallas, opp], 19, division, [False, True], line)
            )
        self.assertIsNone(
            nfl_pick(
                [replace(dallas, listed_prescott=False), opp],
                19,
                False,
                [False, True],
                -3,
            )
        )

    def test_rebound_after_one_week_only(self):
        a = Form(True, regular=True, prev_week=8, prev_margin=-17, prev_handicap=-3.5)
        b = Form(False, regular=True)

        def active(team):
            return any(nfl_review_votes(team, b, 9, False, 2).values())

        self.assertTrue(active(a))
        for change in [
            dict(prev_week=7),
            dict(prev_margin=-16),
            dict(prev_handicap=-3),
            dict(regular=False),
        ]:
            self.assertFalse(active(replace(a, **change)))

    def test_rest_rules(self):
        home = Form(True, regular=True, avg_win=0.61, rest=7)
        away = Form(False, regular=True, last4=1, rest=6, road_after_road_monday=True)

        def count(h, a, dog=True):
            return sum(nfl_review_votes(h, a, 12, False, opp_dog=dog).values())

        self.assertEqual(count(home, away), 2)
        self.assertEqual(count(home, away, False), 1)
        self.assertEqual(count(replace(home, avg_win=0.60), away), 1)
        self.assertEqual(count(home, replace(away, rest=7)), 0)
        self.assertEqual(
            count(home, replace(away, last4=2, road_after_road_monday=False)), 0
        )

    def test_schedule_lags_and_line_sign(self):
        games = [
            dict(
                game_id=str(i),
                home_team="DET",
                away_team="DAL",
                gameday=f"2026-12-{day:02}",
                home_score="21",
                away_score=str(points),
                week=str(i),
                spread_line="-4",
                location="Home",
                weekday="Monday",
            )
            for i, (day, points) in enumerate(
                [(1, 21), (8, 28), (14, 10), (21, 3)], start=1
            )
        ]
        games.append(
            dict(
                game_id="now",
                home_team="DET",
                away_team="DAL",
                gameday="2026-12-27",
                game_type="REG",
                week="5",
                away_qb_name="Dak Prescott",
                div_game="0",
                location="Home",
            )
        )
        stats = {
            (g["game_id"], team): dict(
                passing_yards=200, passing_interceptions=0, fumbles_lost_total=0
            )
            for g in games[:-1]
            for team in ("DET", "DAL")
        }
        plays = {k: (1, 25) for k in stats}
        with patch.object(trend_data, "_nfl_data", return_value=(games, stats, plays)):
            start = trend_data.dt.datetime(
                2026, 12, 27, 13, tzinfo=trend_data.ET
            ).timestamp()
            (a, b), _, _ = trend_data.nfl_match(start, ["DAL", "DET"])
            self.assertEqual(
                (a.prev_handicap, b.prev_handicap, a.rest, a.last4, a.prev_week),
                (-4, 4, 6, 1, 4),
            )
            self.assertTrue(a.road_after_road_monday and a.listed_prescott)
            self.assertFalse(b.road_after_road_monday or b.listed_prescott)
            games[-1]["location"] = "Neutral"
            del games[-1]["away_qb_name"]
            a = trend_data.nfl_match(start, ["DAL", "DET"])[0][0]
            self.assertFalse(a.road_after_road_monday or a.listed_prescott)

    def test_player_history_and_holm(self):
        d = pd.DataFrame(
            dict(
                player_id=[1] * 5,
                day=pd.date_range("2025-01-01", periods=5),
                shots=[10, 11, 12, 13, 99],
            )
        )
        result = lag(d, ["player_id"], ["shots"])
        self.assertTrue(result.shots4.iloc[:4].isna().all())
        self.assertEqual(result.shots4.iloc[4], 46)
        np.testing.assert_allclose(holm([0.08, 0.01, 0.02]), [0.08, 0.03, 0.04])

    def test_ranking_uses_earlier_games_only(self):
        d = pd.DataFrame(
            dict(
                season=np.repeat([2021, 2022, 2024], 200),
                day="2024-01-01",
                margin=[1, -1] * 300,
                ml=[1.91] * 600,
            )
        )
        with patch(
            "scripts.trends.player_review.candidates",
            return_value=[("Profile", "test", pd.Series([True, False] * 300))],
        ):
            before = rank(d, "NHL", "ml")[0]
            d.loc[d.season == 2024, "margin"] *= -1
            after = rank(d, "NHL", "ml")[0]
        self.assertTrue(before["selected"] and after["selected"])
        self.assertEqual(before["score"], after["score"])
