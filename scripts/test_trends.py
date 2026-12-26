"""Small, offline checks for the situational trend research."""

import unittest

import numpy as np
import pandas as pd

from scripts.trends.games import lagged, paired, other
from scripts.trends.markets import picks, grade
from scripts.trends.run import combined, intervals
from scripts.trends.search import leaders, bits, match, one_side


class TrendTests(unittest.TestCase):
    def games(self):
        return paired(
            pd.DataFrame(
                dict(
                    day=["2025-09-03", "2025-09-10", "2026-09-03"],
                    season=[2025, 2025, 2026],
                    game_id=[1, 2, 3],
                    home_team=["A", "B", "A"],
                    away_team=["B", "A", "B"],
                    home_score=[24, 14, 17],
                    away_score=[17, 14, 10],
                    home_moneyline=[-150, -110, -140],
                    away_moneyline=[130, -110, 120],
                )
            )
        )

    def test_lags_and_reset(self):
        d = self.games()
        d["epa"] = [2, -4, 10, -10, 5, -5]
        d["drops"] = 20
        x = lagged(d)
        self.assertEqual(x.prev_score[2], 24)
        self.assertEqual(x.prev_allowed[2], 17)
        self.assertEqual(x.avg_win[2], 1)
        self.assertEqual(x.pass_rate[2], -0.2)
        self.assertEqual(x.pass_allowed[2], 0.1)
        self.assertEqual(x.rest[2], 7)
        self.assertTrue(
            x.loc[4:, ["prev_win", "avg_win", "pass_allowed", "rest", "pass_rate"]]
            .isna()
            .all()
            .all()
        )
        self.assertTrue(other(other(x)).equals(x))

    def test_price_sign_and_push(self):
        d = self.games()
        d["ats"] = 1 + 100 / 110
        d["cover"] = d.margin + (1 - 2 * d.home) * 7
        self.assertEqual(grade(d, "ats").net[1], 0)
        self.assertAlmostEqual(grade(d, "ats").net[2], 100 / 110)
        self.assertAlmostEqual(grade(d, "ml").net[1], 2 / 3)
        self.assertEqual(grade(d, "ml").net[2], 0)
        self.assertEqual(grade(d, "ml").net[0], -1)
        d.loc[0, "ml"] = np.nan
        self.assertEqual(len(picks(d, "ml")), 5)

    def test_support_and_conflicts(self):
        flags = {
            "road": pd.Series([1, 0, 1, 0, 1, 0], dtype=bool),
            "other": pd.Series([1, 1, 0, 1, 1, 0], dtype=bool),
        }
        for name in flags:
            mask = flags[name]
            self.assertEqual(
                one_side(bits(mask), bits([1, 0] * 3)), bits(match(flags, [name]))
            )
        g = pd.DataFrame(dict(eligible=[True] * 6, stress=[1, -1, -1, 1, 1, -1]))
        train = np.array([True] * 4 + [False] * 2)
        first, _ = leaders(flags, train, g, 1)
        g.loc[4:, "stress"] = [-12, 100]
        second, _ = leaders(flags, train, g, 1)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 2)

    def test_order_and_week_pairing(self):
        d = self.games()
        bot = picks(d, "ml", d.home == 1)
        bot["minute"] = [60, 20, 20]
        extra = picks(d, "ml", (d.home == 0) & (d.game_id <= 2))
        extra["minute"] = 60
        result = combined(bot, extra)
        self.assertEqual(list(result.team), ["A", "A", "A"])
        self.assertEqual(list(result.minute), [60, 60, 20])
        stats = intervals(d.day, result, result)
        self.assertEqual(stats["adj_delta_low"], 0)
        self.assertEqual(stats["delta_high"], 0)
        extra["minute"] = 20
        self.assertEqual(list(combined(bot, extra).team), ["A", "B", "A"])

    def test_defense_threshold(self):
        # 27 goals in ten games must never qualify for strictly below 2.7.
        d = self.games().iloc[:2]
        rows = pd.concat([d] * 11, ignore_index=True)
        rows["game_id"] = np.repeat(np.arange(11), 2)
        rows["day"] = pd.date_range("2025-10-01", periods=11).repeat(2)
        rows["score"] = [3, 4] * 9 + [0, 5, 2, 1]
        rows["margin"] = rows.score - other(rows.score)
        self.assertEqual(lagged(rows).allowed.iloc[-1], 2.7)


if __name__ == "__main__":
    unittest.main()
