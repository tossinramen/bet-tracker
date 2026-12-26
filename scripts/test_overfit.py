"""Small synthetic checks for the offline audit. No external inputs needed."""

import unittest
import numpy as np
import pandas as pd
from scripts.trends.walk_audit import portfolio, select
from scripts.trends.null_audit import draws, reference
from scripts.trends.robust_audit import bootstrap, summarize
from scripts.trends.markets import grade, picks


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.d = pd.DataFrame(
            dict(
                season=np.repeat([2023, 2024, 2025], 2),
                game_id=np.repeat(["g1", "g2", "g3"], 2),
                day=np.repeat(["2023-11-01", "2024-11-01", "2025-11-01"], 2),
                team=["A", "B", "B", "A", "A", "B"],
                opp=["B", "A", "A", "B", "B", "A"],
                ats=[2.0, 2.0, 1.9, 1.9, 2.0, 2.0],
                cover=[0.5, -0.5, 0, 0, 1, -1],
            )
        )
        self.take = np.array([True, False] * 3)

    def test_same_game_opposing_results_and_pushes(self):
        net, mean, var = draws(self.d, "ats", 100, np.random.default_rng(12))
        np.testing.assert_allclose(net[::2], -net[1::2])
        np.testing.assert_allclose(net[:, 0], grade(self.d, "ats").net)
        self.assertTrue((net[2:4] == 0).all())
        self.assertTrue((var[2:4] == 0).all())

    def test_scoring_year_cannot_choose_rules(self):
        flags = {"team": pd.Series(self.take)}
        gr = grade(self.d, "ats")
        gr.loc[2, "stress"] = 1.0

        def chosen():
            return select(
                [(1, 10, 1, ("team",))],
                flags,
                {},
                gr,
                self.d.season.to_numpy(),
                2024,
                2025,
                1,
            )

        self.assertEqual(chosen(), ([("team",)], 1))
        gr.loc[4, "stress"] = -1000
        self.assertEqual(chosen(), ([("team",)], 1))
        gr.loc[2, "stress"] = -1.0
        self.assertEqual(chosen(), ([], 0))

    def test_tie_no_stake_and_single_favored_side(self):
        self.assertFalse(portfolio([self.take, ~self.take]).any())
        np.testing.assert_array_equal(
            portfolio([self.take, ~self.take, self.take]), self.take
        )

    def test_reprice_push_and_wins(self):
        x = picks(self.d, "ats", self.take)
        row = summarize(self.d, x, "ats")
        self.assertEqual(row["net"], 2)
        self.assertEqual(row["half_worse"], 0)
        self.assertEqual(row["point_worse"], -2)
        self.assertEqual(row["ex_team"], 0)

    def test_pairing_and_simulation_tail(self):
        x = picks(self.d, "ats", self.take)
        b = bootstrap(self.d, x, x)
        self.assertTrue(
            all(b[k] == 0 for k in ("delta", "diff_lo", "diff_hi", "equal_risk"))
        )
        self.assertEqual(
            reference("tail", np.array([2, 1, 2, 0]))["fraction_at_least"], 0.5
        )
