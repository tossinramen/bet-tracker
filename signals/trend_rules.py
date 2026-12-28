"""Original paper rules and additions from the Dec 2026 review."""

from dataclasses import dataclass
from math import nan


@dataclass(frozen=True)
class Form:
    home: bool
    avg_win: float = nan
    avg_score: float = nan
    allowed: float = nan
    avg_passing_yards: float = nan
    pass_rate: float = nan
    pass_allowed: float = nan
    prev_margin: float = nan
    prev_home: float = nan
    prev_score: float = nan
    prev_allowed: float = nan
    prev_giveaways: float = nan
    last2: float = nan
    last4: float = nan
    rest: float = nan
    regular: bool = False
    postseason: bool = False
    road_after_road_monday: bool = False
    listed_prescott: bool = False
    prev_handicap: float = nan
    prev_week: float = nan


def nfl_review_votes(team, opp, week, division, spread=None, opp_dog=False):
    """December paper additions. Spread here is signed for the evaluated team."""
    regular = team.regular and opp.regular
    eligible = regular or (team.postseason and opp.postseason)
    if spread is None:
        return {
            "Above .600 vs less rest and at most one win in four": regular
            and team.avg_win > 0.60
            and opp.last4 <= 1
            and opp.rest < team.rest,
            "Home vs road dog on short rest after a road Monday": eligible
            and team.home
            and opp_dog
            and opp.road_after_road_monday
            and 0 < opp.rest < 7,
        }
    return {
        "Winning nondivision dog vs Dallas with Prescott listed": eligible
        and spread > 0
        and not division
        and team.avg_win > 0.5
        and opp.listed_prescott,
        "Last week lost by 17+ as more than a 3-point favorite": regular
        and team.prev_week == week - 1
        and team.prev_margin <= -17
        and team.prev_handicap < -3,
    }


def nfl_votes(team, opp, week, division, dog, spread=None):
    """Use exchange dog status for ML and the book's relative moneylines for ATS."""
    first = week <= 6
    pressure = opp.pass_allowed < 0
    elite = opp.pass_allowed <= -0.10
    road = (
        first and not team.home and opp.prev_margin < 0 and opp.avg_passing_yards >= 240
    )
    big = not division and opp.prev_margin >= 14 and elite
    if spread is None:
        return {
            "Off win vs winning 24+ offense, pass defense ≤ −0.10": team.prev_margin > 0
            and opp.avg_win > 0.5
            and opp.avg_score >= 24
            and elite,
            "Dog, allowed <14, pass EPA ≥ +0.10": dog
            and team.prev_allowed < 14
            and team.pass_rate >= 0.10,
            "Better pass EPA after road game vs negative pass EPA and zero giveaways": team.pass_rate
            > opp.pass_rate
            and team.prev_home == 0
            and opp.pass_rate < 0
            and opp.prev_giveaways == 0,
            "Nondivision vs 14+ win and pass defense ≤ −0.10": big,
            "Early dog vs 24+ offense and negative EPA allowed": first
            and dog
            and opp.avg_score >= 24
            and pressure,
            "Early road vs loss and 240+ passing yards": road,
            "65%+ after road game vs winning team with negative EPA allowed": team.avg_win
            >= 0.65
            and team.prev_home == 0
            and opp.avg_win > 0.5
            and pressure,
            "Early vs negative EPA allowed and zero giveaways": first
            and pressure
            and opp.prev_giveaways == 0,
            "Division, better record and pass EPA vs zero giveaways": division
            and team.avg_win > opp.avg_win
            and team.pass_rate > opp.pass_rate
            and opp.prev_giveaways == 0,
        }
    defense = opp.allowed < 21 and pressure
    return {
        "Nondivision vs 14+ win and pass defense ≤ −0.10": big,
        "Early road vs loss and 240+ passing yards": road,
        "Within 3 vs defense allowing <21, negative pass EPA and <14 last game": abs(
            spread
        )
        <= 3
        and opp.prev_allowed < 14
        and defense,
        "Early vs 24+ offense, <21 allowed and negative EPA allowed": first
        and opp.avg_score >= 24
        and defense,
        "Division vs two wins, <21 allowed and negative EPA allowed": division
        and opp.last2 == 2
        and defense,
        "65%+ vs two wins, <21 allowed and 240+ passing yards": team.avg_win >= 0.65
        and opp.last2 == 2
        and opp.allowed < 21
        and opp.avg_passing_yards >= 240,
        "Early losing team vs road game and 240+ passing yards": first
        and team.avg_win < 0.5
        and opp.prev_home == 0
        and opp.avg_passing_yards >= 240,
        "Dog after home game vs losing team that allowed 28+": team.prev_home == 1
        and opp.avg_win < 0.5
        and opp.prev_allowed >= 28
        and dog,
        "Road dog, pass EPA ≥ +0.10 vs <21 allowed": not team.home
        and team.pass_rate >= 0.1
        and opp.allowed < 21
        and dog,
        "Off home game vs 28+ scored in a close game": team.prev_home == 1
        and abs(opp.prev_margin) <= 3
        and opp.prev_score >= 28,
    }


def nfl_pick(forms, week, division, dogs, spread=None):
    votes = [
        nfl_votes(forms[i], forms[1 - i], week, division, dogs[i], spread)
        | nfl_review_votes(
            forms[i],
            forms[1 - i],
            week,
            division,
            None if spread is None else spread * (1 - 2 * i),
            dogs[1 - i],
        )
        for i in (0, 1)
    ]
    if votes[0].keys() != votes[1].keys():
        raise ValueError("Inconsistent NFL rules")
    # A rule matching both sides abstains. A tied vote is a pass.
    reasons = [
        [k for k, v in votes[i].items() if v and not votes[1 - i][k]] for i in (0, 1)
    ]
    if len(reasons[0]) == len(reasons[1]):
        return None
    side = int(len(reasons[1]) > len(reasons[0]))
    return side, reasons[side], len(reasons[1 - side])


def nhl_reasons(away, home, away_dog):
    reasons = []
    if away.last4 == 1 and home.avg_score >= 4:
        reasons.append("Visitor won 1 of 4 vs home offense averaging 4+ goals")
    if away.rest == 1 and away_dog:
        reasons.append("Road underdog on consecutive days")
    return reasons


def nba_pick(allowed, total, decimal_odds):
    """The first qualifying NBA spread rule. All three thresholds are inclusive except defense."""
    if not 0 < total <= 220 or not all(0 < v < float("inf") for v in allowed):
        return None
    if allowed[0] == allowed[1] or not all(1 < p < float("inf") for p in decimal_odds):
        return None
    side = int(allowed[1] < allowed[0])
    probability = decimal_odds[1 - side] / sum(decimal_odds)
    if 0.45 <= probability <= 0.55:
        return side, probability
    return None
