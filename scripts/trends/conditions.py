"""The search space. Names are also used in the exported rules."""

from .games import other


def conditions(d, sport, market):
    nfl = sport == "nfl"
    nba = sport == "nba"
    o = other(d)
    flags = {
        "home": d.home == 1,
        "road": d.home == 0,
        "more rest": d.rest > o.rest,
        "less rest": d.rest < o.rest,
        "better record": d.avg_win > o.avg_win,
        "better margin": d.avg_margin > o.avg_margin,
        "better offense": d.avg_score > o.avg_score,
        "better defense": d.allowed < o.allowed,
    }
    if nfl:
        flags.update(
            {
                "division": d.div_game == 1,
                "nondivision": d.div_game == 0,
                "better pass EPA": d.pass_rate > o.pass_rate,
                "better pass defense": d.pass_allowed < o.pass_allowed,
                "early": d.week <= 6,
                "late": d.week >= 13,
            }
        )
    elif nba:
        flags.update(
            {
                "more rebounds": d.avg_boards > o.avg_boards,
                "fewer turnovers": d.avg_giveaways < o.avg_giveaways,
                "better three pct": d.avg_three > o.avg_three,
                "early": d.n < 20,
                "late": d.n >= 55,
            }
        )
    else:
        flags.update(
            {
                "better shots": d.avg_sog > o.avg_sog,
                "early": d.n < 20,
                "late": d.n >= 55,
            }
        )
    for prefix, x in [("", d), ("opp ", o)]:
        features = {
            "winning": x.avg_win > 0.5,
            "losing": x.avg_win < 0.5,
            "win pct >=.65": x.avg_win >= 0.65,
            "win pct <=.35": x.avg_win <= 0.35,
            "off win": x.prev_win == 1,
            "off loss": x.prev_win == 0,
            "off home": x.prev_home == 1,
            "off road": x.prev_home == 0,
            "won last 2": x.last2 == 2,
            "lost last 2": x.last2 == 0,
            "won 3+ of 4": x.last4 >= 3,
            "won 1 of 4": x.last4 == 1,
            "off big win": x.prev_margin >= (14 if nfl else 15 if nba else 3),
            "off big loss": x.prev_margin <= (-14 if nfl else -15 if nba else -3),
            "off close game": x.prev_margin.abs() <= (3 if nfl or nba else 1),
        }
        if nfl:
            features.update(
                {
                    "scored 28+": x.prev_score >= 28,
                    "allowed 28+": x.prev_allowed >= 28,
                    "scored <14": x.prev_score < 14,
                    "allowed <14": x.prev_allowed < 14,
                    "avg 24+": x.avg_score >= 24,
                    "avg allowed <21": x.allowed < 21,
                    "avg pass 240+": x.avg_passing_yards >= 240,
                    "avg rush 120+": x.avg_rushing_yards >= 120,
                    "pass EPA >=.1": x.pass_rate >= 0.1,
                    "pass EPA <0": x.pass_rate < 0,
                    "pass allowed <=-.1": x.pass_allowed <= -0.1,
                    "pass allowed <0": x.pass_allowed < 0,
                    "gave away 3+": x.prev_giveaways >= 3,
                    "gave away 0": x.prev_giveaways == 0,
                    "covered": x.prev_cover > 0,
                    "did not cover": x.prev_cover < 0,
                    "short rest": x.rest <= 5,
                    "long rest": x.rest >= 10,
                }
            )
        elif nba:
            features.update(
                {
                    "scored 125+": x.prev_score >= 125,
                    "allowed 125+": x.prev_allowed >= 125,
                    "scored <105": x.prev_score < 105,
                    "allowed <105": x.prev_allowed < 105,
                    "avg 117+": x.avg_score >= 117,
                    "avg <110": x.avg_score < 110,
                    "avg allowed <110": x.allowed < 110,
                    "avg allowed 117+": x.allowed >= 117,
                    "back to back": x.rest == 1,
                    "rest 3+": x.rest >= 3,
                    "off OT": x.prev_ot == 1,
                    "off 17+ turnovers": x.prev_giveaways >= 17,
                    "off <10 turnovers": x.prev_giveaways < 10,
                    "off 40%+ threes": x.prev_three >= 0.4,
                    "off <30% threes": x.prev_three < 0.3,
                    "off 50+ boards": x.prev_boards >= 50,
                }
            )
        else:
            features.update(
                {
                    "scored 5+": x.prev_score >= 5,
                    "allowed 5+": x.prev_allowed >= 5,
                    "scored <=1": x.prev_score <= 1,
                    "allowed <=1": x.prev_allowed <= 1,
                    "avg 4+": x.avg_score >= 4,
                    "avg 3.3+": x.avg_score >= 3.3,
                    "avg <2.7": x.avg_score < 2.7,
                    "avg allowed <2.7": x.allowed < 2.7,
                    "avg allowed 3.3+": x.allowed >= 3.3,
                    "back to back": x.rest == 1,
                    "rest 3+": x.rest >= 3,
                    "off OT": x.prev_ot == 1,
                    "avg shots 30+": x.avg_sog >= 30,
                    "off 35+ shots": x.prev_sog >= 35,
                    "off <25 shots": x.prev_sog < 25,
                }
            )
        flags.update({prefix + k: v for k, v in features.items()})
    if market == "poly":
        prob = d.price
        flags.update(
            {
                "up 3c": d.move >= 0.03 - 1e-9,
                "down 3c": d.move <= -0.03 + 1e-9,
                "up 5c": d.move >= 0.05 - 1e-9,
                "down 5c": d.move <= -0.05 + 1e-9,
            }
        )
        if not nba:
            flags.update(
                {
                    "buy <40%": d.share < 0.4,
                    "buy >=60%": d.share >= 0.6,
                    "buy >=80%": d.share >= 0.8,
                }
            )
    else:
        prob = o.ml / (d.ml + o.ml)
        if nfl:
            flags.update(
                {
                    "spread <=3 abs": d.handicap.abs() <= 3,
                    "spread >=7 abs": d.handicap.abs() >= 7,
                    "total >=48": d.total_line >= 48,
                    "total <=42": d.total_line <= 42,
                }
            )
        elif nba:
            flags.update({"total >=235": d.total >= 235, "total <=220": d.total <= 220})
        else:
            flags.update(
                {
                    "total >=6.5": d.close_total >= 6.5,
                    "total <=5.5": d.close_total <= 5.5,
                }
            )
    flags.update(
        {
            "favorite": prob > 0.5,
            "dog": prob < 0.5,
            "strong favorite": prob >= 0.65,
            "big dog": prob <= 0.35,
            "near even": prob.between(0.45, 0.55),
        }
    )
    return flags
