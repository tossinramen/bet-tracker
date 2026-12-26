"""Overlap with the bot, and the price at which each group of picks stops making money. Research only."""
import numpy as np
import pandas as pd
from scipy.optimize import brentq

from signals.markets import cost
from .fetch_trades import ROOT
from .signals_test import OUT, cluster

T = ROOT / "data/trends"
PRIOR_SD = 3.0  # cents. Same assumption as max_price.py. Prior mean is zero edge over the market price.


def overlap():
    nba = pd.read_csv(T / "nba_paper_picks.csv")
    b = pd.read_csv(T / "nfl_book_picks.csv")
    nfl = b[(b.strategy == "basket") & (b.market == "ats") & (b.season >= 2025)]
    x = pd.read_parquet(OUT / "bid_picks.parquet")
    extra = pd.read_csv(T / "nfl_additions.csv")
    for sp, name, t in (("nba", "NBA spreads", nba), ("nfl", "NFL spreads", nfl), ("nfl", "NFL additions", extra),
                        ("nhl", "NHL trends", x[x.group == "nhl trends"].assign(team=None))):
        m = pd.read_parquet(T / f"{sp}_matched.parquet")
        m = m[m.bot_units > 0]
        if name == "NHL trends":
            bot = x[x.group == "nhl bot"].set_index("slug").side
            s = t.slug.map(bot)
            same, opp = (s == t.side).sum(), (s.notna() & (s != t.side)).sum()
        else:
            j = t[["day", "team", "opp"]].merge(pd.concat([m[["day", "team", "opp"]].assign(s=1), m.rename(columns={"team": "opp", "opp": "team"})[["day", "team", "opp"]].assign(s=0)]), on=["day", "team", "opp"])
            same, opp = (j.s == 1).sum(), (j.s == 0).sum()
        print(f"{name:15s} {len(t)} picks: bot had same team {same}, opposite team {opp}, no bot bet {len(t)-same-opp}")


def prices():
    x = pd.read_parquet(OUT / "bid_compare_picks.parquet")
    rows = []
    for g in ("nba bot", "nfl bot", "nhl bot", "nfl trend extras", "nhl trends"):
        a = x[x.group == g]
        f = a[a.low < a.bid - 1e-6]
        be = lambda d: 100 * brentq(lambda c: (d.units * (d.won / (d.q + c).clip(0.01, 0.999) - 1)).sum(), -0.15, 0.4)
        e, se = cluster((a.won - a.q) * 100, a.week)
        ef, sf = cluster((f.won - f.q) * 100, f.week)
        shr = lambda e, se: e * PRIOR_SD**2 / (PRIOR_SD**2 + se**2)
        r = dict(group=g, bets=len(a), archive_break_even=be(a), filled_break_even=be(f), edge=e, se=se, cap_all=shr(e, se), cap_filled=shr(ef, sf))
        r["cap"] = min(r["cap_all"], r["cap_filled"])
        for c in (0, 1, 2, 3, 5, 8):
            r[f"roi+{c}"] = 100 * (a.units * (a.won / (a.q + c / 100).clip(upper=0.999) - 1)).sum() / a.units.sum()
        rows.append(r)
    r = pd.DataFrame(rows)
    r.to_csv(OUT / "break_even.csv", index=False)
    pd.set_option("display.width", 250, "display.max_columns", 30)
    print(r.round(1).to_string(index=False))
    print("taker fee in cents at 30/40/50/60/70c", [round(100 * (cost(p, 0.05) - p), 2) for p in (0.3, 0.4, 0.5, 0.6, 0.7)])


if __name__ == "__main__":
    overlap()
    prices()
