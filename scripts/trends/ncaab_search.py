"""Men's college basketball spread and moneyline trends, chosen on 2024-26 and checked elsewhere.

Rules are picked on games from January 2024 through April 2026. They are then scored on two sets
the search never sees: 2018 through December 2023, and the current 2026-27 season.
Run python -m scripts.trends.ncaab_search from the project root. Outputs go to data/ncaab.
"""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from .games import other
from .situation_data import OUT, college

DIR = Path(__file__).resolve().parents[2] / "data/ncaab"
START, END = "2024-01-01", "2026-04-30"
POWER = {"2", "4", "7", "8", "21", "23"}  # ACC, Big East, Big Ten, Big 12, Pac-12, SEC
SHUFFLES = 40


def ratings(d):
    """Predicted margin from schedule-adjusted ratings, refit weekly on earlier games only."""
    h = d[d.home == 1]
    out = pd.Series(np.nan, index=d.index)
    last = {}
    for season, g in h.groupby("season"):
        ids = pd.unique(pd.concat([g.team, g.opp]))
        at = {t: i for i, t in enumerate(ids)}
        k = len(ids)
        prior = np.array([0.6 * last.get(t, 0) for t in ids] + [3.0])
        a, b = g.team.map(at).to_numpy(), g.opp.map(at).to_numpy()
        x = np.zeros((len(g), k + 1))
        x[np.arange(len(g)), a] = 1
        x[np.arange(len(g)), b] = -1
        x[:, k] = ~g.neutral_site.to_numpy(bool)
        y = g.margin.clip(-28, 28).to_numpy()
        weeks = pd.to_datetime(g.day).dt.to_period("W-SUN").dt.start_time
        penalty = np.diag([4.0] * k + [60.0])
        for week in sorted(weeks.unique()):
            past, now = (weeks < week).to_numpy(), (weeks == week).to_numpy()
            xp = x[past]
            beta = np.linalg.solve(xp.T @ xp + penalty, xp.T @ y[past] + penalty @ prior)
            out.loc[g.index[now]] = x[now] @ beta
        last = dict(zip(ids, np.linalg.solve(x.T @ x + penalty, x.T @ y + penalty @ prior)))
    swap = other(out)
    return out.where(d.home == 1, -swap)


def prepare():
    d = college()
    extra = pd.concat(
        pd.read_parquet(
            OUT / f"mbb_schedule_{y}.parquet",
            columns=["game_id", "home_conference_id", "away_conference_id", "notes_headline", "season_type"],
        )
        for y in range(2019, 2028)
    ).drop_duplicates("game_id")
    extra["game_id"] = extra.game_id.astype(d.game_id.dtype)
    index = d.index
    d = d.merge(extra, on="game_id", how="left", validate="m:1")
    d.index = index
    clean = lambda s: s.astype("string").str.replace(".0", "", regex=False)
    home, away = clean(d.home_conference_id).isin(POWER), clean(d.away_conference_id).isin(POWER)
    d["power"] = home.where(d.home == 1, away).astype(bool)
    d["edge"] = ratings(d) + d.handicap
    g = d.groupby(["season", "team"])
    covered = (d.cover > 0).where(d.cover.notna())
    d["ats3"] = covered.astype(float).groupby([d.season, d.team]).transform(lambda v: v.shift().rolling(3).sum())
    d["avg_cover"] = g.cover.transform(lambda v: v.shift().expanding(5).mean())
    d["prev_line"] = g.handicap.shift()
    d["prev_total"] = g.score.shift() + g.allowed_score.shift()
    d["win_streak"] = g.win.transform(lambda v: v.shift().rolling(5).sum())
    d["met"] = d.groupby(["season", "team", "opp"]).margin.shift()
    return d


def conditions(d):
    form = {
        "": True,
        "off a win": d.prev_margin > 0,
        "off a loss": d.prev_margin < 0,
        "off a 15+ win": d.prev_margin >= 15,
        "off a 15+ loss": d.prev_margin <= -15,
        "off a close win (≤3)": d.prev_margin.between(1, 3),
        "off a close loss (≤3)": d.prev_margin.between(-3, -1),
        "off an upset win (dog of 5+)": (d.prev_line >= 5) & (d.prev_margin > 0),
        "off an upset loss (favorite of 5+)": (d.prev_line <= -5) & (d.prev_margin < 0),
        "won 5 straight": d.win_streak == 5,
        "lost 5 straight": d.win_streak == 0,
        "covered 3 straight": d.ats3 == 3,
        "missed 3 straight spreads": d.ats3 == 0,
        "beats the spread by 3+ on average": d.avg_cover >= 3,
        "misses the spread by 3+ on average": d.avg_cover <= -3,
        "win rate ≥70%": d.avg_win >= 0.7,
        "win rate ≤40%": d.avg_win <= 0.4,
        "scores 80+": d.avg_score >= 80,
        "scores under 68": d.avg_score < 68,
        "allows under 65": d.allowed < 65,
        "allows 77+": d.allowed >= 77,
        "off 17+ turnovers": d.prev_giveaways >= 17,
        "played yesterday": d.rest == 1,
        "7+ days rest": d.rest.between(7, 30),
        "lost earlier meeting": d.met < 0,
        "won earlier meeting": d.met > 0,
        "power conference": d.power,
        "smaller conference": ~d.power,
    }
    month = d.day.str[5:7]
    notes = d.notes_headline.fillna("")
    ncaa = notes.str.contains("NCAA|Men's Basketball Championship", regex=True) & month.isin(["03", "04"])
    neutral = d.neutral_site.astype(bool)
    context = {
        "": True,
        "home": (d.home == 1) & ~neutral,
        "road": (d.home == 0) & ~neutral,
        "neutral site": neutral,
        "home favorite": (d.home == 1) & ~neutral & (d.handicap < 0),
        "home dog": (d.home == 1) & ~neutral & (d.handicap > 0),
        "road favorite": (d.home == 0) & ~neutral & (d.handicap < 0),
        "road dog": (d.home == 0) & ~neutral & (d.handicap > 0),
        "favorite": d.handicap < 0,
        "dog": d.handicap > 0,
        "favorite of 10+": d.handicap <= -10,
        "dog of 10+": d.handicap >= 10,
        "dog of 20+": d.handicap >= 20,
        "favorite of 20+": d.handicap <= -20,
        "spread within 3": d.handicap.abs() <= 3,
        "total ≤132": d.total <= 132,
        "total ≥155": d.total >= 155,
        "conference game": d.conference_competition.eq(True),
        "nonconference game": d.conference_competition.eq(False),
        "Nov-Dec": month.isin(["11", "12"]),
        "Jan": month == "01",
        "Feb": month == "02",
        "Mar-Apr": month.isin(["03", "04"]),
        "NCAA tournament": ncaa,
        "ratings like them by 2+": d.edge >= 2,
        "ratings like them by 4+": d.edge >= 4,
        "ratings like them by 6+": d.edge >= 6,
        "ratings against them by 4+": d.edge <= -4,
    }
    matrix = lambda c: np.column_stack(
        [np.broadcast_to(np.asarray(v, dtype=float), len(d)) for v in c.values()]
    )
    return list(form), matrix(form), list(context), matrix(context)


def usable(d, market):
    o = other(d)
    ok = (d.n >= 4) & (o.n >= 4) & d.handicap.notna()
    if market == "ats":
        return (ok & d.ats.notna()).to_numpy()
    return (ok & d.ml.between(1.10, 5) & (1 / d.ml + 1 / o.ml).between(1, 1.20)).to_numpy()


def returns(d, market, result):
    price = d.ats if market == "ats" else d.ml
    return np.where(result > 0, price - 1, np.where(result < 0, -1.0, 0.0))


def totals(own, opp, ctx, net, keep):
    """Bets, profit and squared profit for every own x opponent x context rule at once."""
    a, b, c = own[keep], opp[keep], ctx[keep]
    r = net[keep]
    out = np.empty((3, a.shape[1], b.shape[1], c.shape[1]), dtype=np.float32)
    for k in range(c.shape[1]):
        m = c[:, k] > 0
        am, bm, rm = a[m], b[m], r[m, None]
        out[0, :, :, k] = am.T @ bm
        out[1, :, :, k] = am.T @ (bm * rm)
        out[2, :, :, k] = am.T @ (bm * rm * rm)
    return out


def passing(parts):
    """Needs 150+ bets, 30+ and a profit in each of the three search seasons, and z of 2+."""
    n, p, q = sum(parts)
    ok = n >= 150
    for x in parts:
        ok &= (x[0] >= 30) & (x[1] > 0)
    return ok, p / np.sqrt(np.maximum(q, 1))


def run():
    DIR.mkdir(parents=True, exist_ok=True)
    d = prepare()
    save = d[(d.home == 1) & (d.day >= START)]
    cols = {
        "season": "season", "day": "date", "away_display_name": "away", "home_display_name": "home",
        "away_score": "away_score", "home_score": "home_score", "neutral_site": "neutral",
        "conference_competition": "conference_game", "away_line": "away_spread", "home_line": "home_spread",
        "away_spread_odds": "away_spread_odds", "home_spread_odds": "home_spread_odds",
        "away_moneyline": "away_ml", "home_moneyline": "home_ml", "total": "total", "game_id": "espn_id",
    }
    save[list(cols)].set_axis(list(cols.values()), axis=1).to_csv(DIR / "games_2024_2026.csv", index=False)
    print("saved", len(save), "games,", int(save.home_line.notna().sum()), "with spreads", flush=True)

    d.to_parquet(DIR / "team_rows.parquet")
    with ProcessPoolExecutor(2) as pool:
        tables = list(pool.map(evaluate, ("ats", "ml")))
    for _, text in tables:
        print(text)
    pd.concat(t for t, _ in tables).to_csv(DIR / "trends_found.csv", index=False, float_format="%.4f")


def evaluate(market):
    """Search one market. Returns the rules that passed and a printable report."""
    d = pd.read_parquet(DIR / "team_rows.parquet")
    text = []
    names, own, cnames, ctx = conditions(d)
    own, ctx = own.astype(np.float32), ctx.astype(np.float32)
    flip = np.arange(len(d)).reshape(-1, 2)[:, ::-1].ravel()
    opp = own[flip]
    season, day = d.season.to_numpy(), d.day.to_numpy()
    look = (day >= START) & (day <= END)
    windows = [look & (season == s) for s in (2023, 2024, 2025)]
    before, now = day < START, season == 2026
    rng = np.random.default_rng(7)
    ok = usable(d, market)
    result = (d.cover if market == "ats" else d.margin).to_numpy()
    net = np.where(ok, returns(d, market, result), 0.0).astype(np.float32)
    parts = [totals(own, opp, ctx, net, ok & w) for w in windows]
    good, z = passing(parts)
    found = np.argwhere(good & (z >= 2))
    old, new = totals(own, opp, ctx, net, ok & before), totals(own, opp, ctx, net, ok & now)
    rows = []
    for i, j, k in found:
        n, p, _ = sum(parts)[:, i, j, k]
        rows.append(dict(
            market=market, team=names[i], opponent=names[j], spot=cnames[k], bets=int(n), profit=p, roi=p / n,
            z=z[i, j, k], old_bets=int(old[0, i, j, k]), old_profit=old[1, i, j, k],
            now_bets=int(new[0, i, j, k]), now_profit=new[1, i, j, k],
        ))
    t = pd.DataFrame(rows).sort_values("z", ascending=False)
    t["old_roi"], t["now_roi"] = t.old_profit / t.old_bets, t.now_profit / t.now_bets
    t["holds_up"] = (t.old_profit > 0) & (t.now_profit > 0)

    # The same search on results drawn from the prices alone, so every rule found is luck.
    o = other(d)
    fair = np.full(len(d), 0.5) if market == "ats" else ((1 / d.ml) / (1 / d.ml + 1 / o.ml)).to_numpy()
    push = result == 0
    counts, both, best = [], [], []
    for _ in range(SHUFFLES):
        draw = np.repeat(rng.random(len(d) // 2), 2)
        first = draw < np.repeat(fair[::2], 2)
        fake = np.where(np.arange(len(d)) % 2 == 0, first, ~first) * 2.0 - 1
        fake[push] = 0
        r = np.where(ok, returns(d, market, fake), 0.0).astype(np.float32)
        g, zz = passing([totals(own, opp, ctx, r, ok & w) for w in windows])
        hit = g & (zz >= 2)
        counts.append(hit.sum())
        best.append(zz[g].max() if g.any() else 0)
        a, b = totals(own, opp, ctx, r, ok & before)[1], totals(own, opp, ctx, r, ok & now)[1]
        both.append((hit & (a > 0) & (b > 0)).sum())
    tested = int((sum(parts)[0] >= 150).sum())
    text.append(f"\n{market}: {tested} rules with 150+ bets, {len(t)} passed, {int(t.holds_up.sum())} held up in both checks")
    text.append(f"  luck alone: passed median {np.median(counts):.0f}, 90% {np.quantile(counts, .9):.0f}; "
          f"held up median {np.median(both):.0f}, 90% {np.quantile(both, .9):.0f}")
    text.append(f"  best z {t.z.max():.2f}; luck alone median {np.median(best):.2f}, 90% {np.quantile(best, .9):.2f}")
    for label, x in (("2018-Dec 2023", "old"), ("2026-27", "now")):
        text.append(f"  passed rules in {label}: {(t[x + '_profit'] > 0).mean():.0%} profitable, "
              f"pooled ROI {t[x + '_profit'].sum() / t[x + '_bets'].sum():+.1%}")
    show = ["team", "opponent", "spot", "bets", "roi", "z", "old_bets", "old_roi", "now_bets", "now_roi"]
    text.append(t[show].head(12).round(3).to_string(index=False))
    text.append("held up:")
    text.append(t[t.holds_up][show].head(12).round(3).to_string(index=False))
    return t, "\n".join(text)


if __name__ == "__main__":
    run()
