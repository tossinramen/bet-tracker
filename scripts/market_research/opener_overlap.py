"""Is the NHL opener rule more than the bot's own picks? Same games, 1u flat and equal-risk comparisons."""
import numpy as np
import pandas as pd
from signals.markets import cost
from .fetch_trades import ROOT
from .signals_test import OUT, cluster


def main():
    d = pd.read_parquet(OUT / "panel.parquet")
    d = d[(d.sport == "nhl") & (d.mins == 60) & d.book_open.notna()].copy()
    m = pd.read_parquet(ROOT / "data/trends/nhl_matched.parquet")
    b = m[m.bot_units > 0].set_index(["day", "home_team"])
    alias = dict(CAL="CGY", LAS="VGK", MON="MTL", NJ="NJD", SJ="SJS", TB="TBL", UTAH="UTA")
    d["home"] = [alias.get(s.upper().split("-")[2], s.upper().split("-")[2]) for s in d.slug]
    side, net, units = [], [], []
    for r in d.itertuples():
        k = (r.day, r.home)
        z = b.loc[[k]].iloc[0] if k in b.index else None
        side.append(np.nan if z is None else 1 - (z.team != r.home))
        units.append(0 if z is None else z.bot_units)
        net.append(0 if z is None else z.bot_units * (z.win / cost(z.bot_price + 0.01, 0.05) - 1))
    d["bside"], d["bu"], d["bnet"] = side, units, net
    t = (d.p - d.book_open).abs() >= 0.03
    d["s"] = np.where(d.p > d.book_open, 0, 1)
    q = np.where(d.s == 0, d.p, 1 - d.p)
    w = np.where(d.s == 0, d.won, 1 - d.won)
    d["onet"] = w / cost(q + 0.01, 0.05) - 1
    d["edge"] = (w - q) * 100
    for y in ("both", 2025, 2026):
        z = d if y == "both" else d[d.season == y]
        k = t.loc[z.index]
        print(f"\n{y}: bot {z.bnet.sum():+.1f}u on {z.bu.sum()}u ({100*z.bnet.sum()/z.bu.sum():+.1f}%)")
        for name, mask in (("opener rule, all", k), ("  bot same side", k & (z.bside == z.s)), ("  bot other side", k & z.bside.notna() & (z.bside != z.s)),
                           ("  bot passed", k & z.bside.isna())):
            g = z[mask]
            e, se = cluster(g.edge, g.week)
            print(f"{name:20s} {len(g):4d} bets {g.onet.sum():+6.1f}u ROI {100*g.onet.mean():+5.1f}%  edge {e:+.1f}c z {e/se:+.1f}")
        agree = z.bside.notna() & k & (z.bside == z.s)
        for name, mask in (("bot when opener rule agrees", agree), ("bot otherwise", z.bside.notna() & ~agree)):
            print(f"{name:28s} {z.bnet[mask].sum():+6.1f}u on {z.bu[mask].sum()}u ({100*z.bnet[mask].sum()/max(z.bu[mask].sum(),1):+.1f}%)")


if __name__ == "__main__":
    main()
