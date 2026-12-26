"""Follow the move away from the sportsbook opener. 2023-24 NHL seasons were untouched when the rule was found."""
import numpy as np
import pandas as pd
from signals.markets import cost
from .fetch_trades import ROOT
from .signals_test import OUT, cluster

LOL = ROOT.parent / "lolmodel"


def implied(m):
    return np.where(m < 0, -m / (100 - m), 100 / (100 + m))


def line(tag, w, q, odds, week):
    e, se = cluster((w - q) * 100, week)
    net = w * odds - 1
    r, rse = cluster(net * 100, week)
    print(f"{tag:58s} {int(w.sum()):4d}-{int((1-w).sum()):<4d} edge {e:+5.1f}c z {e/se:+.1f}  ROI {r:+5.1f}% ± {1.96*rse:.1f}")
    return dict(test=tag, n=len(w), wins=w.sum(), edge=e, z=e / se, roi=r, half=1.96 * rse)


def main():
    rows = []
    o = pd.read_csv(LOL / "nhl/data/odds.csv").merge(
        pd.read_csv(LOL / "nhl/data/nhl_games.csv")[["nhl_game_id", "home_score", "away_score"]], on="nhl_game_id")
    o = o.dropna(subset=["open_ml_home", "open_ml_away", "close_ml_home", "close_ml_away"])
    dt = pd.to_datetime(o.date)
    o["y"] = dt.dt.year - (dt.dt.month < 8)
    o["week"] = dt.dt.strftime("%G%V")
    dec = lambda p: 1 / p
    ch, ca, oh, oa = (implied(o[c]) for c in ("close_ml_home", "close_ml_away", "open_ml_home", "open_ml_away"))
    o["cf"], o["of"], o["dh"], o["da"] = ch / (ch + ca), oh / (oh + oa), dec(ch), dec(ca)
    o["hw"] = (o.home_score > o.away_score).astype(int)
    for th in (0.02, 0.03, 0.04):
        for y in (2023, 2024, 2025, 2026, "2023-24 pooled"):
            t = o[((o.cf - o.of).abs() >= th) & (o.y.isin([2023, 2024]) if isinstance(y, str) else o.y == y)]
            s = t.cf > t.of
            rows.append(line(f"NHL sportsbook close, {th:.0%} from open, {y}", np.where(s, t.hw, 1 - t.hw),
                             np.where(s, t.cf, 1 - t.cf), np.where(s, t.dh, t.da), t.week))
    d = pd.read_parquet(OUT / "panel.parquet")
    d = d[(d.sport == "nhl") & d.book_open.notna()]
    for m in (60, 20):
        for th in (0.02, 0.03, 0.04, 0.05):
            for y in (2025, 2026):
                t = d[(d.mins == m) & (d.season == y) & ((d.p - d.book_open).abs() >= th)]
                s = t.p > t.book_open
                q = np.where(s, t.p, 1 - t.p)
                rows.append(line(f"NHL Polymarket T-{m}, {th:.0%} from book open, {y}", np.where(s, t.won, 1 - t.won), q,
                                 1 / cost(q + 0.01, 0.05), t.week))
    n = pd.concat([pd.read_parquet(f) for f in sorted((LOL / "nba/data/sim").glob("lines_*.parquet"))])
    for c in ("home_line", "home_line_open"):
        n[c] = pd.to_numeric(n[c], errors="coerce")
    n = n[n.completed & n.home_line.notna() & n.home_line_open.notna()]
    n["week"] = pd.to_datetime(n.date).dt.strftime("%G%V")
    print(n.groupby("season").size().to_dict())
    for th in (1, 2, 3):
        for y, g in n.groupby("season"):
            t = g[(g.home_line - g.home_line_open).abs() >= th]
            t = t.assign(c=t.home_pts - t.away_pts + t.home_line)
            t = t[t.c != 0]
            if len(t) < 30:
                continue
            s = t.home_line < t.home_line_open
            w = np.where(s, t.c > 0, t.c < 0).astype(int)
            rows.append(line(f"NBA spread close, moved {th}+ pts, {y}", w, np.full(len(t), 0.5), np.full(len(t), 1 + 100 / 110), t.week))
    pd.DataFrame(rows).to_csv(OUT / "opener_test.csv", index=False)


if __name__ == "__main__":
    main()
