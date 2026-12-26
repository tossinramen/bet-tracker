"""One row per game and decision time, oriented to outcome 0. Only information available at the cutoff,
apart from the later price `p5` and the result `won`, which are used for grading."""
import json

import numpy as np
import pandas as pd

from .fetch_trades import BR, ROOT

ST = BR / "strategy"


def jl(name):
    with (ST / name).open(encoding="utf8") as f:
        return {r["slug"]: r for r in map(json.loads, f) if r}


def nhl():
    idx = json.loads((ST / "nhl_extended.json").read_bytes())
    P, K = jl("nhl_poly.jsonl") | jl("nhl_poly_extra.jsonl"), jl("nhl_kal.jsonl")
    hist = pd.read_parquet(ROOT / "data/trends/nhl_matched.parquet")
    am = lambda m: np.where(m < 0, -m / (100 - m), 100 / (100 + m))
    hist["oi"], hist["other"] = am(hist.open_ml_home), am(hist.open_ml_away)
    hist["fair_home"] = hist.oi / (hist.oi + hist.other)
    book = {(r.day, r.home_team): r.fair_home for r in hist[hist.home == 1].itertuples()}
    alias = dict(CAL="CGY", LAS="VGK", MON="MTL", NJ="NJD", SJ="SJS", TB="TBL", UTAH="UTA")
    for s, p in P.items():
        g, k = idx[s], K.get(s)
        shot = lambda d, m: (lambda v: v if v and v[1] <= 21600 and v[2] >= 15 else None)(d["shots"].get(str(m))) if d else None
        home = alias.get(s.upper().split("-")[2], s.upper().split("-")[2])
        fair = book.get((g.get("day", s[-10:]), home), np.nan)
        for m, prev in ((60, 120), (20, 60)):
            a, b, pa, end = shot(p, m), shot(k, m), shot(p, prev), shot(p, 5)
            if not a:
                continue
            yield dict(
                sport="nhl", slug=s, start=g["start"], mins=m, p=a[0], op=p["op"], prev=pa[0] if pa else np.nan,
                k=b[0] if b else np.nan, kop=k["op"] if k else np.nan, age=a[1], kage=b[1] if b else np.nan,
                usd0=a[3], usd1=a[4], n0=a[5], n1=a[6], kusd0=b[3] if b else np.nan, kusd1=b[4] if b else np.nan,
                book_open=1 - fair, p5=end[0] if end else np.nan, won=int(g["winner"] == 0),
            )


def nfl():
    n = pd.read_csv(ROOT / "scripts/nfl_moneylines.csv")
    for r in n.itertuples():
        for m in (60, 20):
            yield dict(
                sport="nfl", slug=r.slug, start=r.start, mins=m, p=getattr(r, f"price_{m}"), op=r.opening,
                prev=r.price_60 if m == 20 else np.nan, k=getattr(r, f"k_{m}"), kop=r.k_open, age=np.nan, kage=np.nan,
                usd0=getattr(r, f"buys_a_{m}"), usd1=getattr(r, f"buys_b_{m}"), p5=r.price_5, won=int(r.winner == 0),
            )


def nba():
    c = pd.read_csv(ST / "checkpoints.csv")
    flip = c.side == 1
    c["p0"] = np.where(flip, 1 - c.price, c.price)
    c["o0"] = np.where(flip, 1 - c.op, c.op)
    c["w0"] = np.where(flip, 1 - c.win, c.win)
    P = c.pivot(index="slug", columns="mins", values="p0")
    flow = {k: v["t20"]["usd"] for f in ("flow_sample.jsonl", "extra_flow.jsonl") for k, v in jl(f).items()}
    for r in c[c.mins.isin([60, 20])].itertuples():
        q = P.loc[r.slug]
        u = flow.get(r.slug, [np.nan] * 2) if r.mins == 20 else [np.nan] * 2
        yield dict(
            sport="nba", slug=r.slug, start=r.start, mins=r.mins, p=r.p0, op=r.o0, prev=q[120 if r.mins == 60 else 60],
            k=np.nan, kop=np.nan, age=r.age * 60, kage=np.nan, usd0=u[0], usd1=u[1], p5=q[5], won=r.w0,
        )


def build():
    d = pd.DataFrame([r for f in (nba, nfl, nhl) for r in f()])
    d = d[(d.p > 0.02) & (d.p < 0.98)].reset_index(drop=True)
    et = pd.to_datetime(d.start, unit="s", utc=True).dt.tz_convert("America/New_York")
    d["day"] = et.dt.strftime("%Y-%m-%d")
    d["season"] = np.where(et.dt.month >= 9, et.dt.year, et.dt.year - 1)
    d["week"] = (d.start // 86400 + 7) // 7 * 10 + d.season % 10
    d["share"] = d.usd0 / (d.usd0 + d.usd1)
    d["kshare"] = d.kusd0 / (d.kusd0 + d.kusd1)
    d["usd"] = d.usd0 + d.usd1
    return d


if __name__ == "__main__":
    d = build()
    out = ROOT / "data/market_research"
    out.mkdir(exist_ok=True, parents=True)
    d.to_parquet(out / "panel.parquet")
    print(d.groupby(["sport", "season", "mins"])[["slug", "k", "share", "prev", "p5", "book_open"]].count())
