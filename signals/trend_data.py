"""Season-to-date inputs for the paper trends. No local research files required."""

import csv
import datetime as dt
import gzip
import io
import logging
import threading
import time
from collections import defaultdict
from dataclasses import replace
from functools import lru_cache
from math import isfinite, nan
from zoneinfo import ZoneInfo

import requests

from .markets import get
from .trend_rules import Form

ET = ZoneInfo("America/New_York")
log = logging.getLogger(__name__)
RELEASE = "https://github.com/nflverse/nflverse-data/releases/download/"
GAMES = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
_NFL_LOCK = threading.Lock()
NFL_CODES = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX"}
NHL_CODES = {
    "TB": "TBL",
    "NJ": "NJD",
    "SJ": "SJS",
    "LA": "LAK",
    "UTAH": "UTA",
    "MON": "MTL",
    "CAL": "CGY",
    "LAS": "VGK",
    "VEG": "VGK",
    "WAS": "WSH",
}


def eastern(start):
    return dt.datetime.fromtimestamp(start, ET).date()


def _download(url):
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    return r.content


def _csv(url):
    return csv.DictReader(io.StringIO(_download(url).decode("utf-8-sig")))


def _passing(data, games, qb_ids):
    """Aggregate team EPA and the first QB's own stats in a single CSV pass."""
    agg = defaultdict(lambda: [0.0, 0])
    first = {}
    with gzip.GzipFile(fileobj=io.BytesIO(data)) as file:
        rows = csv.reader(io.TextIOWrapper(file, encoding="utf-8-sig"))
        header = next(rows)
        game, team, kind, drop, spike, epa = [
            header.index(k)
            for k in (
                "game_id",
                "posteam",
                "play_type",
                "qb_dropback",
                "qb_spike",
                "epa",
            )
        ]
        fields = ("passer_player_id", "rusher_player_id", "qb_epa", "sack")
        track = all(k in header for k in fields)
        if track:
            passer, rusher, value, sack = map(header.index, fields)
        for row in rows:
            if (
                row[kind] not in ("pass", "run")
                or row[drop] != "1"
                or row[spike] == "1"
                or row[epa] in ("", "NA")
            ):
                continue
            v = agg[row[game], row[team]]
            v[0] += float(row[epa])
            v[1] += 1
            if not track:
                continue
            pid = row[passer] if row[passer] not in ("", "NA") else row[rusher]
            if pid not in qb_ids:
                continue
            player = first.setdefault((row[game], row[team]), [pid, 0, 0.0, 0])
            if player[0] != pid:
                continue
            if row[value] not in ("", "NA"):
                player[2] += float(row[value])
                player[3] += 1
            player[1] += int(row[sack] == "1")
    for g in games:
        if g["game_type"] == "REG":
            g["_starts"] = [
                first[g["game_id"], code]
                for code in (g["away_team"], g["home_team"])
                if (g["game_id"], code) in first
            ]
    return dict(agg)


def _season(year):
    schedule = list(_csv(GAMES))
    qb_years = defaultdict(set)
    for g in schedule:
        if g["game_type"] == "REG":
            for key in ("away_qb_id", "home_qb_id"):
                if g.get(key) and g[key] != "NA":
                    qb_years[g[key]].add(int(g["season"]))
    games = sorted(
        (g for g in schedule if g["season"] == str(year)),
        key=lambda g: g["gameday"],
    )
    for g in games:
        g["_qb_years"] = qb_years
    plays = _passing(
        _download(RELEASE + f"pbp/play_by_play_{year}.csv.gz"), games, qb_years
    )
    return games, plays


@lru_cache(maxsize=3)
def _prior_season(year):
    return _season(year)[0]


def _qb_form(pid, games, day):
    """Only completed, earlier regular-season starts, including at other clubs."""
    if not pid or pid == "NA":
        return nan, nan

    def starts(rows):
        return [
            s
            for g in rows
            if g["gameday"] < day.isoformat()
            for s in g.get("_starts", ())
            if s[0] == pid
        ]

    history = starts(games)
    if len(history) < 4:
        season = day.year - int(day.month < 9)
        years = games[0].get("_qb_years", {}).get(pid, ()) if games else ()
        # Start with last year even if its scheduled starter did not play.
        prior = {season - 1} | {y for y in years if 2014 <= y < season}
        try:
            for year in sorted(prior, reverse=True):
                history = starts(_prior_season(year)) + history
                if len(history) >= 4:
                    break
        except (requests.RequestException, ValueError, OSError, csv.Error, KeyError):
            log.warning("Prior QB season unavailable", exc_info=True)
    last = history[-4:]
    drops = sum(s[3] for s in last)
    rate = sum(s[2] for s in last) / drops if len(last) == 4 and drops >= 80 else nan
    return (last[-1][1] if last else nan), rate


@lru_cache(maxsize=2)
def _nfl_data(year, bucket):
    games, plays = _season(year)
    stats = {
        (s["game_id"], s["team"]): s
        for s in _csv(RELEASE + f"stats_team/stats_team_week_{year}.csv")
    }
    return games, stats, plays


def _nfl_form(code, home, history, stats, plays):
    if not history:
        return Form(home=home)
    scored = allowed = wins = yards = off = defense = drops = faced = 0
    margins = []
    for g in history:
        at_home = g["home_team"] == code
        other = g["away_team"] if at_home else g["home_team"]
        gid = g["game_id"]
        pf, pa = int(float(g["home_score"])), int(float(g["away_score"]))
        if not at_home:
            pf, pa = pa, pf
        scored += pf
        allowed += pa
        margins.append(pf - pa)
        wins += 1 if pf > pa else 0.5 if pf == pa else 0
        t = stats[gid, code]
        yards += float(t["passing_yards"])
        e, n = plays[gid, code]
        a, b = plays[gid, other]
        if min(n, b) <= 0 or not all(map(isfinite, (e, a))):
            raise ValueError("Missing pass data")
        off += e
        drops += n
        defense += a
        faced += b
    count = len(history)
    try:
        prior_line = float(g.get("spread_line", ""))
    except (TypeError, ValueError):
        prior_line = nan
    return Form(
        home=home,
        games=count,
        prev_handicap=(
            (-prior_line if at_home else prior_line) if isfinite(prior_line) else nan
        ),
        prev_week=int(g["week"]) if g.get("week") else nan,
        last4=sum(v > 0 for v in margins[-4:]) if count >= 4 else nan,
        avg_win=wins / count,
        avg_score=scored / count,
        allowed=allowed / count,
        avg_passing_yards=yards / count,
        pass_rate=off / drops,
        pass_allowed=defense / faced,
        prev_margin=margins[-1],
        prev_home=at_home,
        prev_score=pf,
        prev_allowed=pa,
        prev_giveaways=int(t["passing_interceptions"]) + int(t["fumbles_lost_total"]),
        last2=sum(v > 0 for v in margins[-2:]) if count >= 2 else nan,
    )


def nfl_match(start, codes):
    day = eastern(start)
    year = day.year - int(day.month < 9)
    codes = [NFL_CODES.get(s, s) for s in codes]
    # Serialize first access so an entire Sunday slate shares one download.
    with _NFL_LOCK:
        games, stats, plays = _nfl_data(year, int(time.time() // 7200))
    matches = [
        g
        for g in games
        if g["gameday"] == day.isoformat()
        and {g["away_team"], g["home_team"]} == set(codes)
    ]
    if len(matches) != 1:
        raise ValueError(f"No unique NFL game for {codes} on {day}")
    game = matches[0]
    forms = []
    for code in codes:
        prior = [
            g
            for g in games
            if g["gameday"] < day.isoformat()
            and code in (g["home_team"], g["away_team"])
        ]
        home = code == game["home_team"]
        pid = game.get("home_qb_id" if home else "away_qb_id", "")
        sacks, rate = nan, nan
        if len(prior) >= 4 and game.get("game_type") == "REG":
            with _NFL_LOCK:
                sacks, rate = _qb_form(pid, games, day)
        forms.append(
            replace(
                _nfl_form(code, home, prior, stats, plays),
                regular=game.get("game_type") == "REG",
                qb_sacks=sacks,
                qb_epa4=rate,
                rest=(
                    (day - dt.date.fromisoformat(prior[-1]["gameday"])).days
                    if prior
                    else nan
                ),
            )
        )
    return forms, int(game["week"]), bool(int(game["div_game"]))


def nhl_match(start, codes):
    day = eastern(start)
    year = day.year - int(day.month < 9)
    away, home = [NHL_CODES.get(c, c) for c in codes]
    forms = []
    for code in (away, home):
        schedule = get(
            f"https://api-web.nhle.com/v1/club-schedule-season/{code}/{year}{year+1}"
        )["games"]
        games = [g for g in schedule if g["gameType"] == 2]
        if not any(
            g["gameDate"] == day.isoformat()
            and g["awayTeam"]["abbrev"] == away
            and g["homeTeam"]["abbrev"] == home
            for g in games
        ):
            raise ValueError("NHL schedule mismatch")
        scores = []
        for g in sorted(games, key=lambda g: g["gameDate"]):
            if g["gameDate"] >= day.isoformat() or g.get("gameScheduleState") in (
                "PPD",
                "CNCL",
            ):
                continue
            if g["gameState"] not in ("FINAL", "OFF"):
                raise ValueError("Unfinished prior NHL game")
            a, b = g["awayTeam"], g["homeTeam"]
            if b["abbrev"] == code:
                a, b = b, a
            if a["abbrev"] != code or a["score"] == b["score"]:
                raise ValueError("Invalid NHL result")
            scores.append(
                (dt.date.fromisoformat(g["gameDate"]), a["score"], b["score"])
            )
        forms.append(
            Form(
                home=code == home,
                games=len(scores),
                avg_score=sum(p for _, p, _ in scores) / len(scores) if scores else nan,
                last4=(
                    sum(p > q for _, p, q in scores[-4:]) if len(scores) >= 4 else nan
                ),
                rest=(day - scores[-1][0]).days if scores else nan,
            )
        )
    return forms
