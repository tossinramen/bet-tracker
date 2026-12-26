import unittest

import numpy as np

from scripts.market_research.bid_compare import sells
from scripts.market_research.bids import last, low_sell

# time, outcome, taker bought?, price, shares
TAPE = np.array([
    [100, 0, 0, 0.48, 10],  # before the order is live
    [200, 0, 1, 0.52, 10],  # a taker buying our side lifts an ask and cannot fill a bid
    [300, 0, 0, 0.50, 20],  # a taker selling our side at 50c
    [400, 1, 1, 0.51, 40],  # buying the other side at 51c is selling ours at 49c
    [500, 1, 0, 0.45, 10],  # selling the other side cannot fill our bid
], float)


class BidFills(unittest.TestCase):
    def test_only_later_sells_fill(self):
        self.assertAlmostEqual(low_sell(TAPE, 0, 150), 0.49)
        self.assertAlmostEqual(low_sell(TAPE, 0, 50), 0.48)
        self.assertTrue(np.isnan(low_sell(TAPE, 0, 450)))

    def test_other_side(self):
        # Selling side 1 at 45c, or buying side 0 at 52c, both hit bids on side 1.
        self.assertAlmostEqual(low_sell(TAPE, 1, 150), 0.45)

    def test_volume_at_bid(self):
        self.assertAlmostEqual(sells(TAPE, 0, 150, 0.50), 60 * 0.50)
        self.assertAlmostEqual(sells(TAPE, 0, 150, 0.49), 40 * 0.49)

    def test_last_price_is_oriented(self):
        self.assertAlmostEqual(last(TAPE, 0, 0), 0.55)
        self.assertAlmostEqual(last(TAPE, 1, 0), 0.45)


if __name__ == "__main__":
    unittest.main()
