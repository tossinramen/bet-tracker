"""Does bidding beat crossing on the same picks? Results and marks to the last pregame price, paired by week."""
import numpy as np
import pandas as pd

from signals.markets import cost
from .bids import last, tapes
from .signals_test import OUT


def sells(tape, side, since, bid):
    t = tape[tape[:, 0] >= since]
    ours = (t[:, 1] == side) & (t[:, 2] == 0) & (t[:, 3] <= bid + 1e-6)
    theirs = (t[:, 1] != side) & (t[:, 2] == 1) & (1 - t[:, 3] <= bid + 1e-6)
    return (t[ours | theirs, 4]).sum() * bid


def main():
    x = pd.read_parquet(OUT / "bid_picks.parquet")
    T = {s: tapes(s) for s in ("nfl", "nhl", "nba")}
    tape = lambda r: T[r.sport][r.slug]
    x["final"] = [last(tape(r)[1], r.side, tape(r)[0] - r.mins * 60) for r in x.itertuples()]
    x["final"] = x.final.fillna(x.q)
    x["bid"] = np.floor(x.q * 100 + 1e-6) / 100
    x["usd"] = [sells(tape(r)[1], r.side, tape(r)[0] - r.mins * 60 + 60, r.bid) for r in x.itertuples()]
    c = cost(x.q + 0.01, 0.05)
    hit = x.low < x.bid - 1e-6
    ok = ~hit & (x.late <= x.q + 0.01 + 1e-9)
    c2 = cost((x.late + 0.01).clip(upper=0.99), 0.05)
    plans = {
        "cross now": (np.ones(len(x), bool), c),
        "bid only": (hit.to_numpy(), x.bid),
        "bid then cross T-10": ((hit | ok).to_numpy(), pd.Series(np.where(hit, x.bid, c2), index=x.index)),
    }
    for k, (take, price) in plans.items():
        x[k + "_u"] = x.units * take
        x[k + "_net"] = np.where(take, x.units * (x.won / price - 1), 0)
        x[k + "_mark"] = np.where(take, x.units * (x.final / price - 1), 0)
    x.to_parquet(OUT / "bid_compare_picks.parquet")
    rows = []
    rng = np.random.default_rng(11)
    for g, d in x.groupby("group"):
        cols = [k + s for k in plans for s in ("_u", "_net", "_mark")]
        w = d.groupby(["season", "week"])[cols].sum()
        draws = 0
        for _, a in w.groupby(level=0):
            draws = draws + rng.multinomial(len(a), np.ones(len(a)) / len(a), size=20000) @ a.to_numpy()
        D = pd.DataFrame(draws, columns=cols)
        for k in plans:
            u, net, mark = d[k + "_u"].sum(), d[k + "_net"].sum(), d[k + "_mark"].sum()
            t = d[d[k + "_u"] > 0]
            roi, mk = D[k + "_net"] / D[k + "_u"], D[k + "_mark"] / D[k + "_u"]
            r = dict(group=g, plan=k, W=int(t.won.sum()), L=int(len(t) - t.won.sum()), units=u, net=net, roi=100 * net / u,
                     roi_lo=100 * roi.quantile(0.025), roi_hi=100 * roi.quantile(0.975), mark_roi=100 * mark / u,
                     net25=t[k + "_net"][t.season == 2025].sum(), net26=t[k + "_net"][t.season == 2026].sum())
            if k != "cross now":
                diff = roi - D["cross now_net"] / D["cross now_u"]
                dm = mk - D["cross now_mark"] / D["cross now_u"]
                r.update(gain_equal_risk=net * d["cross now_u"].sum() / u - d["cross now_net"].sum(), diff_lo=100 * diff.quantile(0.025),
                         diff_hi=100 * diff.quantile(0.975), mark_diff=r["mark_roi"] - 100 * d["cross now_mark"].sum() / d["cross now_u"].sum(),
                         mark_lo=100 * dm.quantile(0.025), mark_hi=100 * dm.quantile(0.975))
            if k == "bid only":
                r["median_usd_at_bid"] = d.usd.median()
            rows.append(r)
    r = pd.DataFrame(rows)
    r.to_csv(OUT / "bid_compare.csv", index=False)
    pd.set_option("display.width", 280, "display.max_columns", 30)
    print(r.round(1).to_string(index=False, na_rep=""))


if __name__ == "__main__":
    main()
