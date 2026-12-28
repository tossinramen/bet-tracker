"""Test the supplied claims, the frozen NBA ballot and a limited search on older games."""

from itertools import product

import numpy as np
import pandas as pd

from signals import nba_trends
from .games import other
from .markets import grade, metrics, picks
from .situation_data import CACHE, OUT, college, nfl, nhl


def football(d):
    """Return raw matches. The named team is always the subject of the claim."""
    reg = d.game_type.eq("REG")
    o = other(d)
    dak = (
        (d.season >= 2016)
        & d.qb.eq("Dak Prescott")
        & d.team.eq("DAL")
        & d.div_game.eq(0)
        & (o.avg_win > 0.5)
    )
    road = (
        (d.season >= 2011)
        & d.home.eq(0)
        & d.prev_home.eq(0)
        & d.prev_weekday.eq("Monday")
        & (d.rest < 7)
    )
    night = (
        road
        & (d.prev_gametime >= "18:00")
        & d.location.eq("Home")
        & d.prev_location.eq("Home")
    )
    weak = (d.season >= 2022) & (d.rest < o.rest) & (d.last4 <= 1) & (o.avg_win > 0.60)
    loss = (d.prev_margin <= -17) & (d.week == d.prev_week + 1)
    rebound = loss & (d.prev_handicap < -3)
    high = (d.season >= 2022) & (o.prev_score >= 28)
    defense = high & (o.pass_allowed <= -0.10)
    for name, mkt, mask in [
        ("Dak vs winning nondivision", "ats", dak),
        ("Road after road MNF", "ml", night),
        ("Less rest, <=1 of 4 vs >.600", "ml", weak),
        ("Lost by 17+ as >3 favorite", "ats", rebound),
        ("Vs 28+ and pass EPA <= -0.10", "ats", defense),
    ]:
        yield "Claim", name, mkt, mask & reg
        yield "Variant", name + " incl playoffs", mkt, mask
    yield "Variant", "Dak outright", "ml", dak & reg
    yield "Variant", "Dak on road", "ats", dak & reg & d.home.eq(0)
    yield "Variant", "Road after any Monday, listed sides", "ml", road & reg
    yield "Variant", "Less rest, <=1 of 4 vs >=.600", "ml", reg & (d.season >= 2022) & (
        d.rest < o.rest
    ) & (d.last4 <= 1) & (o.avg_win >= 0.6)
    yield "Variant", "Lost by 17+ as >=3 favorite", "ats", reg & loss & (
        d.prev_handicap <= -3
    )
    yield "Variant", "Lost by 17+ as >3 favorite incl byes", "ats", reg & (
        d.prev_margin <= -17
    ) & (d.prev_handicap < -3)
    for cutoff in (-0.05, -0.15, -0.20):
        yield "Variant", f"Vs 28+ and pass EPA <= {cutoff:.2f}", "ats", reg & high & (
            o.pass_allowed <= cutoff
        )
    yield "Variant", "Own pass EPA <= -0.10 vs 28+", "ats", reg & high & (
        d.pass_allowed <= -0.1
    )
    yield "Variant", "Vs 28+ and EPA <= -0.10 after 5", "ats", reg & defense & (
        o.n >= 5
    )


def hockey(d):
    for cutoff, games in [
        (3.5, 5),
        (3.25, 5),
        (3.75, 5),
        (4, 5),
        (3.5, 1),
        (3.5, 10),
        (4, 1),
    ]:
        mask = (d.prev_margin < 0) & (d.n >= games) & (d.avg_score >= cutoff)
        kind = "Claim" if (cutoff, games) == (3.5, 5) else "Variant"
        yield kind, f"Off loss, {cutoff}+ goals after {games}", "ml", mask


def ballot(d):
    """Call the unchanged NBA voting and tie-breaking functions once per game."""
    keys = [*nba_trends.RULES, "Combined"]
    masks = {key: np.zeros(len(d), dtype=bool) for key in keys}
    cols = [
        "allowed",
        "avg_win",
        "avg_margin",
        "rest",
        "avg_giveaways",
        "prev_giveaways",
        "prev_margin",
        "prev_cover",
        "last2",
        "last4",
        "allowed_score5",
        "cover5",
    ]
    histories = d[cols].to_numpy()
    odds, lines, total = d.ml.to_numpy(), d.handicap.to_numpy(), d.total.to_numpy()
    for i in range(0, len(d), 2):
        if not np.isfinite(lines[i]):
            continue
        forms = [nba_trends.NBAForm(*v) for v in histories[i : i + 2]]
        votes = nba_trends.votes(forms, total[i], odds[i : i + 2], lines[i : i + 2])
        for side, rules in enumerate(votes):
            for rule in rules:
                masks[rule][i + side] = True
        pick = nba_trends.choose(votes)
        if pick is not None:
            masks["Combined"][i + pick] = True
    for k, v in masks.items():
        yield "NBA transfer", k, "ats", pd.Series(v, index=d.index)


def grid(d, sport):
    o = other(d)
    common = {
        "off loss": d.prev_margin < 0,
        "off win": d.prev_margin > 0,
        "won <=1 of 4": d.last4 <= 1,
        "won >=3 of 4": d.last4 >= 3,
        "less rest": d.rest < o.rest,
        "more rest": d.rest > o.rest,
    }
    opponent = {
        "vs winning": o.avg_win > 0.5,
        "vs losing": o.avg_win < 0.5,
        "vs >=60%": o.avg_win >= 0.6,
        "vs <=40%": o.avg_win <= 0.4,
        "vs two wins": o.last2 == 2,
        "vs two losses": o.last2 == 0,
    }
    context = {
        "home": d.home == 1,
        "road": d.home == 0,
        "dog": d.ml > o.ml,
        "favorite": d.ml < o.ml,
    }
    eligible = (d.n >= 4) & (o.n >= 4)
    if sport == "NCAAB":
        common.update(
            {
                "off 15+ loss": d.prev_margin <= -15,
                "off 15+ win": d.prev_margin >= 15,
                "missed by 10+": d.prev_cover <= -10,
                "last 5 ATS >=4": d.cover5 >= 4,
                "off 17+ turnovers": d.prev_giveaways >= 17,
                "back to back": d.rest == 1,
            }
        )
        opponent.update(
            {
                "vs 80+ offense": o.avg_score >= 80,
                "vs <65 allowed": o.allowed < 65,
                "vs 15+ win": o.prev_margin >= 15,
                "vs missed ATS": o.prev_cover < 0,
            }
        )
        context.update(
            {
                "conference": d.conference_competition.eq(True),
                "nonconference": d.conference_competition.eq(False),
                "within 3": d.handicap.abs() <= 3,
                "10+ dog": d.handicap >= 10,
                "total <=135": d.total <= 135,
                "total >=150": d.total >= 150,
                "neutral": d.neutral_site,
            }
        )
        context["home"] &= ~d.neutral_site
        context["road"] &= ~d.neutral_site
    elif sport == "NFL":
        eligible &= d.game_type.eq("REG") & (d.season >= 2014)
        common.update(
            {
                "off 14+ loss": d.prev_margin <= -14,
                "off 14+ win": d.prev_margin >= 14,
                "off road": d.prev_home == 0,
                "off favorite loss": (d.prev_handicap < 0) & (d.prev_margin < 0),
                "short rest": d.rest < 7,
            }
        )
        opponent.update(
            {
                "vs 28+ scored": o.prev_score >= 28,
                "vs 14+ win": o.prev_margin >= 14,
                "vs pass EPA allowed <=-0.10": o.pass_allowed <= -0.1,
                "vs <21 allowed": o.allowed < 21,
            }
        )
        context.update(
            {
                "nondivision": d.div_game == 0,
                "division": d.div_game == 1,
                "within 3": d.handicap.abs() <= 3,
            }
        )
    else:
        common.update(
            {
                "off 3+ loss": d.prev_margin <= -3,
                "off road": d.prev_home == 0,
                "back to back": d.rest == 1,
                "3.5+ offense off loss": (d.avg_score >= 3.5) & (d.prev_margin < 0),
            }
        )
        opponent.update(
            {
                "vs 3.5+ offense": o.avg_score >= 3.5,
                "vs <2.7 allowed": o.allowed < 2.7,
                "vs back to back": o.rest == 1,
            }
        )
        context.update(
            {"3.5+ offense": d.avg_score >= 3.5, "<2.7 allowed": d.allowed < 2.7}
        )
    for group in [common, opponent, context]:
        group[""] = eligible
    for a, b, c in product(common, opponent, context):
        if sum(bool(v) for v in [a, b, c]) < 2:
            continue
        yield " & ".join(filter(None, [a, b, c])), eligible & common[a] & opponent[
            b
        ] & context[c]


def exclusive(mask):
    return mask & ~other(mask)


def search(d, sport, market):
    """Fit only with seasons through 2023. Require positive stressed returns in both stages."""
    g = grade(d, market)
    cost = g.stress.to_numpy()
    ok = g.eligible.to_numpy() & (d[market].to_numpy() <= 4)
    if market == "ml":
        ok &= (1 / d.ml + 1 / other(d.ml)).between(1, 1.20).to_numpy()
    train = ok & (d.season.to_numpy() <= 2021)
    valid = ok & d.season.between(2022, 2023).to_numpy()
    minimum = {"NCAAB": (200, 80), "NFL": (60, 15), "NHL": (100, 40)}[sport]
    records, masks = [], {}
    for name, mask in grid(d, sport):
        take = exclusive(mask).to_numpy()
        a, b = cost[train & take], cost[valid & take]
        passed = (
            len(a) >= minimum[0]
            and len(b) >= minimum[1]
            and a.sum() > 0
            and b.sum() > 0
        )
        score = min(x.sum() / np.sqrt(x @ x) for x in (a, b)) if passed else np.nan
        records.append(
            dict(
                sport=sport,
                market=market,
                rule=name,
                train_n=len(a),
                validation_n=len(b),
                train_stress=a.sum(),
                validation_stress=b.sum(),
                score=score,
            )
        )
        if passed:
            masks[name] = take & ok
    ranked = pd.DataFrame(records).sort_values(
        ["score", "rule"], ascending=[False, True]
    )
    keep, names = [], []
    for name in ranked.dropna().rule:
        x = masks[name] & (train | valid)
        if any(
            (x[::2] | x[1::2])[y[::2] | y[1::2]].sum() >= 0.4 * min(x.sum(), y.sum())
            for y in keep
        ):
            continue
        keep.append(x)
        names.append(name)
        if len(keep) == 3:
            break
    ranked["selected"] = ranked.rule.isin(names)
    return ranked, [
        ("Search", name, market, pd.Series(masks[name], index=d.index))
        for name in names
    ]


def interval(t):
    if t.empty:
        return np.nan, np.nan
    weeks = pd.to_datetime(t.day).dt.to_period("W-WED")
    x = t.groupby(weeks).net.agg(["sum", "size"]).to_numpy()
    rng = np.random.default_rng(891)
    a = x[rng.integers(len(x), size=(3000, len(x)))].sum(axis=1)
    return np.quantile(a[:, 0] / a[:, 1], [0.025, 0.975])


def evaluate(d, sport, rules):
    summaries, tickets = [], []
    for kind, name, market, mask in rules:
        # Keep every qualifying side for the literal record. Skip conflicting wagers.
        for direction in ["Back", "Fade"] if kind in ["Claim", "Variant"] else ["Back"]:
            raw = mask if direction == "Back" else other(mask)
            take = exclusive(raw)
            t = picks(d, market, take)
            assert t.game_id.is_unique
            t["sport"], t["rule"], t["direction"], t["kind"] = (
                sport,
                name,
                direction,
                kind,
            )
            if "label" in d:
                t["team"], t["opp"] = d.label.loc[t.index], other(d.label).loc[t.index]
            t["margin"] = d.margin.loc[t.index]
            if market == "ats":
                t["handicap"] = d.handicap.loc[t.index]
            tickets.append(t)
            outcomes = np.sign(d.cover if market == "ats" else d.margin)
            for window, period in [
                ("All", d.season > 0),
                ("Train", d.season <= 2021),
                ("Validation", d.season.between(2022, 2023)),
                ("Later", d.season >= 2024),
                ("Earlier", d.season < 2026),
                *[(str(y), d.season == y) for y in sorted(d.season.unique())],
            ]:
                sample = t[period.loc[t.index]]
                literal = outcomes[period & raw]
                if not len(literal) and window not in ["All", "Later", "2026"]:
                    continue
                lo, hi = (
                    interval(sample)
                    if window in ["All", "Later", "2026"]
                    else (np.nan, np.nan)
                )
                m = metrics(sample)
                summaries.append(
                    dict(
                        sport=sport,
                        kind=kind,
                        rule=name,
                        market=market,
                        direction=direction,
                        window=window,
                        raw_w=(literal > 0).sum(),
                        raw_l=(literal < 0).sum(),
                        raw_p=(literal == 0).sum(),
                        both=(raw & ~take & period).sum(),
                        missing=(period & take).sum() - len(sample),
                        **m,
                        low=lo,
                        high=hi,
                        flat110=(
                            m["wins"] / 1.1 - m["losses"] if market == "ats" else np.nan
                        ),
                    )
                )
    return pd.DataFrame(summaries), pd.concat(tickets, ignore_index=True)


def exchange_check(tickets):
    """Reprice matching pro ML tickets on the earlier exchange snapshots."""
    results = []
    for sport in ("NFL", "NHL"):
        history = pd.read_parquet(CACHE / f"{sport.lower()}_matched.parquet")
        keys = ["day", "team", "opp"]
        history["already"] = history.bot_units.gt(0) | other(history.bot_units).gt(0)
        mask = (
            (tickets.sport == sport)
            & (tickets.kind.isin(["Claim", "Search", "Basket"]))
            & (tickets.market == "ml")
            & (tickets.season >= 2025)
        )
        for (name, direction), x in tickets[mask].groupby(["rule", "direction"]):
            matched = x.merge(
                history[keys + ["price", "poly", "poly_worse", "already", "margin"]],
                on=keys,
                validate="1:1",
                suffixes=("", "_check"),
            )
            assert matched.margin.eq(matched.margin_check).all()
            y = matched[(matched.price > 0.02) & (matched.poly >= 1.20)].copy()
            for field in ("poly", "poly_worse"):
                y[field] = np.where(y.result > 0, y[field] - 1, y.result)
            results.append(
                dict(
                    sport=sport,
                    rule=name,
                    direction=direction,
                    book_n=len(x),
                    matched=len(matched),
                    eligible=len(y),
                    wins=(y.result > 0).sum(),
                    losses=(y.result < 0).sum(),
                    pushes=(y.result == 0).sum(),
                    book_same=y.net.sum(),
                    exchange=y.poly.sum(),
                    worse=y.poly_worse.sum(),
                    new_n=(~y.already).sum(),
                    new_net=y.loc[~y.already, "poly"].sum(),
                )
            )
    return pd.DataFrame(results)


def run():
    summary, ledger, rankings = [], [], []
    for sport, loader, claims, markets in [
        ("NFL", nfl, football, ["ats", "ml"]),
        ("NHL", nhl, hockey, ["ml"]),
        ("NCAAB", college, ballot, ["ats", "ml"]),
    ]:
        d = loader()
        assert (
            d.game_id.eq(other(d.game_id)).all() and d.margin.eq(-other(d.margin)).all()
        )
        rules = list(claims(d))
        for market in markets:
            ranks, finalists = search(d, sport, market)
            rankings.append(ranks)
            rules.extend(finalists)
            if finalists:
                count = sum(rule[3].astype(int) for rule in finalists)
                rules.append(("Basket", "Selected rules", market, count > other(count)))
        s, t = evaluate(d, sport, rules)
        summary.append(s)
        ledger.append(t)
        print(
            s[(s.window == "All") & (s.kind != "Variant")][
                ["rule", "direction", "bets", "wins", "losses", "pushes", "net", "roi"]
            ].to_string(index=False)
        )
    exchange_check(pd.concat(ledger)).to_csv(OUT / "exchange.csv", index=False)
    for name, parts in [
        ("summary", summary),
        ("tickets", ledger),
        ("screen", rankings),
    ]:
        pd.concat(parts, ignore_index=True).to_csv(
            OUT / (name + ".csv"), index=False, float_format="%.8f"
        )


if __name__ == "__main__":
    run()
