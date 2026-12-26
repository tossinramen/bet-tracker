"""Build data/nba_results.json from local season files. Upload it once per season.

Usage: python -m scripts.trends.seed_nba_results <folder with lines_*.parquet and T_logs_*.parquet> 2026-27
"""

import datetime as dt
import json
import sys
from pathlib import Path

import pandas as pd

from signals.book_trends import games_by_start
from signals.markets import schedule
from signals.nba_results import NBAResults

ROOT = Path(__file__).resolve().parents[2]


def build(folder, season):
    logs = pd.read_parquet(folder / f"T_logs_{season}.parquet")
    lines = pd.read_parquet(folder / f"lines_{season}.parquet")
    # 002 is the regular season. The NBA Cup final has another prefix and does not count.
    logs = logs[logs.GAME_ID.astype(str).str.startswith("002")]
    closing = {}
    for r in lines.itertuples():
        closing.setdefault((r.date, r.away, r.home), []).append((r.home_line, r.away_pts, r.home_pts))
    games, notes = {}, []
    for gid, pair in logs.groupby("GAME_ID"):
        if len(pair) != 2:
            raise ValueError(f"{gid}: expected two team rows")
        x = pair.iloc[0]
        a, b = (x.TEAM_ABBREVIATION, x.OPP) if "@" in x.MATCHUP else (x.OPP, x.TEAM_ABBREVIATION)
        pts = dict(zip(pair.TEAM_ABBREVIATION, pair.PTS.astype(int)))
        tov = dict(zip(pair.TEAM_ABBREVIATION, pair.TOV.astype(int)))
        day = str(x.GAME_DATE)[:10]
        line = None
        for home_line, ap, hp in closing.get((day, a, b), []):
            if (ap, hp) != (pts[a], pts[b]):
                notes.append(f"{day} {a}@{b}: score disagrees {ap}-{hp} vs {pts[a]}-{pts[b]}")
            elif pd.notna(home_line):
                line = -float(home_line)
        if line is None:
            notes.append(f"{day} {a}@{b}: no closing line")
        noon = dt.datetime.fromisoformat(day + "T17:00+00:00")
        games[f"nba-{a}-{b}-{day}".lower()] = dict(
            a=a,
            b=b,
            line=line,
            score=[int(pts[a]), int(pts[b])],
            tov=[int(tov[a]), int(tov[b])],
            start=int(noon.timestamp()),
        )
    return dict(season=int(season[:4]), games=games), notes


if __name__ == "__main__":
    data, notes = build(Path(sys.argv[1]), sys.argv[2])
    (ROOT / "data" / "nba_results.json").write_text(json.dumps(data, separators=(",", ":")))
    # Upcoming games are included so a game played before the upload is still known.
    store = NBAResults(ROOT / "data")
    store.sync(games_by_start("nba", schedule("nba")))
    print(len(data["games"]), "finished,", len(store.data["games"]), "in total")
    print(*notes, sep="\n")
