"""Market-implied game-level nulls. Fix covariates, simulate both sides together."""

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from .walk_audit import OUT, history
from .download import CACHE
from .nba_more import extended
from .search import match
from .markets import grade
from signals.nba_trends import RULES


def draws(d, market, n, rng):
    odds = d[market].to_numpy().reshape(-1, 2)
    assert np.isfinite(odds).all() and (odds > 1).all()
    p = (1 / odds[:, 0]) / (1 / odds).sum(axis=1)
    actual = grade(d, market).result.to_numpy().reshape(-1, 2)
    assert (actual[:, 0] == -actual[:, 1]).all()
    win = rng.random((len(p), n)) < p[:, None]
    win[:, 0] = actual[:, 0] > 0
    mask = np.empty((len(d), n), dtype=bool)
    mask[::2] = win
    mask[1::2] = ~win
    pushes = np.repeat(actual[:, 0] == 0, 2)
    net = mask * odds.flatten()[:, None] - 1
    net[pushes] = 0
    assert np.allclose(net[:, 0], grade(d, market).net)
    chance = np.column_stack([p, 1 - p]).flatten()
    mean = chance * odds.flatten() - 1
    var = chance * (1 - chance) * odds.flatten() ** 2
    mean[pushes] = var[pushes] = 0
    return net, mean, var


def reference(label, values):
    arr = values[1:]
    return dict(
        check=label,
        observed=values[0],
        median=np.median(arr),
        q025=np.quantile(arr, 0.025),
        q975=np.quantile(arr, 0.975),
        fraction_at_least=(1 + (arr >= values[0] - 1e-8).sum()) / len(values),
        runs=len(arr),
    )


def shortlist(profit, passed, signs, n):
    # Reproducible proxy for a manual final screen, never fed into the bot.
    chosen = list(np.argsort(-profit[:10], kind="stable")[:3])
    for j in np.argsort(-profit[10:], kind="stable") + 10:
        if not passed[j]:
            continue
        if all(
            np.count_nonzero(signs[j] & signs[k]) < 0.4 * min(n[j], n[k])
            for k in chosen
        ):
            chosen.append(j)
            if len(chosen) == 10:
                break
    assert len(chosen) == 10
    return chosen


def nba(runs=5000):
    d = history("nba", "ats").query("season>=2025").reset_index(drop=True)
    a, b = extended(d)
    flags = {**a, **b}
    c = pd.read_csv(CACHE / "nba_extended_candidates.csv").query(
        "n23_24>=50 and stress23_24>0"
    )
    initial = pd.read_csv(CACHE / "nba_ats_leaders.csv").query("selected")
    rules = initial.rule.tolist() + c.rule.tolist()
    valid = d.ats.notna().to_numpy()
    hit = np.stack([match(flags, r.split(" & "))[valid] for r in rules])
    d = d[valid].reset_index(drop=True)
    signs = hit[:, ::2].astype(np.int8) - hit[:, 1::2].astype(np.int8)
    assert (np.count_nonzero(signs, axis=1) == hit.sum(axis=1)).all()
    net, mean, var = draws(d, "ats", runs + 1, np.random.default_rng(260112))
    old = d.season.eq(2025).to_numpy()
    row = csr_matrix(hit[:, old], dtype=float)
    base = row @ net[old]
    old_stress = base - 0.05 * (row @ np.maximum(net[old], 0))
    passed = (old_stress > 0) & (hit[:, old].sum(1)[:, None] >= 25)
    passed[:10] = False
    assert (passed[10:, 0] == c.passed.to_numpy()).all()
    del old_stress
    end = csr_matrix(hit[:, ~old], dtype=float)
    recent = end @ net[~old]
    orig = passed[:, 0]
    # Compare the whole fixed list eligible before 2026 against its joint null.
    fixed = recent[orig]
    early_ok = passed & (recent > 0)
    assert early_ok[:, 0].sum() == 203
    checks = [
        reference("796 fixed • number positive in 2026", (fixed > 0).sum(0)),
        reference("796 fixed • best 2026 profit", fixed.max(0)),
    ]
    chosen = [rules.index(s) for s in c[c.selected].rule]
    ballot = np.sign(signs[chosen].sum(axis=0))
    take = np.column_stack([ballot > 0, ballot < 0]).ravel() & ~old
    checks.append(reference("Expanded preselected ten • 2026 profit", net[take].sum(0)))
    idx = np.r_[np.arange(10), np.flatnonzero(orig)]
    exp = (end @ mean[~old])[idx]
    sd = np.sqrt((end @ var[~old])[idx])
    z = (recent[idx] - exp[:, None]) / np.where(sd > 0, sd, np.inf)[:, None]
    maximum = z.max(axis=0)
    checks.append(reference("806 fixed • maximum standardized 2026 gain", maximum))
    tests = pd.DataFrame(
        dict(
            rule=np.array(rules)[idx],
            bets=hit[idx][:, ~old].sum(1),
            net=recent[idx, 0],
            expected=exp,
            z=z[:, 0],
            raw_p=(z >= z[:, :1] - 1e-8).mean(axis=1),
            max_adjusted=(maximum[None, :] >= z[:, :1] - 1e-8).mean(axis=1),
        )
    )
    tests["paper_key"] = tests.rule.map({v: k for k, v in RULES.items()})
    tests.to_csv(OUT / "nba_806_tests.csv", index=False)
    checks.extend(
        [
            reference("Replay both years • passed 2025", passed.sum(0)),
            reference(
                "Replay both years • positive after both screens", early_ok.sum(0)
            ),
        ]
    )
    base += recent
    net_result = []
    counts = np.count_nonzero(signs, axis=1)
    for i in range(runs + 1):
        choice = shortlist(base[:, i], early_ok[:, i], signs, counts)
        vote = signs[choice].sum(0)
        use = np.column_stack([vote > 0, vote < 0]).ravel()
        gain = net[use, i]
        net_result.append((gain.sum(), gain.mean(), len(gain)))
        if not i:
            (OUT / "proxy_rules.txt").write_text("\n".join(rules[k] for k in choice))
    frame = pd.DataFrame(net_result, columns=["profit", "roi", "bets"])
    checks.extend(
        [
            reference("Replay proxy • " + k, frame[k].to_numpy())
            for k in ["profit", "roi", "bets"]
        ]
    )
    frame.to_csv(OUT / "nba_random_shortlists.csv", index_label="run_0_is_actual")
    result = pd.DataFrame(checks)
    result.to_csv(OUT / "nba_null.csv", index=False, encoding="utf-8-sig")
    print(result.round(4).to_string(index=False))
    print(
        tests[tests.paper_key.notna()][["paper_key", "raw_p", "max_adjusted"]].round(4)
    )


if __name__ == "__main__":
    nba()
