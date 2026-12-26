"""What price would each trend need? Shrink its archive win rate by what selected rules kept in later seasons."""
import glob
import re

import numpy as np
import pandas as pd

from .fetch_trades import ROOT
from .signals_test import OUT

DATA = ROOT / "data/trends"


def main():
    print("Walk-forward picks regraded. ATS at a flat 50c with no fee, ML at the closing no-vig price.")
    rows = []
    for m in ("nba_extended", "nba_ats", "nfl_ats", "nba_ml", "nfl_ml", "nhl_ml"):
        x = pd.concat([pd.read_csv(p) for p in sorted(glob.glob(str(DATA / f"overfit/fold_{m}_20*.csv")))])
        x = x[x.result != 0]
        won = (x.result > 0).astype(int)
        if m.endswith("ml"):
            h = pd.read_parquet(DATA / f"{m[:3]}_history.parquet")[["game_id", "team", "opp", "ml"]].astype({"game_id": str})
            y = h.merge(h.rename(columns={"team": "opp", "opp": "team", "ml": "oml"}), on=["game_id", "team", "opp"])
            z = x.assign(game_id=x.game_id.astype(str).str.lstrip("0")).merge(
                y.assign(game_id=y.game_id.str.lstrip("0")), on=["game_id", "team", "opp"])
            assert len(z) == len(x), (m, len(z), len(x))
            won = (z.result > 0).astype(int)
            fair = (1 / z.ml) / (1 / z.ml + 1 / z.oml)
        else:
            fair = pd.Series(0.5, index=won.index)
        e = (won - fair) * 100
        roi = (won / fair - 1) * 100
        rows.append(dict(search=m, W=won.sum(), L=(1 - won).sum(), booked=x.net.sum(), booked_roi=100 * x.net.mean(), edge_c=e.mean(),
                         edge_se=e.std() / len(e) ** 0.5, fair_roi=roi.mean(), fair_units=roi.sum() / 100))
    r = pd.DataFrame(rows)
    r.to_csv(OUT / "fair_price_walk.csv", index=False)
    print(r.round(2).to_string(index=False))

    print("\nSelected-rule prior: later-season edge with nothing kept from the archive win rate")
    prior = {"nba_ats": r[r.search.isin(["nba_extended", "nba_ats"])], "nfl_ats": r[r.search == "nfl_ats"]}
    f = pd.read_csv(DATA / "overfit/fixed.csv", encoding="utf-8-sig")
    out = []
    for g, p in prior.items():
        w, l = p.W.sum(), p.L.sum()
        m = w / (w + l)
        # Rules differ around the prior mean by about 3 points (sd), a generous allowance.
        k = m * (1 - m) / 0.03**2 - 1
        for t in f[(f.group == g) & (f.rule != "Portfolio")].itertuples():
            q = (t.wins + m * k) / (t.wins + t.losses + k)
            out.append(dict(group=g, rule=t.rule, W=t.wins, L=t.losses, archive=100 * t.wins / (t.wins + t.losses), shrunk=100 * q,
                            max_bid_no_fee_3pct_margin=100 * q / 1.03, text=t.text))
        print(g, f"prior {100*m:.1f}% from {w}-{l}")
    o = pd.DataFrame(out)
    o.to_csv(OUT / "max_price.csv", index=False)
    print(o.drop(columns="text").round(1).to_string(index=False))


if __name__ == "__main__":
    main()
