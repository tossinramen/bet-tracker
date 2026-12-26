"""Reproduce the Dec 23 NBA paper shortlist and compare bot votes to every saved selection."""

from collections import defaultdict
from datetime import date
import numpy as np
import pandas as pd
from signals.nba_trends import Prior, RULES, LABELS, choose, form, votes
from .download import CACHE
from .nba_more import dataset, extended
from .search import match
from .markets import grade

REQUESTED = tuple(RULES)[:8]


def audit():
    d = dataset(False).query("season >= 2025").reset_index(drop=True)
    base, new = extended(d)
    flags = {**base, **new}
    g = grade(d, "ats")
    active = g.eligible.to_numpy()
    rows = pd.read_csv(CACHE / "nba_extended_audit.csv")
    assert len(rows) == 796 and rows.rule.is_unique
    winners = rows[rows.net > 0].copy()
    assert len(winners) == 203
    winners["profit"] = winners.net25 + winners.net
    winners.sort_values(["profit", "rule"], ascending=[False, True], inplace=True)
    masks = {}
    for r in set(winners.rule).union(RULES.values()):
        masks[r] = match(flags, r.split(" & ")) & active
    for r in winners.itertuples():
        for y, w, l, net in (
            (2025, r.wins25, r.losses25, r.net25),
            (2026, r.wins, r.losses, r.net),
        ):
            a = g.net[masks[r.rule] & d.season.eq(y)]
            assert ((a > 0).sum(), (a < 0).sum(), (a == 0).sum()) == (
                w,
                l,
                0,
            ) and np.isclose(a.sum(), net)
    chosen = [RULES[k] for k in REQUESTED]
    ids = {r: set(d.game_id[m]) for r, m in masks.items()}
    screen = {}
    for r in winners.itertuples():
        n = r.wins + r.losses
        m = r.wins25 + r.losses25
        good = (
            m + n >= 60
            and n >= 15
            and r.wins + r.wins25 >= 0.6 * (m + n)
            and r.wins >= 0.55 * n
            and r.wins25 >= 0.55 * m
            and r.profit >= 10
            and r.net >= 2
        )
        overlap, which = max(
            (len(ids[r.rule] & ids[k]) / min(len(ids[r.rule]), len(ids[k])), k)
            for k in chosen
        )
        if r.rule in chosen:
            screen[r.rule] = "Requested"
        elif not good:
            screen[r.rule] = "Below screen"
        elif overlap >= 0.4:
            key = next(k for k, v in RULES.items() if v == which)
            screen[r.rule] = f"Overlap {overlap:.0%} with {key}"
        else:
            chosen.append(r.rule)
            screen[r.rule] = "Extra"
    assert chosen == list(RULES.values()) and RULES.keys() == LABELS.keys()
    print(pd.Series(screen).str.split().str[0].value_counts().to_dict())
    # Feed one game at a time into the live form builder before appending its outcome.
    history = defaultdict(list)
    ballots = []
    records = iter(d.itertuples())
    for a, h in zip(records, records, strict=True):
        assert a.game_id == h.game_id and not a.home and h.home
        day = date.fromisoformat(a.day)
        pair = (a, h)
        forms = [form(history[t.season, t.team], day) for t in pair]
        actual = (
            votes(forms, a.total, [t.ml for t in pair], [t.handicap for t in pair])
            if active[a.Index]
            else [[], []]
        )
        for t, keys in zip(pair, actual):
            expected = [k for k, r in RULES.items() if masks[r][t.Index]]
            assert keys == expected, (day, t.team, keys, expected, forms)
            history[t.season, t.team].append(
                Prior(day, t.score, t.allowed_score, t.handicap, t.giveaways)
            )
            ballots.append(keys)
    print(
        "Verified",
        active.sum() // 2,
        "priced games and",
        sum(map(len, ballots)),
        "individual votes.",
    )
    tickets = []
    for size in (8, 10):
        rows = []
        conflicts = ties = 0
        for idx in range(0, len(d), 2):
            pair = [
                [k for k in v if k in tuple(RULES)[:size]]
                for v in ballots[idx : idx + 2]
            ]
            i = choose(pair)
            conflicts += int(all(pair))
            if i is None:
                ties += int(all(pair))
                continue
            j = idx + i
            t = d.iloc[j]
            rows.append(
                dict(
                    day=t.day,
                    season=t.season,
                    game_id=t.game_id,
                    team=t.team,
                    opp=t.opp,
                    handicap=t.handicap,
                    odds=t.ats,
                    book=t.book,
                    net=g.net[j],
                    rules=", ".join(pair[i]),
                    against=", ".join(pair[1 - i]),
                )
            )
        ticket = pd.DataFrame(rows)
        assert ticket.game_id.is_unique
        tickets.append(ticket)
        print(size, "rules", conflicts, "conflicts", ties, "passes")
    tickets[-1].to_csv(CACHE / "nba_paper_picks.csv", index=False)

    def summary(key, label, frame):
        v = {"ID": key, "Trend": label}
        for yr, name in [(2025, "2025–26"), (2026, "2026–27"), (None, "Combined")]:
            a = frame.net if yr is None else frame.net[frame.season == yr]
            assert len(a) and (a != 0).all()
            v[name + " W–L"] = f"{(a>0).sum()}–{(a<0).sum()}"
            v[name + " u"] = a.sum()
        v["Bets"] = len(a)
        v["Win %"] = (a > 0).mean()
        v["ROI %"] = a.mean()
        return v

    all_results = d[["season", "game_id"]].join(g[["net"]])
    shortlist = [summary(k, LABELS[k], all_results[masks[r]]) for k, r in RULES.items()]
    shortlist.extend(
        summary(str(n) + " rules", "One pick per game by majority vote", p)
        for n, p in zip((8, 10), tickets)
    )
    bot = pd.DataFrame(shortlist)
    bot.to_csv(CACHE / "nba_paper_summary.csv", index=False, encoding="utf-8-sig")
    print(bot.drop(columns=["Trend"]).round(3).to_string(index=False))
    return winners, screen, bot, tickets[-1]


if __name__ == "__main__":
    audit()
