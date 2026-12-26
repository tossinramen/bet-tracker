"""Audit the live NBA averages against the local log and compare exact ATS selections."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import json

import pandas as pd

from signals.markets import get
from signals.trend_data import nba_allowed
from signals.trend_rules import nba_pick
from .download import CACHE
from .nba_spreads import games


def source(pair):
    year, num = pair
    f = CACHE / f"nba_schedule_{year}_{num}.json"
    if not f.exists():
        data = get(
            f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{num}/schedule",
            season=year,
            seasontype=2,
        )
        f.write_text(json.dumps(data["events"]))
    return year, str(num), json.loads(f.read_text())


def audit(d):
    aliases = {
        "GS": "GSW",
        "SA": "SAS",
        "NY": "NYK",
        "UTAH": "UTA",
        "WSH": "WAS",
        "NO": "NOP",
        "PHO": "PHX",
    }
    result = []
    idx = d.set_index(["espn_id", "team"])
    with ThreadPoolExecutor(4) as pool:
        for year, num, events in pool.map(
            source, [(y, n) for y in [2026, 2027] for n in range(1, 31)]
        ):
            for e in events:
                club = next(
                    c["team"]["abbreviation"]
                    for c in e["competitions"][0]["competitors"]
                    if str(c["team"]["id"]) == num
                )
                key = (str(e["id"]), aliases.get(club, club))
                if key not in idx.index:
                    continue
                r = idx.loc[key]
                out = nba_allowed(
                    events, num, key[0], dt.date.fromisoformat(r.day), year
                )
                result.append(
                    dict(day=r.day, id=key[0], team=key[1], local=r.allowed, live=out)
                )
    t = pd.DataFrame(result)
    t.to_csv(CACHE / "nba_form_check.csv", index=False)
    diff = t[(t.live != t.local) & ~(t.live.isna() & t.local.isna())]
    print(len(t), len(diff), diff.head(8).to_string())
    assert len(t) == len(d) and diff.empty


def verify(full=False):
    d = games()
    d = d[(d.season >= 2025) & d.ats.notna()]
    if full:
        audit(d)
    selected = set()
    rows = iter(d.itertuples())
    for a, h in zip(rows, rows, strict=True):
        assert a.game_id == h.game_id and not a.home and h.home
        choice = nba_pick([a.allowed, h.allowed], a.total, [a.ml, h.ml])
        if choice:
            selected.add((a.game_id, (a, h)[choice[0]].team))
    prior = pd.read_csv(CACHE / "nba_ats_picks.csv", dtype={"game_id": str}).query(
        "strategy=='leader'"
    )
    assert selected == set(zip(prior.game_id, prior.team))
    print(len(selected), "NBA ATS selections matched")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedules", action="store_true")
    verify(parser.parse_args().schedules)
