"""Expanding monthly walk-forward. A ridge logit starts from the market price and may only adjust it.
Every prediction uses games that finished before the month being predicted. NBA/NFL/NHL separately."""
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from signals.markets import cost
from .fetch_trades import ROOT
from .signals_test import OUT, cluster

lg = lambda p: np.log(p / (1 - p))
sg = lambda z: 1 / (1 + np.exp(-z))
FEATS = {"nba": ["move", "recent", "flow", "div"], "nfl": ["move", "gap", "flow", "div"],
         "nhl": ["move", "recent", "gap", "flow", "kflow", "div", "open"]}


def features(d):
    f = pd.DataFrame(index=d.index)
    p = d.p.clip(0.03, 0.97)
    f["move"] = lg(p) - lg(d.op.clip(0.03, 0.97))
    f["recent"] = lg(p) - lg(d.prev.clip(0.03, 0.97))
    f["gap"] = lg(d.k.clip(0.03, 0.97)) - lg(p)
    f["flow"], f["kflow"] = d.share - 0.5, d.kshare - 0.5
    f["div"] = f.move * (np.sign(f.move) * (d.share - 0.5) < -0.1)
    f["open"] = lg(p) - lg(d.book_open.clip(0.03, 0.97))
    return f.fillna(0)


def fit(X, o, y, lam):
    def loss(b):
        z = o + X @ b
        q = sg(z)
        return np.logaddexp(0, z).sum() - y @ z + lam * b @ b / 2, X.T @ (q - y) + lam * b
    return minimize(loss, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B").x


def main():
    d = pd.read_parquet(OUT / "panel.parquet")
    out, coefs = [], []
    for (sp, m), x in d.groupby(["sport", "mins"]):
        x = x.sort_values("start")
        F = features(x)[FEATS[sp]]
        mon = x.day.str[:7]
        for t in sorted(mon.unique()):
            tr, te = (x.day < t + "-01").to_numpy(), (mon == t).to_numpy()
            if tr.sum() < (150 if sp == "nfl" else 400):
                continue
            sd = F[tr].std().replace(0, 1)
            b = fit((F[tr] / sd).to_numpy(), lg(x.p[tr]).to_numpy(), x.won[tr].to_numpy(float), 30.0)
            q = sg(lg(x.p[te]).to_numpy() + (F[te] / sd).to_numpy() @ b)
            out.append(x[te].assign(q=q))
            coefs.append(dict(sport=sp, mins=m, month=t, **dict(zip(FEATS[sp], b.round(3)))))
    o = pd.concat(out)
    o.to_parquet(OUT / "walk_model.parquet")
    pd.DataFrame(coefs).to_csv(OUT / "walk_model_coefs.csv", index=False)
    for (sp, m), x in o.groupby(["sport", "mins"]):
        ll = lambda p: -(x.won * np.log(p) + (1 - x.won) * np.log(1 - p))
        g, se = cluster((ll(x.p) - ll(x.q)) * 1000, x.week)
        print(f"\n{sp} T-{m}: {len(x)} forecast games, log-loss gain over market {g:+.2f} mnats (z {g/se:+.1f})")
        for label, extra, fee in (("cross spread", 0.01, 0.05), ("bid filled at last price, no fee", 0.0, 0.0)):
            for need in (0.0, 0.02):
                c0, c1 = cost(x.p + extra, fee), cost(1 - x.p + extra, fee)
                e0, e1 = x.q / c0 - 1, (1 - x.q) / c1 - 1
                a, b = (e0 > need) & (e0 >= e1), (e1 > need) & (e1 > e0)
                net = np.where(a, x.won / c0 - 1, np.where(b, (1 - x.won) / c1 - 1, np.nan))
                k = ~np.isnan(net)
                if k.sum() < 10:
                    print(f"   {label:34s} edge>{need:.0%}: {k.sum()} bets")
                    continue
                w = np.where(a, x.won, 1 - x.won)[k]
                r, s = cluster(net[k] * 100, x.week[k])
                print(f"   {label:34s} edge>{need:.0%}: {int(w.sum())}-{int(k.sum()-w.sum())}  {net[k].sum():+.1f}u ROI {r:+.1f}% ± {1.96*s:.1f}")
    print(pd.DataFrame(coefs).groupby(["sport", "mins"]).tail(1).to_string())


if __name__ == "__main__":
    main()
