"""Build paired player histories for the NFL and NHL situational review."""

import json
import time

import pandas as pd

from .games import LOCAL, CODES, other
from .situation_data import OUT, CACHE, get, nfl, nhl

DIR = OUT / "players"
BOX = "https://api-web.nhle.com/v1/gamecenter/{}/boxscore"


def fetch_nhl():
    DIR.mkdir(parents=True, exist_ok=True)

    def download(game):
        path = DIR / f"{game}.json"
        if not path.exists():
            time.sleep(1)
            data = get(BOX.format(game)).json()
            assert data["id"] == game and data["gameState"] in ("OFF", "FINAL")
            path.write_text(json.dumps(data), encoding="utf8")

    if (DIR / "ids.json").exists():
        ids = json.loads((DIR / "ids.json").read_bytes())
    else:
        dates = [
            get(f"https://api-web.nhle.com/v1/score/2026-12-{day}").json()
            for day in range(19, 28)
        ]
        ids = [
            game["id"]
            for day in dates
            for game in day["games"]
            if game["gameType"] == 2
        ]
        (DIR / "ids.json").write_text(json.dumps(ids))
    for game in ids:
        download(game)


def lag(d, keys, fields):
    """Use the last four starts, including starts with other clubs."""
    group = d.groupby(keys, sort=False)
    assert not d.duplicated(["day", "player_id"]).any()
    d["prior_starts"] = group.cumcount()
    d["since_start"] = pd.to_datetime(d.day).groupby(d.player_id).diff().dt.days
    for col in fields:
        d["prev_" + col] = group[col].shift()
        d[col + "4"] = group[col].transform(lambda s: s.shift().rolling(4).sum())
    return d


def goalies():
    d = nhl()
    local = pd.read_csv(LOCAL / "nhl/data/nhl_goalies.csv")
    local = local[local.starter].copy()
    local["game_id"] = local.nhl_game_id.astype(str)
    extra = []
    for gid in json.loads((DIR / "ids.json").read_bytes()):
        box = json.loads((DIR / f"{gid}.json").read_bytes())
        for side in ["awayTeam", "homeTeam"]:
            name = box[side]["abbrev"]
            (goalie,) = [
                g for g in box["playerByGameStats"][side]["goalies"] if g["starter"]
            ]
            extra.append(
                dict(
                    day=box["gameDate"],
                    team=name,
                    score=box[side]["score"],
                    player_id=goalie["playerId"],
                    name=goalie["name"]["default"],
                    shots_against=goalie["shotsAgainst"],
                    goals_against=goalie["goalsAgainst"],
                )
            )
    extra = pd.DataFrame(extra).merge(
        d[["day", "team", "score", "game_id"]],
        on=["day", "team", "score"],
        validate="1:1",
    )
    cols = ["game_id", "team", "player_id", "name", "shots_against", "goals_against"]
    d = d.merge(
        pd.concat([local[cols], extra[cols]]),
        on=["game_id", "team"],
        how="left",
        validate="1:1",
    )
    assert d.player_id.notna().all() and d.game_id.eq(other(d.game_id)).all()
    d = lag(d, ["player_id"], ["shots_against", "goals_against"])
    d["save4"] = 1 - d.goals_against4 / d.shots_against4.where(d.shots_against4 >= 80)
    return d


def quarterbacks():
    d = nfl().query("season>=2014 and game_type=='REG'").reset_index(drop=True)
    d["listed_id"] = d.home_qb_id.where(d.home.eq(1), d.away_qb_id)
    players = pd.read_parquet(LOCAL / "nfl/data/cache/players.parquet")
    names = (
        players[players.position.eq("QB")]
        .drop_duplicates("gsis_id")
        .set_index("gsis_id")
        .display_name.to_dict()
    )
    names.update(zip(d.listed_id, d.qb))
    chunks = []
    for year in range(2014, 2027):
        path = (
            CACHE if year < 2018 else LOCAL / "nfl/data/cache/epa"
        ) / f"pbp_epa_{year}.parquet"
        p = pd.read_parquet(
            path,
            columns=[
                "game_id",
                "posteam",
                "play_type",
                "qb_dropback",
                "qb_spike",
                "passer_player_id",
                "rusher_player_id",
                "qb_epa",
                "sack",
                "interception",
            ],
        )
        p = p[
            p.play_type.isin(["pass", "run"]) & p.qb_dropback.eq(1) & p.qb_spike.ne(1)
        ].copy()
        p["player_id"] = p.passer_player_id.fillna(p.rusher_player_id)
        p["team"] = p.posteam.replace(CODES)
        # Do not identify the starter by eventual volume. Use the first QB dropback.
        first = p[p.player_id.isin(names)].drop_duplicates(["game_id", "team"])
        stats = (
            p.groupby(["game_id", "team", "player_id"])
            .agg(
                qb_plays=("qb_epa", "count"),
                qb_value=("qb_epa", "sum"),
                sacks=("sack", "sum"),
                ints=("interception", "sum"),
            )
            .reset_index()
        )
        chunks.append(
            first[["game_id", "team", "player_id"]].merge(stats, validate="1:1")
        )
    d = d.merge(pd.concat(chunks), on=["game_id", "team"], how="left", validate="1:1")
    d["name"] = d.player_id.map(names)
    assert d.player_id.notna().all() and d.game_id.eq(other(d.game_id)).all()
    d = lag(d, ["player_id"], ["qb_plays", "qb_value", "sacks", "ints"])
    d["eff4"] = d.qb_value4 / d.qb_plays4.where(d.qb_plays4 >= 80)
    return d


if __name__ == "__main__":
    fetch_nhl()
    for key, loader in [("NFL", quarterbacks), ("NHL", goalies)]:
        frame = loader()
        print(key, len(frame), frame.player_id.nunique(), frame.day.max(), flush=True)
        if key == "NFL":
            print("Unmatched QB stats", frame.qb_plays.isna().sum())
        frame.to_parquet(DIR / f"{key}.parquet", index=False)
