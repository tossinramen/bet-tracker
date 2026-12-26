"""Slower orders. Fill needs a trade through the bid after the delay."""
import numpy as np
import pandas as pd
from .bids import low_sell, tapes
from .signals_test import OUT

x = pd.read_parquet(OUT / "bid_compare_picks.parquet")
x = x[x.group.str.contains("bot|trends|extras")]
T = {s: tapes(s) for s in ("nfl", "nhl", "nba")}
for wait in (60, 180, 300, 600):
    low = np.array([low_sell(T[r.sport][r.slug][1], r.side, T[r.sport][r.slug][0] - r.mins * 60 + wait) for r in x.itertuples()])
    hit = low < x.bid - 1e-6
    f = x[hit]
    net = f.units * (f.won / f.bid - 1)
    mark = f.units * (f.final / f.bid - 1)
    g = pd.DataFrame(dict(group=f.group, u=f.units, net=net, mark=mark)).groupby("group").sum()
    g["fill%"] = 100 * hit.groupby(x.group).mean()
    g["roi"], g["mark_roi"] = 100 * g.net / g.u, 100 * g["mark"] / g.u
    print(f"\nlive after {wait}s\n", g.round(1).to_string())
