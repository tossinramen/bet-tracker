"""NBA ATS extension. Choose with pre-2026 results and evaluate 2026 separately."""

import json
import numpy as np
import pandas as pd
from .download import CACHE
from .conditions import conditions
from .games import other
from .markets import grade, metrics, picks
from .nba_spreads import games, actual
from .search import leaders, match
from .run import intervals


def extended(d):
    base = conditions(d, "nba", "ats")
    more = {
        "spread within 3": d.handicap.abs() <= 3,
        "spread 8+ abs": d.handicap.abs() >= 8,
        "small favorite": d.handicap.between(-4, -0.5),
        "small dog": d.handicap.between(0.5, 4),
        "dog by 7+": d.handicap >= 7,
        "fav by 7+": d.handicap <= -7,
        "total 225 or less": d.total <= 225,
        "total 230+": d.total >= 230,
        "total 240+": d.total >= 240,
        "both rested": (d.rest >= 2) & (other(d.rest) >= 2),
        "defense better by 4+": other(d.allowed) - d.allowed >= 4,
        "offense better by 4+": d.avg_score - other(d.avg_score) >= 4,
        "margin better by 5+": d.avg_margin - other(d.avg_margin) >= 5,
    }
    d = d.copy()
    d["ats_win"] = d.cover.gt(0).astype(float).where(d.cover.notna())
    grouped = d.groupby(["season", "team"], sort=False)
    d["prev_cover"] = grouped.cover.shift()
    for name in [
        "ats_win",
        "margin",
        "score",
        "allowed_score",
        "cover",
        "three",
        "giveaways",
    ]:
        d["recent_" + name] = grouped[name].transform(
            lambda x: x.shift().rolling(5).mean()
        )
    d["recent_10"] = grouped.ats_win.transform(lambda x: x.shift().rolling(10).mean())
    for prefix, x in [("", d), ("opp ", other(d))]:
        tests = {
            "covered": x.prev_cover > 0,
            "failed ATS": x.prev_cover < 0,
            "beat spread by 10+": x.prev_cover >= 10,
            "missed spread by 10+": x.prev_cover <= -10,
            "covered 4+ of 5": x.recent_ats_win >= 0.8,
            "covered 0-1 of 5": x.recent_ats_win <= 0.2,
            "covered 7+ of 10": x.recent_10 >= 0.7,
            "covered 0-3 of 10": x.recent_10 <= 0.3,
            "5g ATS margin 4+": x.recent_cover >= 4,
            "5g ATS margin <=-4": x.recent_cover <= -4,
            "5g margin 6+": x.recent_margin >= 6,
            "5g margin <=-6": x.recent_margin <= -6,
            "5g allowed <110": x.recent_allowed_score < 110,
            "5g allowed 120+": x.recent_allowed_score >= 120,
            "5g scored 120+": x.recent_score >= 120,
            "5g scored <110": x.recent_score < 110,
            "5g threes >=38%": x.recent_three >= 0.38,
            "5g turnovers 15+": x.recent_giveaways >= 15,
        }
        more.update({prefix + k: v for k, v in tests.items()})
    return base, more


def dataset(fetch):
    d = games()
    recent = (d.season >= 2025) & d.ats.notna()
    t = d[recent].copy()
    t["espn_id"] = t.espn_id.astype(int)
    prices = actual(t, fetch)
    if np.isnan(prices).any():
        raise ValueError("Missing archived odds. Rerun with --fetch.")
    d.loc[recent, "ats"] = prices
    return d


def choose(d, flags, new):
    train = (d.season <= 2022).to_numpy()
    gr = grade(d, "ats")
    ranked, info = leaders(flags, train, gr, minimum=120, depth=4, keep=20000)
    print(info, flush=True)
    info["features_added"] = list(new)
    (CACHE / "nba_extended_search.json").write_text(json.dumps(info, indent=2))
    stress = gr.stress.to_numpy()
    old = d.season.le(2025).to_numpy()
    periods = [d.season.between(2023, 2024).to_numpy(), d.season.eq(2025).to_numpy()]
    ok = gr.eligible.to_numpy()
    rows = []
    for score, net, n, rule in ranked:
        if not set(rule).intersection(new):
            continue
        hit = match(flags, rule) & ok
        parts = [stress[hit & p] for p in periods]
        counts = [len(p) for p in parts]
        passed = counts[0] >= 50 and counts[1] >= 25 and all(p.sum() > 0 for p in parts)
        stability = min(
            [score] + [p.sum() / max(np.linalg.norm(p), 0.01) for p in parts]
        )
        rows.append(
            dict(
                rule=" & ".join(rule),
                train_n=n,
                train_stress=net,
                n23_24=counts[0],
                stress23_24=parts[0].sum(),
                n25=counts[1],
                stress25=parts[1].sum(),
                passed=passed,
                stability=stability,
            )
        )
    candidates = pd.DataFrame(rows).sort_values("stability", ascending=False)
    used = []
    choices = []
    for text in candidates.loc[candidates.passed, "rule"]:
        take = match(flags, text.split(" & ")) & old & ok
        if all(
            (take & prior).sum() < 0.4 * min(take.sum(), prior.sum()) for prior in used
        ):
            choices.append(text)
            used.append(take)
        if len(choices) >= 10:
            break
    candidates["selected"] = candidates.rule.isin(choices)
    candidates.to_csv(CACHE / "nba_extended_candidates.csv", index=False)
    print(len(candidates), candidates.passed.sum(), len(choices), flush=True)
    return choices


def evaluate(d, flags, choices):
    initial = pd.read_csv(CACHE / "nba_ats_leaders.csv")
    report = []
    tickets = []
    later = d.season.ge(2025).to_numpy()
    for group, items in [
        ("Original", list(initial[initial.selected].rule)),
        ("Expanded", choices),
    ]:
        votes = np.zeros(len(d), dtype=int)
        for i, text in enumerate([*items, "Combined"], 1):
            if text == "Combined":
                chosen = votes > votes[np.arange(len(d)) ^ 1]
            else:
                chosen = match(flags, text.split(" & "))
                votes += chosen
            bet = picks(d, "ats", chosen & later)
            label = group + (" group" if text == "Combined" else f" {i}")
            tickets.append(
                bet.join(d[["handicap", "margin", "cover", "book", "espn_id"]]).assign(
                    selection=label, rule=text
                )
            )
            row = dict(selection=label, rule=text)
            for year in [2025, 2026, None]:
                frame = bet[bet.season == year] if year else bet
                m = metrics(frame)
                suffix = str(year) if year else "both"
                row["record_" + suffix] = f"{m['wins']}-{m['losses']}-{m['pushes']}"
                row["net_" + suffix] = m["net"]
                row["roi_" + suffix] = m["roi"]
                if year == 2026:
                    band = intervals(d[d.season == year].day, frame)
                    row["low_2026"] = band.get("roi_low")
                    row["high_2026"] = band.get("roi_high")
                    row["ex3_2026"] = m["ex3"]
            report.append(row)
    summary = pd.DataFrame(report)
    summary.to_csv(CACHE / "nba_extended_results.csv", index=False)
    pd.concat(tickets).to_csv(CACHE / "nba_extended_picks.csv", index=False)
    print(
        summary[
            [
                "selection",
                "rule",
                "record_2025",
                "net_2025",
                "record_2026",
                "net_2026",
                "net_both",
            ]
        ]
        .round(2)
        .to_string(index=False)
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    data = dataset(args.fetch)
    base, more = extended(data)
    all_flags = {**base, **more}
    selected = choose(data, all_flags, more)
    evaluate(data, all_flags, selected)
