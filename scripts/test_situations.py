"""Offline checks for the college and pro situational studies."""

import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from scripts.trends.situation_data import attach
from scripts.trends.situations import evaluate, football, search


class SituationTests(unittest.TestCase):
    def test_prices_require_both_ids_scores_and_opposite_lines(self):
        g = pd.DataFrame(
            dict(day=range(10), home_score=67, away_score=65, home_id=101, away_id=102)
        )
        lines = g.drop(columns=["home_id", "away_id"]).assign(
            home_action=1,
            away_action=2,
            home_line=-2,
            away_line=2,
            total=130,
            home_moneyline=-135,
            away_moneyline=115,
            home_spread_odds=-110,
            away_spread_odds=-110,
        )
        lines.loc[7, "away_score"] = 62
        lines.loc[8, "home_action"] = 3
        lines.loc[9, "away_line"] = -2
        m = attach(g, lines)
        self.assertEqual(m.home_line.count(), 7)
        self.assertTrue(m.home_line.iloc[7:].isna().all())

    def test_strict_thresholds_and_previous_week(self):
        d = pd.DataFrame(
            dict(
                season=2023,
                game_type="REG",
                qb="Dak Prescott",
                team="DAL",
                div_game=0,
                avg_win=[0.5, 0.6, 0.7, 0.7],
                home=0,
                prev_home=0,
                prev_weekday="Monday",
                rest=[6, 7, 6, 7],
                prev_gametime="20:15",
                location="Home",
                prev_location="Home",
                last4=1,
                prev_margin=-17,
                week=[4, 5, 4, 4],
                prev_week=3,
                prev_handicap=[-3, -4, -3.5, -2],
                prev_score=28,
                pass_allowed=-0.1,
                n=6,
            )
        )
        dak, road, weak, bounce, epa = [
            v.tolist() for k, _, _, v in football(d) if k == "Claim"
        ]
        self.assertEqual(dak, [True, False, True, True])
        self.assertEqual(weak, [False, False, True, False])
        self.assertEqual(road, [True, False, True, False])
        self.assertEqual(bounce, [False, False, True, False])
        self.assertTrue(all(epa))

    def test_fade_is_repriced_and_dual_qualifiers_abstain(self):
        d = pd.DataFrame(
            dict(
                day=["2026-12-01"] * 4,
                game_id=[1, 1, 2, 2],
                team=list("ABCD"),
                opp=list("BADC"),
                season=2026,
                margin=[1, -1, -1, 1],
                ml=[2.5, 1.5, 2.6, 1.45],
            )
        )
        s, t = evaluate(
            d, "NHL", [("Claim", "test", "ml", pd.Series([True, True, True, False]))]
        )
        self.assertEqual(list(t.team), ["C", "D"])
        self.assertAlmostEqual(t.net.iloc[1], 0.45)
        self.assertEqual(list(s[s.window == "All"].both), [2, 2])

    def test_unseen_results_do_not_affect_rule_choice(self):
        d = pd.DataFrame(
            dict(
                season=np.repeat([2019, 2022, 2026], 200), ats=1.91, cover=[1, -1] * 300
            )
        )
        mask = pd.Series([True, False] * 300)
        with patch(
            "scripts.trends.situations.grid",
            return_value=[("one", mask), ("two", mask.copy()), ("three", ~mask)],
        ):
            old, _ = search(d, "NFL", "ats")
            d.loc[d.season == 2026, "cover"] *= -1
            new, _ = search(d, "NFL", "ats")
        pd.testing.assert_frame_equal(old, new)
        self.assertEqual(old[old.selected].rule.tolist(), ["one"])


if __name__ == "__main__":
    unittest.main()
