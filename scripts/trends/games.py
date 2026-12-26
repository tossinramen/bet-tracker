"""Build paired rows (away, home) and strictly lagged situational features."""

import numpy as np
import pandas as pd
from .download import ROOT, CACHE, LAST

LOCAL = ROOT.parent / "lolmodel"
CODES = {"OAK": "LV", "SD": "LAC", "STL": "LA"}


def decimal(line):
    line = line.where(line.abs() >= 100)
    return 1 + np.where(line > 0, line / 100, -100 / line)


def other(x):
    """Opposing rows, preserving the index."""
    return x.iloc[np.arange(len(x)) ^ 1].set_axis(x.index)


def paired(g):
    frames = []
    for side in ["away", "home"]:
        frame = g.copy()
        frame["home"] = int(side == "home")
        for field in ["team", "score", "moneyline", "spread_odds", "coach", "sog"]:
            if side + "_" + field in g:
                frame[field] = g[side + "_" + field]
        frames.append(frame)
    d = pd.concat(frames).sort_values(["day", "game_id", "home"]).reset_index(drop=True)
    assert not d.duplicated(["day", "team"]).any()
    assert d.game_id.eq(other(d.game_id)).all()
    d["opp"] = other(d.team)
    d["margin"] = d.score - other(d.score)
    d["win"] = (np.sign(d.margin) + 1) / 2
    d["ml"] = decimal(d.moneyline)
    return d


def nfl():
    g = pd.read_csv(CACHE / "games.csv", low_memory=False)
    g = g[(g.season >= 2014) & (g.gameday <= LAST) & g.result.notna()].copy()
    for side in ["home_team", "away_team"]:
        g[side] = g[side].replace(CODES)
    d = paired(g.rename(columns={"gameday": "day"}))
    local = LOCAL / "nfl/data"
    scores = pd.read_parquet(local / "margin_teamgames.parquet")
    scores = scores[scores.gameday <= LAST]
    check = scores.merge(d, on=["game_id", "team"], validate="1:1")
    assert len(check) == len(scores) and (check.pf == check.score).all()
    print("Local scores verified", len(check) // 2)
    d["handicap"] = d.spread_line * (1 - 2 * d.home)
    d["cover"] = d.margin + d.handicap
    d["ats"] = decimal(d.spread_odds)
    stats, plays = [], []
    for year in range(2014, 2027):
        stats.append(pd.read_csv(CACHE / f"team{year}.csv"))
        path = CACHE if year < 2018 else local / "cache/epa"
        p = pd.read_parquet(
            path / f"pbp_epa_{year}.parquet",
            columns=[
                "game_id",
                "posteam",
                "play_type",
                "qb_dropback",
                "qb_spike",
                "epa",
            ],
        )
        p = p[
            p.play_type.isin(["pass", "run"]) & (p.qb_dropback == 1) & (p.qb_spike != 1)
        ]
        plays.append(
            p.groupby(["game_id", "posteam"]).epa.agg(["count", "sum"]).reset_index()
        )
    p = pd.concat(plays).rename(
        columns={"posteam": "team", "count": "drops", "sum": "epa"}
    )
    p["team"] = p.team.replace(CODES)
    t = pd.concat(stats)
    t["giveaways"] = t.passing_interceptions + t.fumbles_lost_total
    d = d.merge(
        t[["game_id", "team", "giveaways", "passing_yards", "rushing_yards"]],
        on=["game_id", "team"],
        how="left",
        validate="1:1",
    )
    d = d.merge(p, on=["game_id", "team"], how="left", validate="1:1")
    assert d.giveaways.notna().all() and d.game_id.eq(other(d.game_id)).all()
    # A missing final observation cannot affect a later feature.
    assert (
        d.loc[d.groupby(["season", "team"]).cumcount(ascending=False) > 0, "drops"]
        .gt(0)
        .all()
    )
    print(
        "Games with local PBP",
        d.loc[(d.season >= 2018) & d.drops.notna(), "game_id"].nunique(),
    )
    return lagged(d)


def lagged(d):
    group = d.groupby(["season", "team"], sort=False)
    d["n"] = group.cumcount()
    d["rest"] = pd.to_datetime(d.day).groupby([d.season, d.team]).diff().dt.days
    fields = [
        "home",
        "win",
        "score",
        "margin",
        "giveaways",
        "cover",
        "sog",
        "ot",
        "three",
        "boards",
    ]
    for key in fields:
        if key in d:
            d["prev_" + key] = group[key].shift()
    d["prev_allowed"] = d.prev_score - d.prev_margin
    d["last4"] = group.win.transform(lambda v: v.shift().rolling(4).sum())
    d["last2"] = group.win.transform(lambda v: v.shift().rolling(2).sum())
    for key in [
        "win",
        "score",
        "margin",
        "passing_yards",
        "rushing_yards",
        "sog",
        "epa",
        "drops",
        "three",
        "boards",
        "giveaways",
    ]:
        if key in d:
            d["avg_" + key] = group[key].transform(
                lambda x: x.shift().expanding().mean()
            )
    d["allowed_score"] = other(d.score)
    d["allowed"] = group.allowed_score.transform(lambda x: x.shift().expanding().mean())
    if "epa" in d:
        d["pass_rate"] = d.avg_epa / d.avg_drops
        d["opp_epa"] = other(d.epa)
        d["opp_drops"] = other(d.drops)
        d["pass_allowed"] = group.opp_epa.transform(
            lambda x: x.shift().cumsum()
        ) / group.opp_drops.transform(lambda x: x.shift().cumsum())
    return d


def nhl():
    import json

    local = LOCAL / "nhl/data"
    g = pd.read_csv(local / "nhl_games.csv")
    odds = pd.read_csv(local / "odds.csv")
    g = g[g.date <= "2026-12-18"].merge(
        odds,
        how="left",
        on=["nhl_game_id", "home_abbr", "away_abbr", "date"],
        validate="1:1",
    )
    extra = []
    for day in range(19, 25):
        for game in json.loads((CACHE / f"nhl{day}.json").read_bytes())["games"]:
            if game["gameType"] != 2 or game["gameState"] not in ("OFF", "FINAL"):
                continue
            row = dict(
                date=game["gameDate"],
                season=game["season"],
                nhl_game_id=game["id"],
                result_type=game["gameOutcome"]["lastPeriodType"],
            )
            for side in ["home", "away"]:
                t = game[side + "Team"]
                row.update(
                    {
                        side + "_abbr": t["abbrev"],
                        side + "_score": t["score"],
                        side + "_sog": t["sog"],
                    }
                )
            extra.append(row)
    g = pd.concat([g, pd.DataFrame(extra)], ignore_index=True)
    assert g.nhl_game_id.is_unique and g.home_score.ne(g.away_score).all()
    g["season"] //= 10000
    g["ot"] = (g.result_type != "REG").astype(int)
    d = paired(
        g.rename(
            columns={
                "date": "day",
                "nhl_game_id": "game_id",
                "home_abbr": "home_team",
                "away_abbr": "away_team",
                "close_ml_home": "home_moneyline",
                "close_ml_away": "away_moneyline",
            }
        )
    )
    print(
        "Regular season games", len(g), "of which", len(extra), "from NHL daily scores"
    )
    return lagged(d)


def nba():
    local = LOCAL / "nba/data/sim"
    logs, prices = [], []
    for y in range(2019, 2027):
        tag = f"{y}-{(y+1)%100:02d}.parquet"
        t = pd.read_parquet(local / ("T_logs_" + tag))
        logs.append(t[t.SEASON_TYPE == "Regular Season"].assign(season=y))
        lines = pd.read_parquet(local / ("lines_" + tag))
        prices.append(
            lines[lines.completed & (lines.season_type == "reg")][
                [
                    "date",
                    "home",
                    "away",
                    "home_pts",
                    "away_pts",
                    "ml_home",
                    "ml_away",
                    "total",
                ]
            ]
        )
    t = pd.concat(logs)
    t = t[t.GAME_DATE <= "2026-12-23"]
    # Both teams are marked away for some neutral-site games. Use the listed side.
    designated = set(
        pd.concat(prices)[["date", "home"]].itertuples(index=False, name=None)
    )
    neutral = t.groupby("GAME_ID").HOME.transform("sum") == 0
    t.loc[neutral, "HOME"] = [
        int((r.GAME_DATE, r.TEAM_ABBREVIATION) in designated)
        for r in t[neutral].itertuples()
    ]
    frame = t[t.HOME == 1][
        ["GAME_ID", "season", "GAME_DATE", "TEAM_ABBREVIATION", "OPP", "MIN", "PTS"]
    ].rename(
        columns=dict(
            GAME_ID="game_id",
            GAME_DATE="day",
            TEAM_ABBREVIATION="home_team",
            OPP="away_team",
            PTS="home_score",
        )
    )
    away = t[t.HOME == 0][["GAME_ID", "TEAM_ABBREVIATION", "PTS"]].rename(
        columns=dict(GAME_ID="game_id", TEAM_ABBREVIATION="away_team", PTS="away_score")
    )
    frame = frame.merge(away, on=["game_id", "away_team"], validate="1:1")
    assert len(frame) * 2 == len(t)
    odds = pd.concat(prices).rename(
        columns=dict(
            date="day",
            home="home_team",
            away="away_team",
            ml_home="home_moneyline",
            ml_away="away_moneyline",
        )
    )
    g = frame.merge(
        odds, how="left", on=["day", "home_team", "away_team"], validate="1:1"
    )
    verified = g.home_score.eq(g.home_pts) & g.away_score.eq(g.away_pts)
    g.loc[~verified, ["home_moneyline", "away_moneyline", "total"]] = np.nan
    g["ot"] = (g.MIN > 240).astype(int)
    d = paired(g)
    detail = t[["GAME_ID", "TEAM_ABBREVIATION", "TOV", "FG3_PCT", "REB"]].rename(
        columns=dict(
            GAME_ID="game_id",
            TEAM_ABBREVIATION="team",
            TOV="giveaways",
            FG3_PCT="three",
            REB="boards",
        )
    )
    d = d.merge(detail, on=["game_id", "team"], validate="1:1")
    assert d.game_id.eq(other(d.game_id)).all()
    print(
        "NBA games",
        len(g),
        "with verified scores and both prices",
        int((d.ml.notna() & other(d.ml).notna()).sum() / 2),
    )
    return lagged(d)
