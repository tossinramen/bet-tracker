"""Resting-bid replay from real taker prints. A bid goes up 60 seconds after the signal and is pulled at the start.

through: a taker sold our side strictly below the bid (certain to have cleared us, whatever the queue).
touch:   a taker sold at the bid or lower (optimistic, assumes we were near the front).
Selling our side also happens when a taker buys the other side at 1 - price. Makers pay no Polymarket fee.
"""
import json

import numpy as np
import pandas as pd

from signals.markets import cost
from .fetch_trades import BR, ROOT
from .signals_test import OUT, cluster

OFFS = [0.0, 0.01, 0.02, 0.03, 0.05]


def tapes(sport):
    out = {}
    for l in (BR / f"fills/{sport}.jsonl").open():
        r = json.loads(l)
        t = np.array([[x[0], x[1], x[2] == "BUY", x[3], x[4]] for x in r["trades"]], float).reshape(-1, 5)
        out[r["slug"]] = (r["start"], t)
    return out


def low_sell(tape, side, since):
    """Cheapest price at which a taker sold `side` after `since`."""
    t = tape[tape[:, 0] >= since]
    ours = (t[:, 1] == side) & (t[:, 2] == 0)
    theirs = (t[:, 1] != side) & (t[:, 2] == 1)
    v = np.concatenate([t[ours, 3], 1 - t[theirs, 3]])
    return v.min() if len(v) else np.nan


def last(tape, side, since):
    t = tape[tape[:, 0] >= since]
    if not len(t):
        return np.nan
    return t[-1, 3] if t[-1, 1] == side else 1 - t[-1, 3]


def picks():
    """slug, sport, side, mins, q (signal price), units, won, group"""
    d = pd.read_parquet(OUT / "panel.parquet")
    key = d[d.mins == 60].drop_duplicates(["sport", "slug"])
    alias = dict(CAL="CGY", LAS="VGK", MON="MTL", NJ="NJD", SJ="SJS", TB="TBL", UTAH="UTA")
    look = {}
    for r in key.itertuples():
        for i, c in enumerate(r.slug.upper().split("-")[1:3]):
            for code in {c, alias.get(c, c)}:
                look[r.sport, r.day, code] = (r.slug, i)
    rows, miss = [], 0

    def add(sport, day, team, q, u, won, mins, group):
        nonlocal miss
        hit = look.get((sport, day, team))
        if hit is None:
            miss += 1
            return
        rows.append(dict(sport=sport, slug=hit[0], side=hit[1], day=day, mins=mins, q=q, units=u, won=int(won), group=group))

    for sp in ("nfl", "nhl", "nba"):
        m = pd.read_parquet(ROOT / f"data/trends/{sp}_matched.parquet")
        for r in m[m.bot_units > 0].itertuples():
            add(sp, r.day, r.team, r.bot_price, r.bot_units, r.win, int(r.bot_time), f"{sp} bot")
        if sp == "nhl":
            opp = m[["game_id", "team", "last4", "rest", "price"]].rename(columns=lambda c: c if c == "game_id" else "o_" + c)
            z = m[m.home == 1].merge(opp, on="game_id")
            z = z[z.team != z.o_team]
            one = np.isclose(z.o_last4, 0.25) | np.isclose(z.o_last4, 1 if m.last4.max() > 1 else 0.25)
            t = z[(one & (z.avg_score >= 4)) | ((z.o_rest == 1) & (z.o_price < 0.5))]
            for r in t.itertuples():
                add("nhl", r.day, r.team, r.price, 1, r.win, 60, "nhl trends")
    for r in pd.read_csv(ROOT / "data/trends/nfl_additions.csv").itertuples():
        add("nfl", r.day, r.team, r.p60, 1, r.result > 0, 60, "nfl trend extras")
    b = pd.read_parquet(OUT / "panel.parquet").dropna(subset=["book_open"])
    b = b[(b.sport == "nhl") & (b.mins == 60) & ((b.p - b.book_open).abs() >= 0.03)]
    for r in b.itertuples():
        up = r.p > r.book_open
        rows.append(dict(sport="nhl", slug=r.slug, side=0 if up else 1, day=r.day, mins=60, q=r.p if up else 1 - r.p, units=1,
                         won=int(r.won == up), group="nhl away from opener 3c"))
    # Control: every game, both sides. This prices the adverse selection of bidding with no opinion.
    for r in d[(d.mins == 60) & (d.sport != "nba")].itertuples():
        for s in (0, 1):
            rows.append(dict(sport=r.sport, slug=r.slug, side=s, day=r.day, mins=60, q=r.p if s == 0 else 1 - r.p, units=1,
                             won=int(r.won == 1 - s), group=f"{r.sport} no opinion"))
    print("unmatched picks", miss)
    return pd.DataFrame(rows)


def main():
    x = picks()
    T = {s: tapes(s) for s in ("nfl", "nhl", "nba")}
    x = x[[r.slug in T[r.sport] for r in x.itertuples()]].reset_index(drop=True)
    x["low"] = [low_sell(T[r.sport][r.slug][1], r.side, T[r.sport][r.slug][0] - r.mins * 60 + 60) for r in x.itertuples()]
    x["late"] = [last(T[r.sport][r.slug][1], r.side, T[r.sport][r.slug][0] - 600) for r in x.itertuples()]
    x["week"] = pd.to_datetime(x.day).dt.strftime("%G%V")
    x["season"] = np.where(x.day.str[5:7].astype(int) >= 9, x.day.str[:4].astype(int), x.day.str[:4].astype(int) - 1)
    x.to_parquet(OUT / "bid_picks.parquet")
    rows = []
    for g, d in x.groupby("group"):
        taker = d.units * (d.won / cost(d.q + 0.01, 0.05) - 1)
        base = dict(group=g, order="cross now (bot method)", fill="", bets=len(d), W=d.won.sum(), L=len(d) - d.won.sum(), units=d.units.sum(),
                    net=taker.sum(), roi=100 * taker.sum() / d.units.sum(), n25=taker[d.season == 2025].sum(), n26=taker[d.season == 2026].sum())
        rows.append(base)
        for off in OFFS:
            bid = (np.floor((d.q - off) * 100 + 1e-6) / 100)
            for name, hit in (("through", d.low < bid - 1e-6), ("touch", d.low <= bid + 1e-6)):
                hit = hit & (bid > 0.02)
                f = d[hit]
                net = f.units * (f.won / bid[hit] - 1)
                miss = d[~hit]
                rows.append(dict(group=g, order=f"bid signal-{100*off:.0f}c", fill=name, bets=len(f), W=f.won.sum(), L=len(f) - f.won.sum(),
                                 units=f.units.sum(), net=net.sum(), roi=100 * net.sum() / max(f.units.sum(), 1),
                                 n25=net[f.season == 2025].sum(), n26=net[f.season == 2026].sum(),
                                 fillrate=100 * len(f) / len(d), edge_filled=100 * (f.won - f.q).mean(), edge_missed=100 * (miss.won - miss.q).mean()))
                if off == 0 and name == "through":
                    # Bid first. Ten minutes before the start, cross if unfilled and still within 1c of the signal.
                    ok = ~hit & (d.late <= d.q + 0.01 + 1e-9)
                    n2 = d.units * np.where(hit, d.won / bid - 1, np.where(ok, d.won / cost((d.late + 0.01).clip(upper=0.99), 0.05) - 1, 0))
                    u = d.units[hit | ok].sum()
                    k = d[hit | ok]
                    rows.append(dict(group=g, order="bid, then cross at T-10", fill="through", bets=len(k), W=k.won.sum(), L=len(k) - k.won.sum(),
                                     units=u, net=n2.sum(), roi=100 * n2.sum() / u, n25=n2[d.season == 2025].sum(), n26=n2[d.season == 2026].sum(),
                                     fillrate=100 * len(k) / len(d)))
    r = pd.DataFrame(rows)
    r.to_csv(OUT / "bids.csv", index=False)
    pd.set_option("display.width", 250, "display.max_columns", 30, "display.max_rows", 500)
    print(r.round(1).to_string(index=False, na_rep=""))


if __name__ == "__main__":
    main()
