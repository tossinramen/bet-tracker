"""Fixed rule diagnostics. No alert connections, orders or production modifications."""

import json
from itertools import combinations
import numpy as np
import pandas as pd
from .walk_audit import OUT, SPECS, history, portfolio
from .download import CACHE
from .search import match
from .markets import grade, metrics, picks
from .conditions import conditions
from .nba_more import extended
from .games import other
from .run import week
from signals.nba_trends import RULES
from .null_audit import draws, reference


def save(name, rows):
    df = pd.DataFrame(rows)
    df.to_csv(OUT / f"{name}.csv", index=False, encoding="utf-8-sig")
    return df


def bootstrap(slate, x, b=None):
    # Paired resampling of whole Thu-Wed weeks separately in each season.
    rng = np.random.default_rng(94061)
    weeks = week(slate.day)
    u = np.unique(weeks)
    season = slate.groupby(weeks).season.first().to_numpy()

    def block(t):
        return (
            t.groupby(week(t.day))[["net", "units"]]
            .sum()
            .reindex(u, fill_value=0)
            .to_numpy()
        )

    z = block(x) if b is None else np.column_stack([block(x), block(b)])
    draws = np.zeros((20000, z.shape[1]))
    for y in np.unique(season):
        a = z[season == y]
        draws += rng.multinomial(len(a), np.ones(len(a)) / len(a), size=len(draws)) @ a
    net, risk = draws[:, :2].T
    roi = net / np.where(risk > 0, risk, np.nan)
    lo, hi = np.nanquantile(roi, [0.025, 0.975])
    out = dict(weeks=len(u), roi_lo=lo, roi_hi=hi)
    if b is not None:
        base, stake = draws[:, 2:].T
        diff = roi - base / np.where(stake > 0, stake, np.nan)
        out.update(
            delta=x.net.sum() - b.net.sum(),
            equal_risk=x.net.sum() * b.units.sum() / x.units.sum() - b.net.sum(),
            delta_roi=x.net.sum() / x.units.sum() - b.net.sum() / b.units.sum(),
            diff_lo=np.nanquantile(diff, 0.025),
            diff_hi=np.nanquantile(diff, 0.975),
            adj_lower=np.nanquantile(diff, 0.05 / 34),
        )
    return out


def costs(x):
    """Remove whole team exposures and entire months, keep original timing and sizes."""
    m = metrics(x)
    if not len(x):
        return m
    money = x.groupby(x.day.str[:7]).net.sum()
    teams = pd.concat([x.groupby(k).net.sum() for k in ["team", "opp"]], axis=1).sum(1)
    years = x.groupby("season").net.sum()
    return dict(
        **m,
        ex5=x.net.sum() - x.net.nlargest(5).clip(lower=0).sum(),
        top_team=teams.idxmax(),
        ex_team=m["net"] - teams.max(),
        best_month=money.idxmax(),
        ex_month=m["net"] - money.max(),
        best_year=years.idxmax(),
        ex_year=m["net"] - years.max() if len(years) > 1 else np.nan,
        positive_months=int((money > 0).sum()),
        months=len(money),
        flat_net=(x.net / x.units).sum(),
        payout90=(x.net - 0.1 * x.net.clip(lower=0)).sum(),
    )


def summarize(d, x, market, boot=False):
    row = costs(x)
    if market == "ats":
        margin = d.loc[x.index, "cover"].to_numpy()
        for point, key in [(0.5, "half_worse"), (1, "point_worse")]:
            row[key] = np.sum(
                np.where(margin > point, x.odds - 1, np.sign(margin - point)) * x.units
            )
    if boot and len(x):
        row.update(bootstrap(d, x))
    return row


def fixed(sport, d, market):
    if market == "poly":
        rules = json.loads((CACHE / "nfl_transfer.json").read_text())
        return {f"X{i+1}": " & ".join(r) for i, r in enumerate(rules)}, conditions(
            d, sport, market
        )
    if sport == "nba":
        base, new = extended(d)
        return RULES, {**base, **new}
    if sport == "nfl":
        chosen = pd.read_csv(CACHE / "nfl_ats_leaders.csv").query("selected").rule
        return {f"F{i+1}": s for i, s in enumerate(chosen)}, conditions(
            d, sport, market
        )
    o = other(d)
    return {
        "slump": "home & opp won 1 of 4 & avg 4+",
        "back-to-back": "home & opp back to back & visitor dog",
    }, dict(conditions(d, sport, market), **{"visitor dog": o.ml > d.ml})


def variants(sport, d, market):
    o = other(d)
    common = [
        ("better record", d.avg_win - o.avg_win, ">", [-0.025, 0.025]),
        ("opp winning", o.avg_win, ">", [0.45, 0.55]),
        ("opp losing", o.avg_win, "<", [0.45, 0.55]),
        ("opp off close game", o.prev_margin.abs(), "<=", [2, 4]),
    ]
    if sport == "nba":
        g = d.groupby(["team", "season"])
        prev = g.cover.shift()
        last5 = lambda x: g[x].transform(lambda a: a.shift().rolling(5).mean())
        prob = o.ml / (d.ml + o.ml)
        common += [
            ("better defense", o.allowed - d.allowed, ">", [-1, 1, 2]),
            ("near even", (prob - 0.5).abs(), "<=", [0.03, 0.04, 0.06, 0.075]),
            ("total <=220", d.total, "<=", [215, 217.5, 222.5, 225]),
            ("total 230+", d.total, ">=", [225, 227.5, 232.5, 235]),
            ("opp win pct <=.35", o.avg_win, "<=", [0.30, 0.325, 0.375, 0.40]),
            ("5g ATS margin 4+", last5("cover"), ">=", [2, 3, 5, 6]),
            ("opp failed ATS", other(prev), "<", [-2, 2]),
            ("opp covered", other(prev), ">", [-2, 2]),
            ("off 17+ turnovers", d.prev_giveaways, ">=", [15, 16, 18, 19]),
            ("favorite", prob, ">", [0.48, 0.52, 0.55]),
            ("margin better by 5+", d.avg_margin - o.avg_margin, ">=", [3, 4, 6, 7]),
            ("spread within 3", d.handicap.abs(), "<=", [2, 2.5, 3.5, 4]),
            ("5g allowed <110", last5("allowed_score"), "<", [105, 108, 112, 115]),
            ("both rested", pd.Series(np.minimum(d.rest, o.rest)), ">=", [1, 3]),
            ("less rest", o.rest - d.rest, ">=", [0, 2]),
            ("losing", d.avg_win, "<", [0.45, 0.55]),
            ("won 3+ of 4", d.last4, ">=", [2, 4]),
            ("fewer turnovers", o.avg_giveaways - d.avg_giveaways, ">", [-0.5, 0.5]),
            ("lost last 2", d.prev_margin, "<", [0]),
            (
                "lost last 2",
                g.win.transform(lambda x: x.shift().rolling(3).sum()),
                "==",
                [0],
            ),
        ]
    elif sport == "nfl":
        prob = d.price if market == "poly" else o.ml / (d.ml + o.ml)
        common += [
            ("early", d.week, "<=", [4, 5, 7, 8]),
            ("dog", prob, "<", [0.45, 0.48, 0.52]),
            ("opp avg pass 240+", o.avg_passing_yards, ">=", [230, 235, 245, 250]),
            (
                "opp pass allowed <=-.1",
                o.pass_allowed,
                "<=",
                [-0.15, -0.125, -0.075, -0.05],
            ),
            ("opp pass allowed <0", o.pass_allowed, "<", [-0.025, 0.025]),
            ("pass EPA >=.1", d.pass_rate, ">=", [0.05, 0.075, 0.125, 0.15]),
            ("opp pass EPA <0", o.pass_rate, "<", [-0.025, 0.025]),
            ("better pass EPA", d.pass_rate - o.pass_rate, ">", [-0.025, 0.025]),
            ("opp allowed 28+", o.prev_allowed, ">=", [24, 31]),
            ("opp scored 28+", o.prev_score, ">=", [24, 31]),
            ("opp allowed <14", o.prev_allowed, "<", [11, 17]),
            ("allowed <14", d.prev_allowed, "<", [11, 17]),
            ("opp avg allowed <21", o.allowed, "<", [19, 20, 22, 23]),
            ("opp avg 24+", o.avg_score, ">=", [22, 23, 25, 26]),
            ("opp off big win", o.prev_margin, ">=", [10, 17]),
            ("win pct >=.65", d.avg_win, ">=", [0.60, 0.70]),
            ("losing", d.avg_win, "<", [0.45, 0.55]),
            ("opp gave away 0", o.prev_giveaways, "<=", [1]),
            ("spread <=3 abs", d.handicap.abs(), "<=", [2, 2.5, 3.5, 4]),
        ]
    else:
        common += [
            ("avg 4+", d.avg_score, ">=", [3.5, 3.75, 4.25, 4.5]),
            ("opp won 1 of 4", o.last4, "==", [0, 2]),
            ("opp back to back", o.rest, "<=", [2]),
            ("visitor dog", d.ml / (d.ml + o.ml), "<", [0.45, 0.475, 0.525, 0.55]),
        ]
    import operator

    for k, x, op, values in common:
        for v in values:
            yield k, op + str(v), {
                ">": operator.gt,
                ">=": operator.ge,
                "<": operator.lt,
                "<=": operator.le,
                "==": operator.eq,
            }[op](x, v)


def families(sport, d, market, outputs):
    name = sport + "_" + market
    rules, flags = fixed(sport, d, market)
    available = grade(d, market).eligible.to_numpy()
    if market == "poly":
        available &= (d.bot_units + other(d.bot_units)).eq(0).to_numpy()
    recent = d.season.ge(2025).to_numpy()
    masks = {k: match(flags, r.split(" & ")) for k, r in rules.items()}
    take = lambda m: picks(d, market, m & available & recent)
    all_votes = portfolio(list(masks.values()))
    sample = take(all_votes)
    if sport == "nba":
        expected = pd.read_csv(CACHE / "nba_paper_picks.csv", dtype={"game_id": str})
        assert set(zip(sample.game_id, sample.team)) == set(
            zip(expected.game_id, expected.team)
        )
        assert np.isclose(sample.net.sum(), expected.net.sum())
    if market == "poly":
        assert len(sample) == 124 and np.isclose(sample.net.sum(), 28.317258704136922)
    if sport == "nfl" and market == "ats":
        prior = pd.read_csv(CACHE / "nfl_book_picks.csv").query(
            "market=='ats' and strategy=='basket' and season>=2025"
        )
        assert len(sample) == len(prior) and np.isclose(
            sample.net.sum(), prior.net.sum()
        )
    ids = {}
    for k, m in {**masks, "Portfolio": all_votes}.items():
        x = take(m)
        ids[k] = set(x.game_id)
        record = dict(
            group=name,
            rule=k,
            text=rules.get(k, "Majority, ties pass"),
            **summarize(d[recent], x, market, True),
        )
        hist = picks(d, market, m & available)
        for year, z in hist.groupby("season"):
            outputs["season"].append(
                dict(group=name, rule=k, season=year, **metrics(z))
            )
            if year >= 2025:
                record[f"net{year}"] = z.net.sum()
        if k in rules:
            without = take(portfolio([v for label, v in masks.items() if k != label]))
            record.update(
                marginal_net=sample.net.sum() - without.net.sum(),
                without=without.net.sum(),
            )
        outputs["fixed"].append(record)
    groups = [{k} for k in rules]
    for k, l in combinations(rules, 2):
        common = ids[k] & ids[l]
        overlap = (
            len(common) / min(len(ids[k]), len(ids[l]))
            if min(len(ids[k]), len(ids[l]))
            else 0
        )
        same = int((masks[k] & masks[l] & recent & available).sum())
        a = masks[k].reshape(-1, 2).any(axis=1)
        b = masks[l].reshape(-1, 2).any(axis=1)
        use = (recent & available).reshape(-1, 2).any(axis=1)
        outputs["overlap"].append(
            dict(
                group=name,
                rule=k,
                other=l,
                shared=len(common),
                same=same,
                opposite=len(common) - same,
                overlap=overlap,
                phi=np.corrcoef(a[use], b[use])[0, 1],
            )
        )
        if overlap >= 0.4:
            merge = set.union(*(part for part in groups if k in part or l in part))
            groups = [g for g in groups if not (merge & g)] + [merge]
    cluster = take(
        portfolio([portfolio([masks[k] for k in group]) for group in groups])
    )
    outputs["clusters"].append(
        dict(
            group=name,
            n=len(groups),
            clusters=" | ".join(", ".join(sorted(s)) for s in groups),
            original=sample.net.sum(),
            **metrics(cluster),
        )
    )
    for flag, cut, replacement in variants(sport, d, market):
        for k, r in rules.items():
            parts = r.split(" & ")
            if flag not in parts:
                continue
            m = match({**flags, flag: replacement}, parts)
            x = take(m)
            agg = take(portfolio(list({**masks, k: m}.values())))
            outputs["thresholds"].append(
                dict(
                    group=name,
                    rule=k,
                    feature=flag,
                    alternative=(
                        ("lost last game" if cut == "<0" else "lost last three")
                        if flag == "lost last 2"
                        else cut.replace("==", "exactly ")
                    ),
                    bets=len(x),
                    net=x.net.sum(),
                    roi=x.net.mean(),
                    net25=x[x.season == 2025].net.sum(),
                    net26=x[x.season == 2026].net.sum(),
                    portfolio=agg.net.sum(),
                )
            )
    return all_votes & available


def slate_checks(sport, d):
    assert d.game_id.eq(other(d.game_id)).all() and d.team.eq(other(d.opp)).all()
    assert not d.duplicated(["team", "day"]).any()
    assert d.day.is_monotonic_increasing and d.home.iloc[::2].eq(0).all()
    group = d.groupby(["team", "season"])
    assert group.cumcount().eq(d.n).all()
    checks = 0
    for prefix in ["prev_", "avg_"]:
        for key in d:
            if not key.startswith(prefix):
                continue
            k = key[len(prefix) :]
            if k == "allowed":
                k = "allowed_score"
            if k not in d:
                continue
            if sport == "nba" and k == "cover":
                continue
            lag = group[k].shift()
            if prefix == "avg_":
                v = lag.groupby([d.team, d.season])
                lag = v.cumsum() / v.cumcount()
            np.testing.assert_allclose(
                d[key], lag, equal_nan=True, atol=1e-8, err_msg=key
            )
            checks += 1
    return dict(
        sport=sport,
        games=len(d) // 2,
        lagged_fields=checks,
        last=d.day.max(),
        start=d.day.min(),
    )


def rolling(key, d, market, out):
    files = [OUT / f"fold_{key}_{year}" for year in range(2023, 2027)]
    x = pd.concat(
        [pd.read_csv(f.with_suffix(".csv"), dtype={"game_id": str}) for f in files]
    )
    assert x.game_id.is_unique
    # Locate rows by actual day and team. Regrade all timed tickets from the source.
    idx = d.set_index(["day", "team"]).index.get_indexer(
        x.set_index(["day", "team"]).index
    )
    assert min(idx) >= 0 and len(set(idx)) == len(idx)
    x.index = idx
    gr = grade(d, market)
    np.testing.assert_allclose(x.net, gr.net.loc[idx])
    for f in files:
        fold = json.loads(f.with_suffix(".json").read_text())
        rules = fold.pop("rules")
        out["folds"].append(fold)
        out["walk_rules"].extend(
            dict(method=key, year=fold["test"], rank=j, rule=r)
            for j, r in enumerate(rules, 1)
        )
        assert fold["train_end"] < fold["test"] - 1
    result = summarize(d[d.season >= 2023], x, market, True)
    # One game, one paired market-implied outcome. Simulate the held-out tickets conditionally.
    sides = np.array(idx) ^ 1
    p = d.loc[sides, market].to_numpy() / (
        d.loc[sides, market].to_numpy() + x.odds.to_numpy()
    )
    rng = np.random.default_rng(799)
    trials = np.zeros(20001)
    for i in range(0, len(p), 80):
        prob = p[i : i + 80, None]
        actual = x.iloc[i : i + 80]
        win = rng.random((len(prob), len(trials))) < prob
        trials += (
            (win * actual.odds.to_numpy()[:, None] - 1)
            * (actual.result.to_numpy()[:, None] != 0)
        ).sum(0)
    trials[0] = x.net.sum()
    test = reference(key, trials)
    out["walk_null"].append(test)
    out["rolling"].append(
        dict(
            method=key,
            **result,
            p_market=test["fraction_at_least"],
            adjusted=min(1, 6 * test["fraction_at_least"]),
        )
    )


def comparison(sport, d, market, mask, x, out):
    # Always pair on the same dated games with the same teams and final scores.
    lookup = x.set_index(["day", "team"])
    z = lookup.reindex(d.set_index(["day", "team"]).index)
    z.index = d.index
    keep = z.margin.notna() & d[market].notna()
    assert np.all(keep == other(keep))
    assert (d.margin[keep] == z.margin[keep]).all()
    base = picks(d, market, keep & z.bot_units.gt(0))
    fixed_bets = picks(d, market, keep & mask)
    # Same price test on the bot's sides using rolling selections recorded before games.
    for key in ["nba_extended", "nba_ats"] if sport == "nba" else [f"{sport}_{market}"]:
        saved = pd.concat(
            [pd.read_csv(OUT / f"fold_{key}_{yr}.csv") for yr in (2025, 2026)]
        )
        ids = pd.MultiIndex.from_frame(saved[["day", "team"]])
        use = pd.MultiIndex.from_frame(d[["day", "team"]]).isin(ids)
        plays = [(key + " rolling", picks(d, market, use & keep))]
        if key != "nba_ats":
            plays.append((sport + " fixed", fixed_bets))
        for label, active in plays:
            out["same_market"].append(
                dict(
                    method=label,
                    market=market,
                    games=keep.sum() // 2,
                    bot_n=len(base),
                    bot_net=base.net.sum(),
                    bot_roi=base.net.mean(),
                    **metrics(active),
                    **bootstrap(d[keep], active, base),
                )
            )
    b = pd.read_csv(CACHE / f"{sport}_exchange_picks.csv", dtype={"game_id": str})
    for year in [2025, 2026, "Both"]:
        slate = x if year == "Both" else x[x.season == year]
        bets = b if year == "Both" else b[b.season == year]
        bot = bets[bets.strategy == "bot"]
        for strategy in ["bot", "bot+transfer", "bot+basket"]:
            t = bets[bets.strategy == strategy]
            assert t.game_id.is_unique
            out["exchange"].append(
                dict(
                    sport=sport,
                    period=year,
                    strategy=strategy,
                    **costs(t),
                    **bootstrap(slate, t, bot),
                )
            )
        flat = bot.copy()
        flat["net"] = flat.net / flat.units
        flat["units"] = 1
        out["sizing"].append(
            dict(
                sport=sport,
                period=year,
                actual_units=bot.units.sum(),
                actual_roi=bot.net.sum() / bot.units.sum(),
                flat_roi=flat.net.mean(),
                flat_net=flat.net.sum(),
                n=len(flat),
                **bootstrap(slate, bot, flat),
            )
        )


def random_screen(sport, d, market, out):
    # Simulate winners jointly for the actual market across validated rule families.
    eligible = grade(d, market).eligible
    d = d[d.season.ge(2025) & eligible & other(eligible)].reset_index(drop=True)
    gr = grade(d, market)
    simulated, mean, var = draws(d, market, 5001, np.random.default_rng(11638))
    rules, flags = fixed(sport, d, market)
    arena = []
    if sport == "nfl":
        sheet = pd.read_csv(CACHE / "nfl_ats_leaders.csv")
        arena = [
            match(flags, k.split(" & "))
            for k in sheet.query("validation_n>=30 and validation_stress>0").rule
        ]
    else:
        o = other(d)
        for n in range(5):
            for goals in [3, 3.25, 3.5, 3.75, 4, 4.25, 4.5]:
                arena.append(
                    ((d.home == 1) & (o.last4 == n) & (d.avg_score >= goals)).to_numpy()
                )
        for rest in [1, 2, 3]:
            for price in [0.4, 0.45, 0.475, 0.5, 0.525, 0.55, 0.6]:
                arena.append(
                    (
                        (d.home == 1)
                        & (o.rest == rest)
                        & (d.ml / (d.ml + o.ml) < price)
                    ).to_numpy()
                )
    masks = [match(flags, r.split(" & ")) for r in rules.values()]
    from scipy.sparse import csr_matrix

    mat = csr_matrix(np.stack([*masks, portfolio(masks), *arena]), dtype=float)
    pnl = mat @ simulated
    z = (pnl - (mat @ mean)[:, None]) / np.sqrt(np.maximum(mat @ var, 1.0e-8))[:, None]
    top = z.max(0)
    for i, label in enumerate([*rules, "Portfolio"]):
        out["families_null"].append(
            dict(
                sport=sport,
                rule=label,
                alternatives=len(arena),
                **reference(label, pnl[i]),
                adjusted=(top >= z[i, 0] - 1e-8).mean(),
            )
        )


def run():
    from collections import defaultdict

    out = defaultdict(list)
    for sport, market in [("nba", "ats"), ("nfl", "ats"), ("nhl", "ml")]:
        d = history(sport, market)
        out["quality"].append(slate_checks(sport, d))
        x = pd.read_parquet(CACHE / f"{sport}_matched.parquet")
        for key in SPECS:
            if key.startswith(sport):
                rolling(key, d, "ml" if key.endswith("ml") else "ats", out)
        mask = families(sport, d, market, out)
        if sport == "nfl":
            families(sport, x, "poly", out)
        if sport != "nba":
            random_screen(sport, d, market, out)
        comparison(sport, d, market, mask, x, out)
        for name, rows in out.items():
            save(name, rows)
        print(sport, "complete", flush=True)
    print(
        pd.DataFrame(out["rolling"])[
            ["method", "bets", "net", "roi", "roi_lo", "roi_hi", "p_market"]
        ].round(4)
    )


if __name__ == "__main__":
    run()
