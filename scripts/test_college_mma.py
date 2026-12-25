"""Offline checks for the MMA and college basketball replay."""

import unittest

from scripts import backtest_college_mma as study


def event():
    return dict(
        slug="ufc-a-b-2026-07-11",
        day="2026-07-11",
        start=1783803600,
        teams=["A", "B"],
        shots={
            "60": [0.50, 0.45, 1500, 500, 300, 25, None, 0.56],
            "30": [0.50, 0.45, 1500, 500, 300, 25, None, 0.56],
            "20": [0.50, 0.53, 1800, 500, 45, 40, None, None],
            "nba": [0.50, 0.54, 2000, 500, 45, 40, None, None],
        },
        kalshi={"20": [0.5, 0.54, 50], "60": [0.5, 0.46, 50]},
        winner=1,
        last=[1783803580, 0.47],
    )


class Decisions(unittest.TestCase):
    def test_college_two_venue_timing(self):
        groups = study.load()
        for later, count, net, by_tip in [
            (False, 68, 30.91, 51),
            (True, 27, 24.75, 17),
        ]:
            picks = study.replay(groups["cbb", later], "NHL")
            early = [p for p in picks if p["minutes"] == 60]
            self.assertEqual(len(early), count)
            self.assertAlmostEqual(study.summary(early)["net"], net, places=2)
            times = [p["first_buy_by_tip_seconds"] for p in early]
            self.assertEqual(sum(t is not None for t in times), by_tip)
            for pick, t in zip(early, times):
                self.assertEqual(pick["buy_at_cap"], t is not None and t <= 180)
                if t is not None:
                    self.assertTrue(0 < t < 3600)

    def test_exact_transfers_and_first_qualifying_check(self):
        row = event()
        self.assertEqual(study.decide(row, "NBA")[0]["team"], "A")
        nfl = study.replay([row], "NFL")[0]
        self.assertEqual((nfl["team"], nfl["units"], nfl["minutes"]), ("B", 2, 60))
        self.assertTrue(nfl["buy_at_cap"])
        self.assertEqual(study.decide(row, "NHL")[1], "60")
        del row["kalshi"]["60"]
        self.assertEqual(study.decide(row, "NHL")[1], "20")
        del row["kalshi"]
        self.assertIsNone(study.decide(row, "NHL"))

    def test_later_observations_never_change_decisions(self):
        row = event()
        rule = (30, 3, "extremes", True)
        original = study.decide(row, rule)
        row["winner"] = 0
        row["last"][1] = 0.99
        row["shots"]["30"][-1] = None
        self.assertEqual(study.decide(row, rule), original)
        pick = study.replay([row], rule)[0]
        self.assertEqual(pick["net"], -2)
        self.assertFalse(pick["buy_at_cap"])

    def test_liquidity_boundaries_and_missing_history(self):
        row = event()
        rule = (30, 3, "extremes", True)
        self.assertIsNotNone(study.decide(row, rule))
        row["shots"]["30"][4] = 301
        self.assertIsNone(study.decide(row, rule))
        row["shots"]["30"][4] = 300
        row["shots"]["30"][2] -= 1
        self.assertIsNone(study.decide(row, rule))
        self.assertIsNotNone(study.decide(row, (30, 3, "extremes", False)))
        del row["shots"]["30"]
        self.assertIsNone(study.decide(row, rule))
        self.assertIsNone(study.screen([row], 30)[0])

    def test_fixture_chronology_and_card_grouping(self):
        groups = study.load()
        for sport, sizes in {
            "ufc": (306, 327),
            "cbb": (2541, 2724),
            "cwbb": (2310, 2551),
        }.items():
            self.assertEqual(
                tuple(len(groups[sport, later]) for later in (False, True)), sizes
            )
        for (sport, later), rows in groups.items():
            cards = {}
            for row in rows:
                self.assertEqual(row["day"] >= study.SPLITS[sport], later)
                if sport == "ufc":
                    self.assertEqual(
                        cards.setdefault(row["day"], row["start"]), row["start"]
                    )
                if row["shots"]:
                    self.assertLess(row["last"][0], row["start"])
                for m, shot in row["shots"].items():
                    self.assertGreaterEqual(shot[5], 10 if m == "nba" else 15)
                    self.assertGreater(sum(shot[2:4]), 0)
                    self.assertGreaterEqual(shot[4], 0)
