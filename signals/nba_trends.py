"""Fixed NBA spread paper rules. Histories are ordered from oldest to newest."""

from dataclasses import dataclass
from datetime import date
from math import isfinite, nan

from .trend_rules import nba_pick

# Stable keys are saved with each quote. The text also links to the research audit.
RULES = {
    "nba_defense_220_v1": "better defense & total <=220 & near even",
    "record": "better record & opp win pct <=.35 & 5g ATS margin 4+ & opp failed ATS",
    "favorite": "off 17+ turnovers & favorite & margin better by 5+ & 5g ATS margin 4+",
    "rest": "less rest & better defense & opp win pct <=.35 & both rested",
    "turnovers": "fewer turnovers & spread within 3 & 5g allowed <110 & opp covered",
    "defense": "better defense & off 17+ turnovers & opp losing & spread within 3",
    "rebound": "losing & won 3+ of 4 & opp losing",
    "streak": "off loss & won 3+ of 4 & opp losing",
    "road": "road & lost last 2 & total 230+ & opp failed ATS",
    "close": "opp winning & opp off close game & both rested & opp failed ATS",
}


LABELS = {
    "nba_defense_220_v1": "Fewer points allowed, total ≤220, no-vig win probability 45–55%",
    "record": "Better record, last five ATS margin ≥4, opponent ≤35% and missed last spread",
    "favorite": "Moneyline favorite off 17+ turnovers, scoring margin ≥5 better, last five ATS margin ≥4",
    "rest": "Less rest, fewer points allowed, both rested, opponent ≤35%",
    "turnovers": "Fewer turnovers per game, spread within 3, allowed <110 over last five, opponent covered last game",
    "defense": "Fewer points allowed, 17+ turnovers last game, opponent below .500, spread within 3",
    "rebound": "Both below .500, won at least three of last four",
    "streak": "Lost last game, won three of last four, opponent below .500",
    "road": "Road team lost last two, total ≥230, opponent missed last spread",
    "close": "Both rested, opponent above .500 and missed last spread in a game decided by ≤3",
}


@dataclass(frozen=True)
class Prior:
    day: date
    scored: int
    allowed: int
    line: float = nan
    turnovers: float = nan

    @property
    def margin(self):
        return self.scored - self.allowed

    @property
    def cover(self):
        return self.margin + self.line


@dataclass(frozen=True)
class NBAForm:
    allowed: float = nan
    win: float = nan
    margin: float = nan
    rest: float = nan
    turnovers: float = nan
    prev_tov: float = nan
    prev_margin: float = nan
    prev_cover: float = nan
    last2: float = nan
    last4: float = nan
    allowed5: float = nan
    cover5: float = nan


def form(history, day):
    n = len(history)
    if not n:
        return NBAForm()
    last = history[-1]

    def wins(k):
        return sum(x.margin > 0 for x in history[-k:]) if n >= k else nan

    return NBAForm(
        allowed=sum(x.allowed for x in history) / n,
        win=wins(n) / n,
        margin=sum(x.margin for x in history) / n,
        rest=(day - last.day).days,
        turnovers=sum(x.turnovers for x in history) / n,
        prev_tov=last.turnovers,
        prev_margin=last.margin,
        prev_cover=last.cover,
        last2=wins(2),
        last4=wins(4),
        allowed5=sum(x.allowed for x in history[-5:]) / 5 if n >= 5 else nan,
        cover5=sum(x.cover for x in history[-5:]) / 5 if n >= 5 else nan,
    )


def votes(forms, total, odds, spreads):
    """Return two lists of rule IDs, removing any rule that backs both sides."""
    priced = all(1 < p < float("inf") for p in odds)
    first = nba_pick([f.allowed for f in forms], total, odds)
    raw = []
    for i, t in enumerate(forms):
        o = forms[1 - i]
        weak = o.win <= 0.35
        rested = t.rest >= 2 and o.rest >= 2
        short = abs(spreads[i]) <= 3
        better = t.allowed < o.allowed
        raw.append(
            {
                "nba_defense_220_v1": first is not None and first[0] == i,
                "record": t.win > o.win and weak and t.cover5 >= 4 and o.prev_cover < 0,
                "favorite": t.prev_tov >= 17
                and priced
                and odds[i] < odds[1 - i]
                and t.margin - o.margin >= 5
                and t.cover5 >= 4,
                "rest": t.rest < o.rest and better and weak and rested,
                "turnovers": t.turnovers < o.turnovers
                and short
                and t.allowed5 < 110
                and o.prev_cover > 0,
                "defense": better and t.prev_tov >= 17 and o.win < 0.5 and short,
                "rebound": t.win < 0.5 and t.last4 >= 3 and o.win < 0.5,
                "streak": t.prev_margin < 0 and t.last4 >= 3 and o.win < 0.5,
                "road": i == 0
                and t.last2 == 0
                and isfinite(total)
                and total >= 230
                and o.prev_cover < 0,
                "close": o.win > 0.5
                and abs(o.prev_margin) <= 3
                and rested
                and o.prev_cover < 0,
            }
        )
    return [[k for k in RULES if raw[i][k] and not raw[1 - i][k]] for i in (0, 1)]


def choose(ballots):
    """Use a single 1u card per game. Equal votes pass."""
    a, h = map(len, ballots)
    return int(h > a) if a != h else None
