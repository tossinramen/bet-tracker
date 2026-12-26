"""Season-to-date inputs for the paper trends. No local research files required."""

import csv
import datetime as dt
import gzip
import io
import logging
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import replace
from functools import lru_cache
from math import isfinite, nan
from zoneinfo import ZoneInfo

import requests

from .markets import get
from .nba_trends import Prior, form
from .trend_rules import Form

ET = ZoneInfo("America/New_York")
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
    "VEG": "VGK",
    "WAS": "WSH",
}


def eastern(start):
    return dt.datetime.fromtimestamp(start, ET).date()


def cup_final(event):
    for note in event["competitions"][0].get("notes") or []:
        text = note.get("headline", "").lower()
        if ("cup" in text or "in-season tournament" in text) and (
            "championship" in text or text.endswith(" final")
        ):
            return True
    return False


def nba_history(events, team_id, game_id, day, season):
    """Completed regular season games strictly before this matchup."""
    scores = {}
    found = False
    for e in events:
        if (
            e["season"]["year"] != season
            or e["seasonType"]["type"] != 2
            or cup_final(e)
        ):
            continue
        eid = str(e["id"])
        when = (
            dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00"))
            .astimezone(ET)
            .date()
        )
        if eid == game_id:
            found = when == day
            continue
        if when >= day:
            continue
        c = e["competitions"][0]
        status = c["status"]["type"]
        if status["name"] in (
            "STATUS_POSTPONED",
            "STATUS_CANCELED",
            "STATUS_CANCELLED",
        ):
            continue
        if not status["completed"] or status["name"] != "STATUS_FINAL":
            raise ValueError("Unfinished prior NBA game")
        teams = {
            str(t["team"]["id"]): int(t["score"]["value"]) for t in c["competitors"]
        }
        if (
            len(teams) != 2
            or team_id not in teams
            or min(teams.values()) <= 0
            or len(set(teams.values())) != 2
        ):
            raise ValueError("Invalid NBA result")
        scored = teams.pop(team_id)
        scores[eid] = Prior(when, scored, next(iter(teams.values())))
    if not found:
        raise ValueError("NBA schedule mismatch")
    return dict(sorted(scores.items(), key=lambda pair: pair[1].day))


def nba_allowed(events, team_id, game_id, day, season):
    rows = nba_history(events, team_id, game_id, day, season)
    return form(list(rows.values()), day).allowed if rows else None


_NBA_POOL = ThreadPoolExecutor(6, thread_name_prefix="nba-results")


def _prior_lines(books):
    for book in books or []:
        try:
            if "live" in book["provider"]["name"].lower():
                continue
            markets = book.get("pointSpread") or {}
            if markets:
                quotes = [markets[side]["close"]["line"] for side in ("away", "home")]
                lines = [
                    0.0 if v in ("PK", "PICK", "EVEN") else float(v) for v in quotes
                ]
            else:
                home = float(book["spread"])
                lines = [-home, home]
            if lines[0] == -lines[1] and (2 * lines[0]).is_integer():
                return dict(zip(("away", "home"), lines))
        except (KeyError, TypeError, ValueError):
            continue
    return {}


@lru_cache(maxsize=1600)
def _nba_summary(eid):
    data = get(
        "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary",
        event=eid,
    )
    if str(data["header"]["id"]) != eid:
        raise ValueError("NBA summary mismatch")
    lines = _prior_lines(data.get("pickcenter"))
    result = {}
    for team in data["boxscore"]["teams"]:
        tov = nan
        for stat in team.get("statistics") or []:
            if stat.get("name") == "totalTurnovers":
                try:
                    count = int(stat["displayValue"])
                    if count >= 0:
                        tov = count
                except (KeyError, TypeError, ValueError):
                    pass
        result[str(team["team"]["id"])] = (lines.get(team["homeAway"], nan), tov)
    return result


def _supplement(histories, ids):
    # Bound cold starts within the alert window. An unavailable statistic leaves
    # only the rules that require that statistic unavailable.
    tasks = {_NBA_POOL.submit(_nba_summary, eid): eid for eid in ids}
    done, pending = wait(tasks, timeout=20)
    for future in pending:
        future.cancel()
    failed = len(pending)
    for future in done:
        eid = tasks[future]
        try:
            details = future.result()
        except (requests.RequestException, KeyError, IndexError, TypeError, ValueError):
            failed += 1
            continue
        for team, rows in histories.items():
            if eid in rows and team in details:
                line, tov = details[team]
                rows[eid] = replace(rows[eid], line=line, turnovers=tov)
    if failed:
        logging.getLogger(__name__).warning("Missing %d prior NBA summaries", failed)


def nba_match(game):
    day = eastern(game["start"])
    histories = {}
    for team_id in game["team_ids"]:
        data = get(
            f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{team_id}/schedule",
            season=game["season"],
            seasontype=2,
        )
        histories[team_id] = nba_history(
            data["events"],
            team_id,
            game["slug"],
            day,
            game["season"],
        )

    def forms():
        return [form(list(rows.values()), day) for rows in histories.values()]

    # Most rules need at most the last five closing lines and the last box score.
    recent = {eid for rows in histories.values() for eid in list(rows)[-5:]}
    _supplement(histories, recent)
    pair = forms()
    if any(t.allowed5 < 110 and pair[1 - i].prev_cover > 0 for i, t in enumerate(pair)):
        older = {eid for rows in histories.values() for eid in rows} - recent
        _supplement(histories, older)
        pair = forms()
    return pair


def _download(url):
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    return r.content


def _csv(url):
    return csv.DictReader(io.StringIO(_download(url).decode("utf-8-sig")))


def _passing(data):
    # Select just six fields from the large play file without a dataframe runtime.
    agg = defaultdict(lambda: [0.0, 0])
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
    return dict(agg)


@lru_cache(maxsize=2)
def _nfl_data(year, bucket):
    games = [g for g in _csv(GAMES) if g["season"] == str(year)]
    stats = {
        (s["game_id"], s["team"]): s
        for s in _csv(RELEASE + f"stats_team/stats_team_week_{year}.csv")
    }
    plays = _passing(_download(RELEASE + f"pbp/play_by_play_{year}.csv.gz"))
    return sorted(games, key=lambda g: g["gameday"]), stats, plays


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
    return Form(
        home=home,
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
        forms.append(_nfl_form(code, code == game["home_team"], prior, stats, plays))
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
                avg_score=sum(p for _, p, _ in scores) / len(scores) if scores else nan,
                last4=(
                    sum(p > q for _, p, q in scores[-4:]) if len(scores) >= 4 else nan
                ),
                rest=(day - scores[-1][0]).days if scores else nan,
            )
        )
    return forms
