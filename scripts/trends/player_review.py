"""Time-split quarterback and goaltender screens, plus checks of the submitted claims."""

from itertools import product
import numpy as np
import pandas as pd

from .games import other
from .markets import grade, metrics, picks
from .player_data import DIR, nfl
from .situations import exclusive, exchange_check, football, hockey, interval

REPS = 20000


# Both scores and prices are kept on paired rows, visitor first.
def candidates(d, sport):
    o = other(d)
    opponent = {
        "winning": o.avg_win > 0.5,
        "60%+": o.avg_win >= 0.6,
        "losing": o.avg_win < 0.5,
        "won last two": o.last2 == 2,
        "lost last two": o.last2 == 0,
        "less rest": o.rest < d.rest,
        "more rest": o.rest > d.rest,
    }
    if sport == "NFL":
        opponent.update(
            {
                "pass EPA allowed <= -0.10": o.pass_allowed <= -0.1,
                "pass EPA allowed >= +0.10": o.pass_allowed >= 0.1,
                "pass EPA >= +0.10": o.pass_rate >= 0.1,
                "allows <21": o.allowed < 21,
                "scores 24+": o.avg_score >= 24,
                "scored 28+ last": o.prev_score >= 28,
                "winning nondivision": (o.avg_win > 0.5) & (d.div_game == 0),
            }
        )
        form = {
            "QB EPA >= +0.15": d.eff4 >= 0.15,
            "QB EPA <0": d.eff4 < 0,
            "QB 4+ INT": d.ints4 >= 4,
            "QB no INT": d.ints4 == 0,
            "QB 12+ sacks": d.sacks4 >= 12,
            "QB off 2+ INT": d.prev_ints >= 2,
            "QB off 4+ sacks": d.prev_sacks >= 4,
            "QB better EPA": d.eff4 > o.eff4,
        }
    else:
        opponent.update(
            {
                "back to back": o.rest == 1,
                "scores 3.5+": o.avg_score >= 3.5,
                "scores <2.7": o.avg_score < 2.7,
                "allows <2.7": o.allowed < 2.7,
                "allows 3.5+": o.allowed >= 3.5,
                "scored 5+ last": o.prev_score >= 5,
                "goalie SV <.900": o.save4 < 0.9,
                "goalie SV >=.920": o.save4 >= 0.92,
            }
        )
        form = {
            "Goalie SV >=.920": d.save4 >= 0.92,
            "Goalie SV <.890": d.save4 < 0.89,
            "Goalie faced 130+": d.shots_against4 >= 130,
            "Goalie off 4+ allowed": d.prev_goals_against >= 4,
            "Goalie off <=1 allowed": d.prev_goals_against <= 1,
            "Goalie off 35+ shots": d.prev_shots_against >= 35,
            "Goalie 5+ days since start": d.since_start >= 5,
            "Goalie started <=2 days ago": d.since_start <= 2,
            "Goalie SV edge >=.030": d.save4 - o.save4 >= 0.03,
        }
    eligible = (o.n >= 4) & (d.n >= 4)
    for a, b in product(form, opponent):
        yield "Profile", a + " vs " + b, eligible & form[a] & opponent[b]
    # Define the named-player universe with only seasons ending before validation.
    old = d[d.season <= 2021]
    for pid, n in old.player_id.value_counts().items():
        if n < 20:
            continue
        label = old.loc[old.player_id == pid, "name"].iloc[-1]
        identity = d.player_id == pid
        for b in opponent:
            yield "Named", f"{label} [{pid}] vs {b}", eligible & identity & opponent[b]


def rank(d, sport, market, cut=2024):
    g = grade(d, market)
    good = (g.eligible & (d[market] <= 4) & other(g.eligible)).to_numpy()
    train = (d.season <= cut - 3).to_numpy()
    valid = d.season.between(cut - 2, cut - 1).to_numpy()
    stress = g.stress.to_numpy()
    ranked = []
    for kind, name, raw in candidates(d, sport):
        sides = exclusive(raw).to_numpy()
        for direction, mask in [
            ("Back", sides),
            ("Fade", sides.reshape(-1, 2)[:, ::-1].ravel()),
        ]:
            idx = np.flatnonzero(mask & good)
            a, b = idx[train[idx]], idx[valid[idx]]
            minimum = (
                (12, 5)
                if kind == "Named"
                else ((60, 16) if sport == "NFL" else (100, 35))
            )
            if len(a) < minimum[0] or len(b) < minimum[1]:
                continue
            x, y = stress[a], stress[b]
            score = min(z.sum() / np.sqrt(max(z @ z, 1e-10)) for z in (x, y))
            ranked.append(
                dict(
                    sport=sport,
                    market=market,
                    kind=kind,
                    rule=name,
                    direction=direction,
                    train_n=len(a),
                    valid_n=len(b),
                    train_stress=x.sum(),
                    valid_stress=y.sum(),
                    score=score,
                    idx=idx,
                )
            )
    rows = sorted(ranked, key=lambda x: (-x["score"], x["rule"]))
    for kind in ("Named", "Profile"):
        keep = []
        for r in rows:
            if r["kind"] != kind:
                continue
            r["selected"] = False
            if r["score"] <= 0 or len(keep) >= 3:
                continue
            idx = r["idx"]
            games = set(idx[train[idx] | valid[idx]] // 2)
            if any(len(games & old) >= 0.4 * min(len(old), len(games)) for old in keep):
                continue
            r["selected"] = True
            keep.append(games)
    return rows


def simulate(d, market, idx):
    # Market-implied no-vig win probabilities conditional on no push.
    # Independent games under the null, preserving each ticket's actual payout.
    odds = d[market].to_numpy()
    outcome = (d.cover if market == "ats" else d.margin).to_numpy()
    active = idx[outcome[idx] != 0]
    if not len(active):
        return np.nan
    if not np.isfinite(odds[active ^ 1]).all():
        return np.nan
    price = odds[active]
    prob = odds[active ^ 1] / (price + odds[active ^ 1])
    gross = price[outcome[active] > 0].sum()
    rng = np.random.default_rng(121)
    exceed = 0
    for _ in range(REPS // 500):
        sims = (rng.random((500, len(price))) < prob) * price
        exceed += np.count_nonzero(sims.sum(axis=1) >= gross - 1e-8)
    return (exceed + 1) / (REPS + 1)


def holm(values):
    p = np.asarray(values, dtype=float)
    order = np.argsort(p)
    out = np.ones(len(p))
    out[order] = np.minimum(
        1,
        np.maximum.accumulate(
            np.nan_to_num(p[order], nan=1) * np.arange(len(p), 0, -1)
        ),
    )
    return out


def summarize(d, r, start=2024):
    idx = r["idx"]
    idx = idx[d.season.to_numpy()[idx] >= start]
    mask = np.zeros(len(d), bool)
    mask[idx] = True
    market = r["market"]
    t = picks(d, market, mask)
    assert len(t) == len(idx) and t.game_id.is_unique
    lo, hi = interval(t)
    t["margin"] = d.margin.loc[idx]
    if market == "ats":
        t["line"] = d.handicap.loc[idx]
    if "name" in d:
        t["starter"] = d.name.loc[idx]
        t["opposing_starter"] = other(d.name).loc[idx]
    for key in ("sport", "kind", "rule", "direction"):
        t[key] = r[key]
    m = metrics(t)
    row = {k: v for k, v in r.items() if k != "idx"}
    row.update(m, low=lo, high=hi, p=simulate(d, market, idx))
    for y in [2024, 2025, 2026]:
        part = t[t.season == y]
        row[f"bets{y}"] = len(part)
        row[f"net{y}"] = part.net.sum()
    if "listed_id" in d:
        both = d.listed_id.eq(d.player_id)
        check = t[(both & other(both)).loc[idx]]
        row.update(agree_n=len(check), agree_net=check.net.sum())
    return row, t


def screen():
    search, summary, tickets, expanded, walk = [], [], [], [], []
    for sport, market in [("NFL", "ats"), ("NFL", "ml"), ("NHL", "ml")]:
        d = pd.read_parquet(DIR / f"{sport}.parquet")
        rows = rank(d, sport, market)
        for r in rows:
            search.append({k: v for k, v in r.items() if k != "idx"})
            if r["score"] > 0:
                s, t = summarize(d, r)
                expanded.append(s)
                tickets.append(t.assign(selected=r["selected"]))
                if r["selected"]:
                    summary.append(s)
        for year in [2024, 2025, 2026]:
            pool = rows if year == 2024 else rank(d, sport, market, year)
            for kind in ["Named", "Profile"]:
                counts = np.zeros(len(d), dtype=int)
                for r in pool:
                    if r["selected"] and r["kind"] == kind:
                        counts[r["idx"]] += 1
                take = (counts > counts[np.arange(len(d)) ^ 1]) & (d.season == year)
                t = picks(d, market, take)
                walk.append(
                    dict(
                        sport=sport, market=market, kind=kind, season=year, **metrics(t)
                    )
                )
    expanded = pd.DataFrame(expanded)
    expanded["holm_all"] = holm(expanded.p)
    expanded.to_csv(DIR / "all_validated.csv", index=False)
    pd.DataFrame(walk).to_csv(DIR / "walk.csv", index=False)
    out = pd.DataFrame(summary)
    out["holm"] = holm(out.p)
    pd.DataFrame(search).to_csv(DIR / "screen.csv", index=False)
    out.to_csv(DIR / "finalists.csv", index=False)
    ledger = pd.concat(tickets, ignore_index=True)
    ledger.to_csv(DIR / "tickets.csv", index=False)
    exchange_check(ledger.assign(kind="Search")).to_csv(
        DIR / "exchange.csv", index=False
    )
    print(
        out[
            [
                "sport",
                "kind",
                "market",
                "rule",
                "direction",
                "wins",
                "losses",
                "pushes",
                "net",
                "stress",
                "ex3",
                "low",
                "high",
                "p",
                "holm",
            ]
        ]
        .round(3)
        .to_string(index=False)
    )


def claims():
    results, qualifiers = [], []
    for sport, d, rules in [
        ("NFL", nfl(), football),
        ("NHL", pd.read_parquet(DIR / "NHL.parquet"), hockey),
    ]:
        for kind, name, market, raw in rules(d):
            if kind != "Claim":
                continue
            fade = name.startswith(("Dak", "Less", "Road"))
            mask = exclusive(other(raw) if fade else raw) & d[market].notna()
            if sport == "NHL":
                mask &= d.season.eq(2026)
            row = dict(
                sport=sport,
                market=market,
                rule=name,
                kind=kind,
                direction="Fade" if fade else "Back",
                idx=np.flatnonzero(mask),
            )
            result, _ = summarize(d, row, start=2009)
            results.append(result)
            cols = [
                "game_id",
                "day",
                "season",
                "team",
                "opp",
                "avg_win",
                "rest",
                "last4",
                "prev_margin",
                "avg_score",
                "n",
                "margin",
                "ml",
            ]
            if sport == "NFL":
                cols.extend(
                    [
                        "qb",
                        "handicap",
                        "cover",
                        "ats",
                        "prev_handicap",
                        "prev_week",
                        "week",
                        "prev_weekday",
                        "prev_gametime",
                        "div_game",
                    ]
                )
            proof = d[cols].copy()
            o = other(d)
            for col in ["avg_win", "rest", "prev_score", "pass_allowed"]:
                if col in d:
                    proof["opp_" + col] = o[col]
            proof["raw_result"] = np.sign(d.cover if market == "ats" else d.margin)
            proof["conflict"] = raw & other(raw)
            proof["rule"] = name
            qualifiers.append(proof[raw])
    s = pd.DataFrame(results)
    s["holm"] = holm(s.p)
    print(s[["rule", "bets", "net", "p", "holm"]].round(4))
    s.to_csv(DIR / "claim_checks.csv", index=False)
    pd.concat(qualifiers, ignore_index=True).to_csv(
        DIR / "claim_games.csv", index=False
    )


if __name__ == "__main__":
    claims()
    screen()
