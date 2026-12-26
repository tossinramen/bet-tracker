"""Repeat the entire expanded NBA ATS screen under random paired market outcomes.
The fixtures, pregame features (including lagged ATS history), prices and pushes stay fixed.
Requires numba for efficient bit counts. No live inputs.
"""

import numpy as np
import pandas as pd
from numba import njit, prange, set_num_threads
from .walk_audit import OUT, history, portfolio
from .nba_more import extended
from .search import bits, one_side
from .null_audit import draws
from .download import CACHE


@njit
def count(a):
    a = a - ((a >> np.uint64(1)) & np.uint64(0x5555555555555555))
    a = (a & np.uint64(0x3333333333333333)) + (
        (a >> np.uint64(2)) & np.uint64(0x3333333333333333)
    )
    return (
        ((a + (a >> np.uint64(4))) & np.uint64(0x0F0F0F0F0F0F0F0F))
        * np.uint64(0x0101010101010101)
    ) >> np.uint64(56)


@njit(parallel=True)
def rank(block, sim, number):
    result = np.empty((len(sim), len(block)), dtype=np.float64)
    for i in prange(len(sim)):
        for j in range(len(block)):
            w = 0
            for k in range(block.shape[1]):
                w += int(count(block[j, k] & sim[i, k]))
            losses = number[j] - w
            # The original training score uses millipoints at -110, with payouts reduced 5%.
            result[i, j] = (864 * w / 1000 - losses) / np.sqrt(
                max(746 * w / 1000 + losses, 0.001)
            )
    return result


def candidates(flags, train, valid):
    pool = [(j, bits(x[train])) for j, x in enumerate(flags.values())]
    pool = [k for k in pool if k[1].bit_count() >= 120]
    even = bits(np.arange(train.sum()) % 2 == 0)
    seen = set()
    width = (train.sum() + 7) // 8

    def walk(start, mask, path):
        for i in range(start, len(pool)):
            j, v = pool[i]
            sub = mask & v
            if sub.bit_count() < 120:
                continue
            r = path + [j]
            if len(r) < 4:
                yield from walk(i + 1, sub, r)
            use = one_side(sub, even) & valid
            if use.bit_count() < 120:
                continue
            sig = hash(use.to_bytes(width, "little"))
            if sig in seen:
                continue
            seen.add(sig)
            yield use, r + [len(flags)] * (4 - len(r))

    yield from walk(0, (1 << int(train.sum())) - 1, [])


def training(flags, d, sim):
    from itertools import islice

    train = d.season.le(2022).to_numpy()
    ok = d.ats.notna().to_numpy()
    width = int((train.sum() + 63) // 64 * 8)
    valid = bits(ok[train])
    nonpush = bits(d.cover[train].ne(0))
    wins = np.zeros((len(sim), width // 8), dtype=np.uint64)
    for i, v in enumerate(sim):
        wins[i] = np.frombuffer(
            bits(v[train] > 0).to_bytes(width, "little"), dtype="<u8"
        )
    iterator = candidates(flags, train, valid)
    top = np.empty((len(sim), 0))
    codes = np.empty((len(sim), 0, 4), dtype=np.uint8)
    lex = np.r_[np.argsort(np.argsort(list(flags))) + 1, 0]
    weights = np.array([132**3, 132**2, 132, 1])
    saved = np.empty(0, dtype=np.int64)
    total = 0
    while block := list(islice(iterator, 32768)):
        mat = np.frombuffer(
            b"".join(k.to_bytes(width, "little") for k, _ in block), dtype="<u8"
        ).reshape(len(block), -1)
        n = np.array([(k & nonpush).bit_count() for k, _ in block], dtype=np.int64)
        score = rank(mat, wins, n)
        assert np.isfinite(score).all()
        keys = np.array([r for _, r in block], dtype=np.uint8)
        support = np.array([k.bit_count() for k, _ in block], dtype=np.int64)
        tie = support * 132**4 + lex[keys] @ weights
        joined = np.concatenate((top, score), axis=1)
        keep = np.argpartition(joined, -20000, axis=1)[:, -20000:]
        v = np.empty((len(sim), 20000, 4), dtype=np.uint8)
        nxt = np.empty_like(keep)
        for i, ids in enumerate(keep):
            # Original heap breaks equal win/loss scores by support, then rule text.
            order = np.r_[saved[i] if len(saved) else saved, tie]
            boundary = joined[i, ids[0]]
            tied = np.flatnonzero(joined[i] == boundary)
            if len(tied) > 1:
                loc = np.flatnonzero(joined[i, ids] == boundary)
                ids[loc] = tied[np.argsort(order[tied])[-len(loc) :]]
            nxt[i] = order[ids]
            v[i] = np.concatenate([codes[i], keys])[ids]
        saved = nxt
        top = np.take_along_axis(joined, keep, axis=1)
        codes = v
        total += len(block)
        if total % 262144 == 0:
            print("ranked", total, flush=True)
    assert total == 1550952 and (top > 0).all()
    return top, codes


@njit(parallel=True)
def gate(f, keys, ix, a):
    result = np.empty((len(ix), 3))
    for i in prange(len(ix)):
        x, y, z, w = keys[ix[i]]
        n = 0
        gain = squares = 0.0
        for j in range(0, len(a), 2):
            left = f[x, j] & f[y, j] & f[z, j] & f[w, j]
            right = f[x, j + 1] & f[y, j + 1] & f[z, j + 1] & f[w, j + 1]
            if left != right:
                v = a[j + int(right)]
                gain += v
                squares += v * v
                n += 1
        result[i, 0] = n
        result[i, 1] = gain
        result[i, 2] = gain / np.sqrt(max(squares, 0.0001))
    return result


def run(runs=200):
    set_num_threads(4)
    d = history("nba", "ats")
    base, new = extended(d)
    flags = {**base, **new}
    ok = d.ats.notna().to_numpy()
    assert np.all(ok[::2] == ok[1::2])
    sim = np.zeros((runs + 1, len(d)))
    sim[:, ok] = draws(d[ok], "ats", runs + 1, np.random.default_rng(4431))[0].T
    top, codes = training(flags, d, sim)
    features = np.stack(
        [f.to_numpy() for f in flags.values()] + [np.ones(len(d), bool)]
    )
    train = d.season.le(2022).to_numpy()
    early = d.season.between(2023, 2024).to_numpy() & ok
    late = d.season.eq(2025).to_numpy() & ok
    test = d.season.eq(2026).to_numpy() & ok

    def hit(f, r):
        a = f[r[:, 0]] & f[r[:, 1]] & f[r[:, 2]] & f[r[:, 3]]
        return a & ~a.reshape(len(a), -1, 2)[:, :, ::-1].reshape(a.shape)

    results = []
    for i, net in enumerate(sim):
        stress = np.where(net > 0, (1 + net * 0.95) - 1, net)
        keys = codes[i]
        ix = np.flatnonzero(((keys >= len(base)) & (keys < len(flags))).any(1))
        for part, minimum in [(early, 50), (late, 25)]:
            n, gains, quality = gate(
                np.ascontiguousarray(features[:, part]), keys, ix, stress[part]
            ).T
            near = np.flatnonzero((n >= minimum) & (np.abs(gains) < 1e-10))
            if len(near):
                for j, mask in zip(near, hit(features[:, part], keys[ix[near]])):
                    gains[j] = stress[part][mask].sum()
            first = (n >= minimum) & (gains > 0)
            ix = ix[first]
        # Preserve NumPy summation order for near-tied scores in the original search.
        for part in (early, late):
            hits = hit(features[:, part], keys[ix])
            gains = stress[part]
            for j, mask in zip(ix, hits):
                values = gains[mask]
                top[i, j] = min(
                    top[i, j], values.sum() / max(0.01, np.linalg.norm(values))
                )
        chosen = []
        masks = []
        for j in ix[np.argsort(-top[i, ix])]:
            h = hit(features, keys[[j]])[0] & ok
            pick = h & ~test
            if all(
                (pick & u).sum() < 0.4 * min(pick.sum(), (u & ~test).sum())
                for u in masks
            ):
                masks.append(h)
                chosen.append([list(flags)[k] for k in keys[j] if k < len(flags)])
            if len(masks) == 10:
                break
        if i == 0:
            expected = pd.read_csv(CACHE / "nba_extended_audit.csv").query("selected")
            assert [" & ".join(k) for k in chosen] == expected.rule.tolist(), chosen
            assert len(ix) == 796, len(ix)
        use = portfolio(masks)
        row = dict(run=i, validated=len(ix), chosen=len(masks))
        for name, period in [
            ("train", train),
            ("validate", early | late),
            ("test", test),
        ]:
            a = net[use & period]
            row.update(
                {
                    name + "_bets": len(a),
                    name + "_net": a.sum(),
                    name + "_roi": a.mean(),
                }
            )
        results.append(row)
        if i % 25 == 0 or i == runs:
            pd.DataFrame(results).to_csv(OUT / "full_search.csv", index=False)
            print(i, row, flush=True)


if __name__ == "__main__":
    run()
