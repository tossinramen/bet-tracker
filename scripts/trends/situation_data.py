"""Cache public schedules, box scores and archived full-game quotes for offline research."""

from concurrent.futures import ThreadPoolExecutor
import json
import time

import pandas as pd
import requests

from .download import CACHE

OUT = CACHE / "situations"
YEARS = range(2019, 2028)  # end years
LAST = "2026-12-27"
RELEASE = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
FEED = "https://api.actionnetwork.com/web/v2/scoreboard/ncaab?bookIds=15,30&date="


def get(url):
    for attempt in range(4):
        try:
            response = requests.get(url, timeout=30)
            response.raise_for_status()
            return response
        except requests.RequestException:
            if attempt == 3:
                raise
            time.sleep(2 ** (attempt + 1))


def scoreboard(day):
    path = OUT / "scores" / (day + ".json")
    if path.exists():
        return
    rows = []
    for g in get(FEED + day).json()["games"]:
        if g["status"] != "complete":
            continue
        box = g["boxscore"]
        odds = (box.get("latest_odds") or {}).get("game") or {}
        if odds.get("spread_home") is None:
            continue
        row = dict(action_id=g["id"], day=day, total=odds.get("total"))
        for side in ("home", "away"):
            tid = g[side + "_team_id"]
            row[side + "_action"] = tid
            row[side + "_label"] = next(
                t["display_name"] for t in g["teams"] if t["id"] == tid
            )
            row[side + "_score"] = box.get("total_" + side + "_points")
            row[side + "_moneyline"] = odds.get("ml_" + side)
            row[side + "_line"] = odds.get("spread_" + side)
            row[side + "_spread_odds"] = odds.get("spread_" + side + "_line")
        rows.append(row)
    path.write_text(json.dumps(rows), encoding="utf8")


def fetch():
    (OUT / "scores").mkdir(parents=True, exist_ok=True)
    days = set()
    for year in reversed(YEARS):
        for tag, prefix in [
            ("schedules", "mbb_schedule"),
            ("team_boxscores", "team_box"),
        ]:
            path = OUT / f"{prefix}_{year}.parquet"
            if not path.exists():
                r = get(f"{RELEASE}espn_mens_college_basketball_{tag}/{path.name}")
                if not r.content.startswith(b"PAR1"):
                    raise ValueError(path)
                path.write_bytes(r.content)
        d = pd.read_parquet(OUT / f"mbb_schedule_{year}.parquet")
        days.update(
            str(day).replace("-", "")
            for day in d.loc[d.status_type_completed, "game_date"]
            if str(day) <= LAST
        )
    with ThreadPoolExecutor(5) as pool:
        jobs = {day: pool.submit(scoreboard, day) for day in sorted(days, reverse=True)}
        for i, (day, job) in enumerate(jobs.items()):
            try:
                job.result()
            except Exception as error:
                print("Missing", day, error, flush=True)
            if i % 100 == 0:
                print(i, len(days), day, flush=True)


def refresh_pro():
    for path, url in [
        (
            "nfl.csv",
            "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv",
        ),
        (
            "pbp2026.parquet",
            "https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_2026.parquet",
        ),
        *[
            (f"nhl{day}.json", FEED.replace("ncaab", "nhl") + f"202612{day}")
            for day in range(19, 28)
        ],
    ]:
        if not (OUT / path).exists():
            (OUT / path).write_bytes(get(url).content)


def nfl():
    from .games import paired, lagged, decimal, CODES

    g = pd.read_csv(OUT / "nfl.csv", low_memory=False)
    g = g.loc[(g.season >= 2009) & (g.gameday <= LAST) & g.result.notna()].copy()
    for side in ("away_team", "home_team"):
        g[side] = g[side].replace(CODES)
    d = paired(g.rename(columns={"gameday": "day"}))
    d["qb"] = d.away_qb_name.where(d.home == 0, d.home_qb_name)
    d["handicap"] = d.spread_line * (1 - 2 * d.home)
    d["cover"] = d.margin + d.handicap
    d["ats"] = pd.Series(decimal(d.spread_odds)).where(d.cover.notna())
    old = pd.read_parquet(
        CACHE / "nfl_history.parquet",
        columns=["season", "game_id", "team", "epa", "drops"],
    )
    p = pd.read_parquet(
        OUT / "pbp2026.parquet",
        columns=["game_id", "posteam", "play_type", "qb_dropback", "qb_spike", "epa"],
    )
    p = p[p.play_type.isin(["pass", "run"]) & p.qb_dropback.eq(1) & p.qb_spike.ne(1)]
    fresh = (
        p.groupby(["game_id", "posteam"])
        .epa.agg(["sum", "count"])
        .reset_index()
        .rename(columns={"posteam": "team", "sum": "epa", "count": "drops"})
    )
    d = d.merge(
        pd.concat([old[old.season < 2026].drop(columns="season"), fresh]),
        on=["game_id", "team"],
        how="left",
        validate="1:1",
    )
    assert (
        d.loc[
            (d.season >= 2014)
            & (d.groupby(["season", "team"]).cumcount(ascending=False) > 0),
            "drops",
        ]
        .gt(0)
        .all()
    )
    group = d.groupby(["season", "team"])
    for key in ["handicap", "weekday", "gametime", "week", "location"]:
        d["prev_" + key] = group[key].shift()
    d = lagged(d)
    # A tie counts as half a win for standings, but is not a win in a streak.
    d["last4"] = (
        (d.margin > 0)
        .groupby([d.season, d.team])
        .transform(lambda v: v.shift().rolling(4).sum())
    )
    return d


def nhl():
    from .games import paired, lagged

    old = pd.read_parquet(CACHE / "nhl_history.parquet")
    keep = [
        "season",
        "game_id",
        "day",
        "home_team",
        "away_team",
        "home_score",
        "away_score",
        "home_moneyline",
        "away_moneyline",
    ]
    g = old.loc[(old.home == 1) & (old.day < "2026-12-19"), keep]
    aliases = {"NJ": "NJD", "TB": "TBL", "LA": "LAK", "SJ": "SJS"}
    tail = []
    for day in range(19, 28):
        for game in json.loads((OUT / f"nhl{day}.json").read_bytes())["games"]:
            if game["status"] != "complete":
                continue
            box = game["boxscore"]
            names = {t["id"]: aliases.get(t["abbr"], t["abbr"]) for t in game["teams"]}
            row = dict(
                season=2026, game_id="AN" + str(game["id"]), day=f"2026-12-{day}"
            )
            for side in ("away", "home"):
                row[side + "_team"] = names[game[side + "_team_id"]]
                row[side + "_score"] = box[f"total_{side}_points"]
                row[side + "_moneyline"] = box["latest_odds"]["game"]["ml_" + side]
            tail.append(row)
    extra = pd.DataFrame(tail)
    keys = ["day", "away_team", "home_team", "home_score", "away_score"]
    expected = old[(old.home == 1) & (old.day >= "2026-12-19")]
    assert len(expected.merge(extra, on=keys, validate="1:1")) == len(expected)
    g = pd.concat([g, extra], ignore_index=True)
    g["game_id"] = g.game_id.astype(str)
    assert (g.home_score != g.away_score).all()
    return lagged(paired(g))


def schedules():
    frames = []
    for year in YEARS:
        g = pd.read_parquet(OUT / f"mbb_schedule_{year}.parquet")
        g = g[g.status_type_completed & (g.home_score > 0) & (g.away_score > 0)].copy()
        g["day"] = g.game_date.astype(str)
        g = g[g.day <= LAST]
        g["season"] = year - 1
        t = pd.read_parquet(
            OUT / f"team_box_{year}.parquet",
            columns=["game_id", "team_id", "team_score", "total_turnovers"],
        )
        for side in ["away", "home"]:
            g = g.merge(
                t.rename(
                    columns={
                        "team_id": side + "_id",
                        "team_score": side + "_score",
                        "total_turnovers": side + "_tov",
                    }
                ),
                on=["game_id", side + "_id", side + "_score"],
                how="left",
                validate="1:1",
            )
        frames.append(
            g[
                ["season", "game_id", "day", "neutral_site", "conference_competition"]
                + [
                    s + "_" + k
                    for s in ["home", "away"]
                    for k in ["id", "display_name", "score", "tov"]
                ]
            ]
        )
    g = pd.concat(frames, ignore_index=True)
    # No same-day ordering assumption for doubleheaders or games straddling midnight.
    keys = pd.concat([g.day + "_" + g[s + "_id"].astype(str) for s in ["away", "home"]])
    return g.drop(index=keys[keys.duplicated(False)].index).reset_index(drop=True)


def attach(g, lines):
    """Infer the ID crosswalk from unique score pairs, then check both IDs and scores."""
    import numpy as np

    scores = ["day", "home_score", "away_score"]
    seeds = g[~g.duplicated(scores, False)].merge(
        lines[~lines.duplicated(scores, False)], on=scores, validate="1:1"
    )
    pairs = pd.concat(
        [
            seeds[[s + "_action", s + "_id"]].set_axis(["action", "espn"], axis=1)
            for s in ["away", "home"]
        ]
    )
    counts = pairs.value_counts().rename("matches").reset_index()
    strong = counts[
        (counts.matches >= 4)
        & (counts.matches > 0.9 * counts.groupby("action").matches.transform("sum"))
    ]
    mapping = strong.set_index("action").espn
    for s in ("home", "away"):
        lines[s + "_id"] = lines[s + "_action"].map(mapping)
    keys = scores + ["home_id", "away_id"]
    valid = lines.home_line.eq(-lines.away_line) & lines.home_line.abs().le(65)
    for s in ("home", "away"):
        valid &= lines[s + "_spread_odds"].abs().between(100, 150)
    valid &= ~lines.duplicated(keys, False)
    odds = lines[valid].dropna(subset=keys).copy()
    odds["total"] = odds.total.where(odds.total.between(80, 250))
    g = g.merge(odds, on=keys, how="left", validate="1:1")
    # A grossly contradictory ML is a warning about side or line quality.
    bad = ((g.home_line >= 3) & (g.home_moneyline < -110)) | (
        (g.away_line >= 3) & (g.away_moneyline < -110)
    )
    g.loc[
        bad,
        [
            "home_line",
            "away_line",
            "home_moneyline",
            "away_moneyline",
            "home_spread_odds",
            "away_spread_odds",
            "total",
        ],
    ] = np.nan
    return g


def college():
    from .games import paired, decimal, lagged

    g = schedules()
    rows = []
    for day in sorted(g.day.unique()):
        path = OUT / "scores" / (day.replace("-", "") + ".json")
        rows.extend(json.loads(path.read_text(encoding="utf8")))
    lines = pd.DataFrame(rows)
    lines["day"] = pd.to_datetime(lines.day, format="%Y%m%d").dt.strftime("%Y-%m-%d")
    g = attach(g, lines)
    coverage = g.groupby("season").agg(
        games=("game_id", "size"), priced=("home_line", "count"), last=("day", "max")
    )
    coverage.to_csv(OUT / "coverage.csv")
    print(coverage)
    d = paired(g.rename(columns={"home_id": "home_team", "away_id": "away_team"}))
    d["handicap"] = d.home_line.where(d.home == 1, d.away_line)
    d["cover"] = d.handicap + d.margin
    d["ats"] = pd.Series(decimal(d.spread_odds)).where(d.cover.notna())
    d["giveaways"] = d.home_tov.where(d.home == 1, d.away_tov)
    d["label"] = d.home_display_name.where(d.home == 1, d.away_display_name)
    d = lagged(d)
    group = d.groupby(["season", "team"])
    # Match NBAForm exactly, including missing turnovers propagating to the average.
    d["avg_giveaways"] = d.avg_giveaways.where(
        d.n
        == (
            d.giveaways.notna().groupby([d.season, d.team]).cumsum()
            - d.giveaways.notna().astype(int)
        )
    )
    for field in ("allowed_score", "cover"):
        d[field + "5"] = group[field].transform(lambda x: x.shift().rolling(5).mean())
    return d


if __name__ == "__main__":
    fetch()
    refresh_pro()
