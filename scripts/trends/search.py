"""Search conjunctions with bit masks, pruning on training support alone."""

import heapq
import json
import time
import numpy as np
import pandas as pd

from .conditions import conditions
from .download import CACHE
from .markets import grade, metrics, picks


def bits(values):
    return int.from_bytes(np.packbits(values, bitorder="little").tobytes(), "little")


def one_side(mask, even):
    both = mask & (mask >> 1) & even
    return mask ^ both ^ (both << 1)


def leaders(flags, train, grades, minimum, depth=4, keep=5000):
    """Enumerate every sufficiently frequent combination, rank by stressed P/L over RMS risk."""
    pool = []
    valid = bits(grades.eligible[train])
    even = bits(np.arange(train.sum()) % 2 == 0)
    for key, values in flags.items():
        mask = bits(values[train])
        if mask.bit_count() >= minimum:
            pool.append((key, mask))
    # Integer bit planes let a weighted sum use only bit_count, including for long samples.
    profit = grades.stress[train].fillna(0).to_numpy()

    def planes(x):
        v = np.rint(x * 1000).astype(int)
        return [(2**i, bits((v >> i) & 1)) for i in range(int(v.max()).bit_length())]

    gains = planes(np.maximum(profit, 0))
    lost = bits(profit < 0)
    squares = planes(profit**2)
    seen = set()
    top = []
    counts = [0] * depth

    def walk(start, mask, rule):
        for i in range(start, len(pool)):
            key, part = pool[i]
            sub = mask & part
            if sub.bit_count() < minimum:
                continue
            path = rule + (key,)
            counts[len(rule)] += 1
            if len(path) < depth:
                walk(i + 1, sub, path)
            active = one_side(sub, even) & valid
            n = active.bit_count()
            if n < minimum:
                continue
            # Bound memory by retaining only compact hashes of training selections.
            signature = hash(active.to_bytes((len(profit) + 7) // 8, "little"))
            if signature in seen:
                continue
            seen.add(signature)
            total = (
                sum(w * (active & b).bit_count() for w, b in gains) / 1000
                - (active & lost).bit_count()
            )
            if total <= 0:
                continue
            squared = sum(w * (active & b).bit_count() for w, b in squares) / 1000
            score = total / np.sqrt(max(squared, 0.001))
            row = (score, total, n, path)
            if len(top) < keep:
                heapq.heappush(top, row)
            elif row > top[0]:
                heapq.heapreplace(top, row)

    walk(0, (1 << len(profit)) - 1, ())
    return sorted(top, reverse=True), dict(
        features=len(flags), support_by_depth=counts, distinct=len(seen)
    )


def match(flags, rule):
    raw = np.logical_and.reduce([flags[key].to_numpy() for key in rule])
    return raw & ~raw[np.arange(len(raw)) ^ 1]


def search(d, sport, market):
    start = time.time()
    poly = market == "poly"
    key = f"{sport}_{market}"
    early = 2022 if sport == "nfl" else 2023
    train = (d.season == 2025 if poly else d.season < early).to_numpy()
    valid = ((d.season >= early) & (d.season < 2025)).to_numpy()
    minimum = (
        (35 if sport == "nfl" else 100) if poly else (100 if sport == "nfl" else 200)
    )
    flags = conditions(d, sport, market)
    g = grade(d, market)
    ranked, info = leaders(flags, train, g, minimum)
    print(key, info, round(time.time() - start, 1), "seconds", flush=True)
    info.update(minimum=minimum, conditions=list(flags))
    (CACHE / f"{key}_counts.json").write_text(json.dumps(info, indent=2))
    # Keep the training order. Sportsbook validation is a pass/fail screen.
    risk = g.eligible.to_numpy()
    stress = g.stress.to_numpy()
    chosen, used, rows = [], [], []
    for score, net, n, rule in ranked:
        take = match(flags, rule) & risk
        val = take & valid
        result = stress[val].sum()
        ok = poly or (val.sum() >= minimum * 0.3 and result > 0)
        active = take & train
        diverse = all((active & b).sum() < 0.4 * min(n, b.sum()) for b in used)
        selected = ok and diverse and len(chosen) < 10
        if selected:
            chosen.append(rule)
            used.append(active)
        rows.append(
            dict(
                rule=" & ".join(rule),
                score=score,
                train_n=n,
                train_stress=net,
                validation_n=val.sum(),
                validation_stress=result,
                selected=selected,
            )
        )
    pd.DataFrame(rows).to_csv(CACHE / f"{key}_leaders.csv", index=False)
    if not chosen:
        raise ValueError("No qualifying rules")
    return chosen


def strategies(d, sport, market, rules):
    flags = conditions(d, sport, market)
    masks = [match(flags, rule) for rule in rules]
    votes = np.sum(masks, axis=0)
    opposing = votes[np.arange(len(d)) ^ 1]
    leader = picks(d, market, masks[0])
    leader["rules"] = " & ".join(rules[0])
    basket = picks(d, market, votes > opposing)
    basket["opposing_votes"] = opposing[basket.index]
    basket["rules"] = [
        " | ".join(" & ".join(rule) for rule, mask in zip(rules, masks) if mask[i])
        for i in basket.index
    ]
    return {"leader": leader, "basket": basket}


def run_book(d, sport):
    tickets, rows = [], []
    for market in ["ats", "ml"] if sport == "nfl" else ["ml"]:
        chosen = search(d, sport, market)
        for name, x in strategies(d, sport, market, chosen).items():
            tickets.append(x.assign(strategy=name))
            for period, t in [("test", x[x.season >= 2025]), *x.groupby("season")]:
                rows.append(
                    dict(strategy=name, market=market, period=period, **metrics(t))
                )
    summary = pd.DataFrame(rows)
    summary.to_csv(CACHE / f"{sport}_book.csv", index=False)
    pd.concat(tickets).to_csv(CACHE / f"{sport}_book_picks.csv", index=False)
    print(summary[summary.period == "test"].round(3).to_string(index=False), flush=True)
