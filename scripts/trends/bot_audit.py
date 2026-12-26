"""Existing exchange decisions, cutoffs, market null and later trade sensitivity."""

import json
from pathlib import Path
import numpy as np
import pandas as pd
from signals.markets import cost
from signals.moneyline import MIN_ODDS
from scripts import backtest_nfl
from .download import CACHE, ROOT
from .robust_audit import bootstrap, costs, save
from .null_audit import reference
from .markets import picks

ARCHIVE = ROOT.parent / "bet-research/strategy"


def checkpoints(sport):
    rows = []
    if sport == "nfl":
        for games in backtest_nfl.load().values():
            for day, g, raw, _ in games:
                for i, team in enumerate(g["teams"]):
                    p = raw["price_5"]
                    rows.append(
                        dict(day=day.isoformat(), team=team, p5=1 - p if i else p)
                    )
    if sport == "nba":
        frame = pd.read_csv(ARCHIVE / "checkpoints.csv")
        frame = frame[frame.mins == 5]
        for t in frame.itertuples():
            teams = t.slug.upper().split("-")[1:3]
            day = (
                pd.Timestamp(t.start, unit="s", tz="UTC")
                .tz_convert("America/New_York")
                .date()
                .isoformat()
            )
            for i, team in enumerate(teams):
                rows.append(
                    dict(day=day, team=team, p5=t.price if i == t.side else 1 - t.price)
                )
    if sport == "nhl":

        def load(name):
            with (ARCHIVE / f"{name}.jsonl").open(encoding="utf8") as f:
                return {r["slug"]: r for r in map(json.loads, f)}

        poly = load("nhl_poly") | load("nhl_poly_extra")
        kal = load("nhl_kal")
        index = json.loads((ARCHIVE / "nhl_extended.json").read_bytes())
        aliases = {
            "CAL": "CGY",
            "LAS": "VGK",
            "MON": "MTL",
            "NJ": "NJD",
            "SJ": "SJS",
            "TB": "TBL",
            "UTAH": "UTA",
        }
        for slug in sorted(poly.keys() & kal.keys()):
            feeds = [poly[slug], kal[slug]]

            def shot(feed, minute):
                v = feed["shots"].get(str(minute))
                return v if v and v[1] <= 21600 and v[2] >= 15 else None

            for i, code in enumerate(slug.upper().split("-")[1:3]):
                late = shot(poly[slug], 5)
                r = dict(
                    team=aliases.get(code, code),
                    day=index[slug]["day"],
                    p5=(1 - late[0] if i else late[0]) if late else np.nan,
                )
                for m in (60, 20):
                    a, b = [shot(feed, m) for feed in feeds]
                    if not a or not b or not sum(a[3:5]):
                        continue
                    p, k = [1 - v[0] if i else v[0] for v in [a, b]]
                    if not (0 < p < 0.98 and 0 < k < 0.98):
                        continue
                    r[f"price{m}"] = p
                    r[f"flow{m}"] = a[3 + i] / sum(a[3:5])
                    r[f"move{m}"] = min(
                        (v[0] - f["op"]) * (1 - 2 * i) for v, f in zip((a, b), feeds)
                    )
                rows.append(r)
    return pd.DataFrame(rows).drop_duplicates(["day", "team"], keep=False)


def variants(s, x):
    if s == "nhl":
        for a, b, k in [
            (0.03, 0.02, 0.60),
            (0.02, 0.02, 0.60),
            (0.04, 0.02, 0.60),
            (0.03, 0.01, 0.60),
            (0.03, 0.03, 0.60),
            (0.03, 0.02, 0.55),
            (0.03, 0.02, 0.65),
        ]:
            take = (x.move60 >= a - 1e-9) & (x.flow60 < k)
            later = (
                (x.move20 >= b - 1e-9)
                & (x.flow20 >= k)
                & ~take.groupby(x.game_id).transform("any")
            )
            yield f"T60 {a:.0%} T20 {b:.0%} share {k:.0%}", take.astype(
                int
            ) * 2 + later.astype(int), x.price60.where(take, x.price20)
    else:
        m = 0.04 if s == "nba" else 0.05
        cuts = [
            (m, 0.4, 0.8),
            (m + 0.01, 0.4, 0.8),
            (m + 0.02, 0.4, 0.8),
            (m, 0.35, 0.8),
            (m, 0.45, 0.8),
            (m, 0.4, 0.75),
            (m, 0.4, 0.85),
        ]
        if s == "nfl":
            cuts.append((0.04, 0.4, 0.8))
        for move, low, high in cuts:
            use = (
                (x.move >= move - 1e-9)
                & (x.price > 0.02)
                & (x.price < 0.98)
                & (cost(x.price + 0.01, 0.05) <= 1 / MIN_ODDS)
            )
            units = (
                x.share.lt(low).astype(int) * 2 + x.share.ge(high).astype(int)
            ) * use
            yield f"move {move:.0%} shares {low:.0%}/{high:.0%}", units, x.price


def run():
    rules, late, tests = [], [], []
    for sport in ["nba", "nfl", "nhl"]:
        x = pd.read_parquet(CACHE / f"{sport}_matched.parquet").merge(
            checkpoints(sport), on=["day", "team"], how="left", validate="1:1"
        )
        print(sport, len(x), x.p5.count())
        for i, (key, u, p) in enumerate(variants(sport, x)):
            q = x[u > 0].copy()
            q["units"] = u.loc[q.index]
            q["net"] = (
                (q.margin > 0) / cost(p.loc[q.index] + 0.01, 0.05) - 1
            ) * q.units
            assert q.game_id.is_unique
            if not i:
                base = picks(x, "bot")
                assert q.index.equals(base.index), (
                    sport,
                    q.index.symmetric_difference(base.index),
                )
                np.testing.assert_allclose(q.net, base.net, atol=0.00001)
            rules.append(
                dict(
                    sport=sport,
                    cutoff=key,
                    original=i == 0,
                    n=len(q),
                    stake=q.units.sum(),
                    net=q.net.sum(),
                    roi=q.net.sum() / q.units.sum(),
                    year25=q.net[q.season == 2025].sum(),
                    year26=q.net[q.season == 2026].sum(),
                )
            )
        for label, mask in [
            ("Bot", x.bot_units > 0),
            ("NFL extras", x.bot_units.eq(0)),
        ]:
            if label != "Bot":
                if sport != "nfl":
                    continue
                adds = pd.read_csv(CACHE / "nfl_additions.csv")
                mask = pd.MultiIndex.from_frame(x[["day", "team"]]).isin(
                    pd.MultiIndex.from_frame(adds[["day", "team"]])
                )
            q = x[mask].copy()
            prob = q.bot_price if label == "Bot" else q.price
            q["units"] = q.bot_units if label == "Bot" else 1
            q["odds"] = q.bot if label == "Bot" else q.poly
            q["net"] = ((q.margin > 0) * q.odds - 1) * q.units
            rng = np.random.default_rng(209)
            wins = rng.random((len(q), 20001)) < prob.to_numpy()[:, None]
            null = (
                (wins * q.odds.to_numpy()[:, None] - 1) * q.units.to_numpy()[:, None]
            ).sum(0)
            null[0] = q.net.sum()
            tests.append(dict(sport=sport, **reference(label, null), **bootstrap(x, q)))
            for period, t in [("Both", q), *q.groupby("season")]:
                k = t[t.p5.between(0.001, 0.999)].copy()
                late.append(
                    dict(
                        sport=sport,
                        strategy=label,
                        period=period,
                        tickets=len(t),
                        paired=len(k),
                        risk=k.units.sum(),
                        original=k.net.sum(),
                        paid_drift_cents=np.average(
                            100 * (k.p5 - 1 / k.odds), weights=k.units
                        ),
                        raw_move_cents=np.average(
                            100 * (k.p5 - prob.loc[k.index]), weights=k.units
                        ),
                        later_net=(
                            ((k.margin > 0) / cost(k.p5 + 0.01, 0.05) - 1) * k.units
                        ).sum(),
                    )
                )
    t = save("bot_sim", tests)
    t["adjusted"] = np.minimum(t.fraction_at_least * len(t), 1)
    save("bot_sim", t)
    print(t.round(4).to_string(index=False))
    print(save("late", late).query("period=='Both'").round(3).to_string(index=False))
    print(save("bot_thresholds", rules).round(3).to_string(index=False))


if __name__ == "__main__":
    run()
