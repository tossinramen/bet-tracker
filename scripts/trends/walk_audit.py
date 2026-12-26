"""Rolling-origin sportsbook replays with no results from the scoring season in selection."""

import json
from pathlib import Path
import numpy as np
import pandas as pd
from .conditions import conditions
from .download import CACHE
from .markets import grade, picks, metrics
from .nba_more import dataset, extended
from .search import leaders, match

OUT = CACHE / "overfit"
OUT.mkdir(exist_ok=True)
SPECS = ["nba_extended", "nba_ats", "nba_ml", "nfl_ats", "nfl_ml", "nhl_ml"]


def history(sport, market):
    return (
        dataset(False)
        if sport == "nba" and market in ("ats", "extended")
        else pd.read_parquet(CACHE / f"{sport}_history.parquet")
    )


def portfolio(masks):
    n = np.sum(masks, axis=0)
    return n > n[np.arange(len(n)) ^ 1]


def select(ranked, flags, new, g, seasons, cut, y, minimum):
    train = seasons < cut
    eligible = g.eligible.to_numpy()
    stress = g.stress.to_numpy()
    gates = [((seasons >= cut) & (seasons < y), minimum * 0.3)]
    if new:
        gates = [(seasons == y - 1, 25)]
        if cut < y - 1:
            gates.insert(0, ((seasons >= cut) & (seasons < y - 1), 25 * (y - 1 - cut)))
    candidates = []
    for score, net, n, r in ranked:
        if new and not set(r).intersection(new):
            continue
        take = match(flags, r) & eligible
        stability = score
        for years, floor in gates:
            a = stress[years & take]
            if len(a) < floor or a.sum() <= 0:
                break
            if new:
                stability = min(stability, a.sum() / max(np.linalg.norm(a), 0.01))
        else:
            candidates.append((stability, r))
    # pandas tie ordering duplicates the original expanded screen.
    if new:
        order = pd.Series([v[0] for v in candidates]).sort_values(ascending=False).index
        candidates = [candidates[i] for i in order]
    used = []
    rules = []
    for _, r in candidates:
        x = match(flags, r) & eligible & ((seasons < y) if new else train)
        if all((x & u).sum() < 0.4 * min(x.sum(), u.sum()) for u in used):
            used.append(x)
            rules.append(r)
        if len(used) >= 10:
            break
    return rules, len(candidates)


def run(key):
    sport, method = key.split("_")
    d = history(sport, method)
    market = "ats" if method == "extended" else method
    g = grade(d, market)
    new = {}
    if method == "extended":
        base, new = extended(d)
        flags = {**base, **new}
    else:
        flags = conditions(d, sport, market)
    years = d.season.to_numpy()
    minimum = 120 if new else (100 if sport == "nfl" else 200)
    cache = {}
    for y in [2023, 2024, 2025, 2026]:
        name = OUT / f"fold_{key}_{y}"
        if name.with_suffix(".json").exists():
            continue
        cut = max(2022, y - 3) if new else y - (3 if sport == "nfl" else 2)
        print(key, y, "train through", cut - 1, flush=True)
        if cut not in cache:
            cache[cut] = leaders(
                flags, years < cut, g, minimum, keep=20000 if new else 5000
            )
        ranked, info = cache[cut]
        rules, passed = select(ranked, flags, new, g, years, cut, y, minimum)
        if not new and y == 2025:
            saved = pd.read_csv(CACHE / f"{key}_leaders.csv").query("selected")
            assert [" & ".join(r) for r in rules] == saved.rule.tolist()
        if new and y == 2026:
            saved = pd.read_csv(CACHE / "nba_extended_audit.csv").query("selected")
            assert [" & ".join(r) for r in rules] == saved.rule.tolist()
        take = (
            portfolio([match(flags, r) for r in rules])
            if rules
            else np.zeros(len(d), bool)
        )
        x = picks(d, market, take)
        test = x[x.season == y]
        test.to_csv(name.with_suffix(".csv"), index=False)
        out = dict(
            method=key,
            start=int(years.min()),
            train_end=cut - 1,
            test=y,
            searched=info["distinct"],
            passed=passed,
            train_roi=metrics(x[x.season < cut])["roi"],
            validation_roi=metrics(x[x.season.between(cut, y - 1)])["roi"],
            rules=[" & ".join(r) for r in rules],
            **metrics(test),
        )
        name.with_suffix(".json").write_text(
            json.dumps(out, default=lambda n: n.item(), indent=2)
        )
        print(key, y, len(rules), len(test), round(out["net"], 2), flush=True)


if __name__ == "__main__":
    import sys
    from concurrent.futures import ProcessPoolExecutor

    with ProcessPoolExecutor(max_workers=3) as pool:
        list(pool.map(run, sys.argv[1:] or SPECS))
