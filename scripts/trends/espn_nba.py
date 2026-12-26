"""NBA averages from ESPN schedules, used only by the research audit."""

import datetime as dt

from signals.nba_trends import Prior, form
from signals.trend_data import ET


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
