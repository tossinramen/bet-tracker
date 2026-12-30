"""NBA regular season scores and main spreads, kept on disk so no stats site is needed.

data/nba_results.json starts from an uploaded history. Every scheduled game is saved ahead of
time, its spread is saved at T-20 and its score is added after it ends. Team turnovers come from
the file our own NBA model publishes. Without them only the rules that need them sit out. A missing score blocks
both teams instead of producing averages from an incomplete season.
"""

import datetime as dt
import json
import logging
import re
import threading
import time
from math import isfinite, nan
from pathlib import Path

from . import exchange
from .markets import get
from .nba_trends import Prior, form
from .trend_data import eastern

log = logging.getLogger(__name__)
TEAMS = set(
    "ATL BKN BOS CHA CHI CLE DAL DEN DET GSW HOU IND LAC LAL MEM MIA MIL MIN NOP NYK "
    "OKC ORL PHI PHX POR SAC SAS TOR UTA WAS".split()
)
REGULAR_GAMES = 82
TURNOVERS = "https://lolmodel.vercel.app/nba_team_turnovers.json"
TURNOVER_RETRY = 900
FINISHED = 3 * 3600


def season(day):
    return day.year - int(day.month < 9)


class NBAResults:
    def __init__(self, data_dir):
        self.file = Path(data_dir) / "nba_results.json"
        self.lock = threading.RLock()
        self.data = None
        self.turnovers_at = 0

    def load(self):
        if self.data is None:
            self.data = json.loads(self.file.read_text(encoding="utf8"))
        return self.data["games"]

    def save(self):
        temp = self.file.with_suffix(".tmp")
        temp.write_text(json.dumps(self.data, separators=(",", ":")), encoding="utf8")
        temp.replace(self.file)

    def sync(self, games):
        """Remember upcoming games and collect finished scores."""
        with self.lock:
            rows = self.load()
            before = json.dumps(rows)
            for g in games.values():
                a, b = g["codes"]
                if not {a, b} <= TEAMS or season(eastern(g["start"])) != self.data["season"]:
                    continue
                r = rows.setdefault(g["slug"], dict(a=a, b=b, line=None, score=None))
                if r["score"] is None:
                    r["start"] = g["start"]
            now = time.time()
            due = [
                k for k, r in rows.items() if not r["score"] and r["start"] < now - FINISHED
            ]
            for slug in sorted(due, key=lambda k: rows[k]["start"])[:15]:
                try:
                    self.finish(rows, slug)
                except Exception as exc:
                    log.warning("NBA score unavailable for %s: %s", slug, exc)
            if now >= self.turnovers_at and any(
                r["score"] and not r.get("tov") for r in rows.values()
            ):
                self.turnovers_at = now + TURNOVER_RETRY
                try:
                    self.add_turnovers(rows)
                except Exception as exc:
                    log.warning("NBA turnovers unavailable: %s", exc)
            if json.dumps(rows) != before:
                self.save()

    def add_turnovers(self, rows):
        data = get(TURNOVERS)
        if data["season"] != self.data["season"]:
            raise ValueError("Turnovers are for another season")
        for slug, r in rows.items():
            if not r["score"] or r.get("tov"):
                continue
            day = eastern(r["start"]).isoformat()
            pair = [data["games"].get(f"{day}|{t}") for t in (r["a"], r["b"])]
            if None in pair:
                continue
            # The points must agree, so a wrong game can never supply the count.
            if [p for p, _ in pair] != r["score"]:
                log.warning("NBA turnover source disagrees on the score of %s", slug)
                continue
            r["tov"] = [n for _, n in pair]

    def finish(self, rows, slug):
        event = exchange.poly_event(slug)
        if not event:
            return
        start = exchange.game_start(event)
        if start and start > rows[slug]["start"] + 1800 and not event.get("ended"):
            rows[slug]["start"] = start
            return
        score = re.fullmatch(r"(\d+)-(\d+)", event.get("score") or "")
        if event.get("ended") and score:
            pair = [int(v) for v in score.groups()]
            if min(pair) > 0 and pair[0] != pair[1]:
                rows[slug]["score"] = pair
                return
        if event.get("closed"):
            # Closed without a result means the game was cancelled or relisted.
            log.warning("Dropping NBA game without a score: %s", slug)
            del rows[slug]

    def games_on(self, day, now):
        with self.lock:
            rows = [dict(r) for k, r in self.load().items() if k.endswith(day.isoformat())]
        games = [
            dict(
                start=dt.datetime.fromtimestamp(r["start"], dt.timezone.utc),
                away=dict(abbr=r["a"]),
                home=dict(abbr=r["b"]),
                state="pre" if r["start"] > now.timestamp() and not r["score"] else "in",
            )
            for r in rows
        ]
        return sorted(games, key=lambda g: g["start"])

    def record_line(self, slug, spreads):
        with self.lock:
            r = self.load().get(slug)
            if r is not None and spreads:
                r["line"] = spreads[0]
                self.save()

    def history(self, team, day):
        rows = self.load()
        if self.data["season"] != season(day):
            raise ValueError("nba_results.json is for another season")
        out = []
        for slug, r in rows.items():
            if team not in (r["a"], r["b"]):
                continue
            when = eastern(r["start"])
            if when >= day:
                continue
            if not r["score"]:
                raise ValueError(f"Missing prior NBA score: {slug}")
            i = int(r["b"] == team)
            line = nan if r["line"] is None else (-r["line"] if i else r["line"])
            tov = r["tov"][i] if r.get("tov") else nan
            out.append(Prior(when, r["score"][i], r["score"][1 - i], line, tov))
        if len(out) >= REGULAR_GAMES:
            raise ValueError("NBA regular season is over")
        return sorted(out, key=lambda p: p.day)

    def match(self, g):
        with self.lock:
            day = eastern(g["start"])
            pair = [form(self.history(c, day), day) for c in g["codes"]]
        if any(not isfinite(f.allowed) for f in pair):
            raise ValueError("No prior NBA games")
        return pair
