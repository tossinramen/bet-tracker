"""Pre-stated market hypotheses. Each is one fixed threshold, no tuning. Follow direction = +1 outcome 0."""
import numpy as np
import pandas as pd
from scipy.stats import norm

from signals.markets import cost
from .fetch_trades import ROOT

OUT = ROOT / "data/market_research"
E = 1e-9


def sign(x, t):
    return np.where(x >= t - E, 1, np.where(x <= -t + E, -1, 0))


def rules(d):
    mv, rec, gap, kmv = d.p - d.op, d.p - d.prev, d.k - d.p, d.k - d.kop
    yield "follow the whole move, 3c+", sign(mv, 0.03)
    yield "follow the latest 40-60 min move, 2c+", sign(rec, 0.02)
    yield "buy toward Kalshi when Kalshi is 2c+ apart", sign(gap, 0.02)
    yield "both exchanges moved 3c+ the same way", np.where(sign(mv, 0.03) == sign(kmv, 0.03), sign(mv, 0.03), 0)
    yield "follow Poly dollars, 65%+ share", sign(d.share - 0.5, 0.15)
    yield "follow Kalshi dollars, 65%+ share", sign(d.kshare - 0.5, 0.15)
    s = sign(mv, 0.03)
    against = np.where(s > 0, d.share, 1 - d.share) < 0.40
    yield "reverse move: 3c+ move against 60%+ of dollars", np.where(against & d.share.notna(), s, 0)
    withit = np.where(s > 0, d.share, 1 - d.share) >= 0.60
    yield "3c+ move with 60%+ of dollars", np.where(withit & d.share.notna(), s, 0)
    yield "toward sportsbook opener when 3c+ apart", sign(d.book_open - d.p, 0.03)
    big = d.usd >= d.groupby(["sport", "season", "mins"]).usd.transform("median")
    yield "3c+ move in above-median volume", np.where(big, s, 0)
    yield "3c+ move in below-median volume", np.where(~big & d.usd.notna(), s, 0)


def cluster(x, w):
    x, w = np.asarray(x, float), np.asarray(w)
    ok = ~np.isnan(x)
    x, w = x[ok], w[ok]
    if len(x) < 2:
        return np.nan, np.nan
    m = x.mean()
    g = pd.Series(x - m).groupby(w).sum()
    G = len(g)
    return m, np.sqrt((g**2).sum() * G / max(G - 1, 1)) / len(x)


def main():
    d = pd.read_parquet(OUT / "panel.parquet")
    rows = []
    for (sp, m), x in d.groupby(["sport", "mins"]):
        for name, s in rules(x):
            t = x[s != 0].copy()
            if len(t) < 20:
                continue
            up = s[s != 0] > 0
            t["q"] = np.where(up, t.p, 1 - t.p)
            t["w"] = np.where(up, t.won, 1 - t.won)
            t["clv"] = np.where(up, t.p5 - t.p, t.p - t.p5) * 100
            t["edge"] = (t.w - t.q) * 100
            t["net"] = t.w / cost(t.q + 0.01, 0.05) - 1
            r = dict(sport=sp, mins=m, rule=name, n=len(t), W=int(t.w.sum()), L=int(len(t) - t.w.sum()))
            r["edge_c"], se = cluster(t.edge, t.week)
            r["z_edge"] = r["edge_c"] / se
            r["clv_c"], se2 = cluster(t.clv, t.week)
            r["z_clv"] = r["clv_c"] / se2
            r["roi"] = t.net.mean() * 100
            for y in (2025, 2026):
                r[f"roi{y}"] = t.net[t.season == y].mean() * 100
                r[f"n{y}"] = int((t.season == y).sum())
            rows.append(r)
    r = pd.DataFrame(rows)
    for k in ("edge", "clv"):
        p = 2 * norm.sf(r[f"z_{k}"].abs())
        o = np.argsort(p)
        adj = np.empty(len(p))
        adj[o] = np.minimum(1, np.maximum.accumulate(p[o] * (len(p) - np.arange(len(p)))))
        r[f"holm_{k}"] = adj
    r.to_csv(OUT / "signals_test.csv", index=False)
    pd.set_option("display.width", 250, "display.max_columns", 40, "display.max_colwidth", 48)
    print(len(r), "tests")
    print(r.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
