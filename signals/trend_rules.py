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
    prev_handicap: float = nan
    prev_week: float = nan
    games: int = 0
    qb_sacks: float = nan
    qb_epa4: float = nan


def nfl_player_votes(team, opp, division, spread):
    """Vote on the listed starter. Prior starts follow the player across teams."""
    ready = team.regular and opp.regular and min(team.games, opp.games) >= 4
    if spread is not None:
        return {
            "Listed QB took 4+ sacks last start vs winning nondivision team": ready
            and not division
            and opp.avg_win > 0.5
            and team.qb_sacks >= 4,
        }
    return {
        "Two wins vs listed QB with negative EPA over four starts": ready
        and team.last2 == 2
        and opp.qb_epa4 < 0,
    }


def nfl_review_votes(team, opp, week, spread=None):
    """December paper additions, one moneyline rule and one spread rule."""
    regular = team.regular and opp.regular
    if spread is None:
        return {
            "Above .600 vs less rest and at most one win in four": regular
            and team.avg_win > 0.60
            and opp.last4 <= 1
            and opp.rest < team.rest,
        }
    return {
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


def nfl_pick(forms, week, division, dogs, spread=None, *, prices=(nan, nan)):
    player = [
        nfl_player_votes(forms[i], forms[1 - i], division, spread) for i in (0, 1)
    ]
    if spread is None:
        player = priced_votes(player, prices)
    votes = [
        nfl_votes(forms[i], forms[1 - i], week, division, dogs[i], spread)
        | nfl_review_votes(forms[i], forms[1 - i], week, spread)
        | player[i]
        for i in (0, 1)
    ]
    return majority(votes)


def priced_votes(votes, prices):
    """Remove both-side matches before applying the new rules' 4.0 odds cap."""
    return [
        {
            key: value and not votes[1 - i][key] and 0.25 <= prices[i] < 1
            for key, value in votes[i].items()
        }
        for i in (0, 1)
    ]


def majority(votes):
    if votes[0].keys() != votes[1].keys():
        raise ValueError("Inconsistent trend rules")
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


def nhl_votes(team, opp, favorite):
    ready = min(team.games, opp.games) >= 4
    tired = ready and opp.rest == 1
    return {
        "Won 3+ of 4, scoring 3.5+ vs back-to-back opponent": tired
        and team.last4 >= 3
        and team.avg_score >= 3.5,
        "Favorite won at most 1 of 4 vs back-to-back opponent": tired
        and favorite
        and team.last4 <= 1,
        "Visitor won at most 1 of 4 vs back-to-back opponent": tired
        and not team.home
        and team.last4 <= 1,
    }


def nhl_pick(forms, prices):
    away, home = forms
    if away.home or not home.home:
        raise ValueError("NHL venue mismatch")
    votes = [
        nhl_votes(forms[i], forms[1 - i], prices[i] > prices[1 - i]) for i in (0, 1)
    ]
    votes = priced_votes(votes, prices)
    for reason in nhl_reasons(away, home, prices[0] < prices[1]):
        votes[0][reason], votes[1][reason] = False, True
    return majority(votes)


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
