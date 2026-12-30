import warnings

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from signals.nba_trends import RULES

from .download import CACHE
from .games import other
from .nba_more import extended
from .nba_spreads import games
from .search import match

PRICE = 0.5175
SEASONS = range(2021, 2027)
TREES = dict(
    n_estimators=300, learning_rate=0.02, num_leaves=7, min_child_samples=200, subsample=0.7,
    subsample_freq=1, colsample_bytree=0.5, reg_lambda=20, n_jobs=4, verbose=-1,
)


def dataset():
    d = games()
    base, more = extended(d)
    flags = {**base, **more}
    g = d.groupby(["season", "team"], sort=False)
    d["prev_cover"] = g.cover.shift()
    d["covered"] = d.cover.gt(0).astype(float).where(d.cover.notna())
    signed = np.where(d.win > 0.5, 1, -1)
    run = (pd.Series(signed).groupby([d.season, d.team]).transform(lambda s: s.ne(s.shift()).cumsum()))
    length = pd.Series(signed).groupby([d.season, d.team, run]).cumcount() + 1
    d["streak"] = pd.Series(signed * length, index=d.index).groupby([d.season, d.team]).shift()
    for name in ("margin", "score", "allowed_score", "cover", "covered", "giveaways", "three"):
        d["last5_" + name] = g[name].transform(lambda x: x.shift().rolling(5).mean())
    for name in ("cover", "covered", "margin"):
        d["last10_" + name] = g[name].transform(lambda x: x.shift().rolling(10).mean())
    d["avg_cover"] = g.cover.transform(lambda x: x.shift().expanding().mean())
    d["rest"] = d.rest.clip(upper=7)
    d["no_vig"] = (1 / d.ml) / (1 / d.ml + 1 / other(d.ml))
    own = [
        "n", "rest", "streak", "last2", "last4", "prev_home", "prev_margin", "prev_giveaways", "prev_ot",
        "prev_three", "prev_cover", "avg_win", "avg_score", "avg_margin", "avg_three", "avg_boards",
        "avg_giveaways", "avg_cover", "allowed", *[c for c in d if c.startswith(("last5_", "last10_"))],
    ]
    x = d[["home", "handicap", "total", "no_vig", *own]].copy()
    for name in own:
        x["opp_" + name] = other(d[name])
        x["diff_" + name] = d[name] - other(d[name])
    votes = pd.DataFrame({k: match(flags, r.split(" & ")) for k, r in RULES.items()}, index=d.index)
    both = votes & votes.apply(other)
    votes = (votes & ~both).astype(int)
    trend = votes - votes.apply(other)
    trend["votes"] = trend.sum(axis=1)
    return d, x.astype(float), trend.add_prefix("trend_").astype(float)


def simple(strength):
    return make_pipeline(
        SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(C=strength, max_iter=500)
    )


def predict(kind, x, y, train, test):
    if kind != "trees":
        return simple(0.001 if kind == "stats" else 0.01).fit(x[train], y[train]).predict_proba(x[test])[:, 1]
    return np.mean([
        lgb.LGBMClassifier(**TREES, random_state=s).fit(x[train], y[train]).predict_proba(x[test])[:, 1]
        for s in range(5)
    ], axis=0)


def tickets(d, score, least):
    a, h = score[::2], score[1::2]
    i = np.arange(len(a)) * 2 + (h > a)
    keep = np.maximum(a, h) >= least
    keep &= a != h
    t = d.iloc[i[keep]]
    t = t[t.cover.notna() & t.cover.ne(0)]
    return t.assign(net=np.where(t.cover > 0, 1 / PRICE - 1, -1.0))


def interval(t):
    rng = np.random.default_rng(1)
    w = t.assign(week=pd.to_datetime(t.day).dt.to_period("W")).groupby("week").net.agg(["sum", "count"]).to_numpy()
    s = w[rng.integers(0, len(w), (4000, len(w)))].sum(axis=1)
    return np.percentile(s[:, 0] / s[:, 1], [2.5, 97.5])


def line(name, t):
    wins, low_high = int((t.net > 0).sum()), interval(t)
    by = "  ".join(f"{t.net[t.season == s].sum():+7.1f}" for s in SEASONS)
    return (f"{name:<34}{wins:>5}-{len(t) - wins:<5}{wins / len(t):>6.1%}{t.net.sum():>+8.1f}u{t.net.mean():>+7.1%}"
            f"  [{low_high[0]:+.0%},{low_high[1]:+.0%}]  {by}")


def main():
    warnings.filterwarnings("ignore")
    d, x, trend = dataset()
    y = d.cover.gt(0).astype(int)
    usable = d.cover.notna() & d.cover.ne(0)
    sets = {
        "Simple model, pieces": ("stats", x),
        "Simple model, your 10 trends": ("trends", trend),
        "Tree model, pieces": ("trees", x),
        "Tree model, pieces + trends": ("trees", x.join(trend)),
    }
    print(f"{'':<34}{'record':>10}{'win%':>7}{'profit':>9}{'ROI':>7}  95% range    " + "  ".join(f"{s}-{(s + 1) % 100}" for s in SEASONS))
    rows, saved = [], d[["day", "season", "game_id", "team", "opp", "handicap", "cover"]].copy()
    for name, (kind, features) in sets.items():
        p = pd.Series(np.nan, index=d.index)
        for season in SEASONS:
            test = d.season.eq(season)
            p[test] = predict(kind, features, y, usable & d.season.lt(season), test)
        p = (p + 1 - other(p)) / 2
        saved[name] = p
        seen = p.notna() & usable
        out = d[d.season.isin(SEASONS)]
        score = p[out.index].to_numpy()
        for least in (PRICE, 0.54):
            t = tickets(out, score, least)
            rows.append(line(f"{name} >={least:.1%}", t) if len(t) > 20 else f"{name} >={least:.1%}: only {len(t)} bets")
            print(rows[-1], flush=True)
        print(f"    better than a coin flip? AUC {roc_auc_score(y[seen], p[seen]):.3f} (0.500 = no skill), "
              f"log loss {log_loss(y[seen], p[seen]):.4f} (coin 0.6931)")
    out = d[d.season.isin(SEASONS)]
    ruled = trend.trend_votes[out.index].to_numpy()
    print(line("Your 10 rules (NOT unseen)", tickets(out, ruled, 1)))
    old = d[d.season.isin([2019, 2020])]
    t = tickets(old, trend.trend_votes[old.index].to_numpy(), 1)
    print("Rules in 2019-20 and 2020-21:", len(t), "bets", f"{t.net.sum():+.1f}u")
    saved.to_csv(CACHE / "nba_model_predictions.csv", index=False)


if __name__ == "__main__":
    main()
