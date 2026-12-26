"""Build a sortable browser report, CSV and workbook for the Dec 23 snapshot."""

from pathlib import Path

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment
from openpyxl.utils import get_column_letter

from signals.nba_trends import RULES
from .download import CACHE
from .nba_paper import audit
from .workbook import sheet

TEXT = {
    "home": "at home",
    "road": "on the road",
    "less rest": "less rest than opponent",
    "both rested": "both had a day off",
    "early": "fewer than 20 games played",
    "better record": "higher win rate",
    "better margin": "higher average scoring margin",
    "better offense": "scores more per game",
    "better defense": "allows fewer points per game",
    "fewer turnovers": "fewer turnovers per game",
    "more rebounds": "more rebounds per game",
    "better three pct": "higher average 3PT%",
    "losing": "below .500",
    "winning": "above .500",
    "win pct >=.65": "win rate ≥65%",
    "win pct <=.35": "win rate ≤35%",
    "off home": "last played at home",
    "off road": "last played away",
    "off OT": "last game went to OT",
    "off loss": "lost last game",
    "off win": "won last game",
    "off big win": "won last by ≥15",
    "off big loss": "lost last by ≥15",
    "off close game": "last decided by ≤3",
    "won last 2": "won last two",
    "lost last 2": "lost last two",
    "won 3+ of 4": "won ≥3 of last four",
    "won 1 of 4": "won exactly one of last four",
    "allowed 125+": "allowed ≥125 last game",
    "allowed <105": "allowed <105 last game",
    "scored <105": "scored <105 last game",
    "avg allowed <110": "allows <110 per game",
    "rest 3+": "≥3 days since last game",
    "off 17+ turnovers": "≥17 turnovers last game",
    "off <10 turnovers": "<10 turnovers last game",
    "off 40%+ threes": "shot ≥40% from three last game",
    "off <30% threes": "shot <30% from three last game",
    "off 50+ boards": "≥50 rebounds last game",
    "favorite": "moneyline favorite",
    "dog": "moneyline underdog",
    "big dog": "no-vig win probability ≤35%",
    "near even": "no-vig win probability 45–55%",
    "strong favorite": "no-vig win probability ≥65%",
    "small dog": "spread +0.5 to +4",
    "dog by 7+": "spread +7 or higher",
    "fav by 7+": "favored by ≥7",
    "spread within 3": "spread within 3",
    "spread 8+ abs": "absolute spread ≥8",
    "total 225 or less": "total ≤225",
    "total 230+": "total ≥230",
    "margin better by 5+": "average scoring margin ≥5 better",
    "defense better by 4+": "allows ≥4 fewer points per game",
    "offense better by 4+": "scores ≥4 more per game",
    "covered": "covered last game",
    "failed ATS": "lost ATS last game",
    "beat spread by 10+": "beat last spread by ≥10",
    "missed spread by 10+": "missed last spread by ≥10",
    "covered 4+ of 5": "covered ≥4 of last five",
    "covered 0-1 of 5": "covered ≤1 of last five",
    "covered 7+ of 10": "covered ≥7 of last ten",
    "covered 0-3 of 10": "covered ≤3 of last ten",
    "5g ATS margin 4+": "ATS margin ≥+4",
    "5g ATS margin <=-4": "ATS margin ≤−4",
    "5g margin 6+": "scoring margin ≥+6",
    "5g margin <=-6": "scoring margin ≤−6",
    "5g allowed <110": "allowed <110",
    "5g allowed 120+": "allowed ≥120",
    "5g scored 120+": "scored ≥120",
    "5g scored <110": "scored <110",
    "5g threes >=38%": "3PT% ≥38%",
    "5g turnovers 15+": "≥15 turnovers",
}


def explain(rule):
    parts = []
    for prefix in ("", "opp "):
        words = []
        for term in rule.split(" & "):
            if term.startswith("opp ") != bool(prefix):
                continue
            term = term.removeprefix(prefix)
            words.append(
                TEXT[term]
                + (" on average over last five" if term.startswith("5g ") else "")
            )
        if words:
            parts.append(("Opponent " if prefix else "") + ", ".join(words))
    s = "  /  ".join(parts)
    return s[0].upper() + s[1:]


NOTES = [
    (
        "Coverage",
        "2025–26 regular season and 2026–27 through Dec 23, 2026. One unit risked per pick at archived sportsbook prices. No pushes in these results.",
    ),
    (
        "Selection",
        "203 of 796 validated combinations had positive profit in 2026–27. These results influenced the choices. The new rules need a fresh forward test.",
    ),
    (
        "Reading a trend",
        "Take the team meeting all conditions. Comparisons use season averages before tipoff. After “Opponent” all remaining conditions refer to the other team.",
    ),
    (
        "ATS margin",
        "Scoring margin plus signed spread. A positive margin covers. A push is neither a cover nor an ATS loss. Last-five averages require five prior games.",
    ),
    (
        "Rest and odds",
        "Both rested means at least one full day off each. No-vig probability divides each implied moneyline probability by their sum. Favorites are based on moneylines unless a point handicap is specified.",
    ),
    (
        "Extra screen",
        "At least 60 bets combined and 15 this season. At least 60% wins overall and 55% in each season. At least +10u combined and +2u this season.",
    ),
    (
        "Overlap",
        "Start with the eight requested rules. Check extras by combined profit. Skip if ≥40% of the smaller game list overlaps any retained rule, including opposite picks.",
    ),
    (
        "Votes",
        "A rule matching both sides abstains. Highest vote count wins. Skip ties. The 10-rule replay had 47 games with opposing votes including 30 ties. Never add individual rule profits.",
    ),
    (
        "Limits",
        "The paper bot takes T−20 quotes, which may differ from historical closing lines. Some prior box scores or lines may be missing. The exchange bot is tracked separately.",
    ),
]


def build():
    winners, screen, bot, picks = audit()
    keys = {v: k for k, v in RULES.items()}
    out = []
    for i, r in enumerate(winners.itertuples(), 1):
        w, l = r.wins25 + r.wins, r.losses25 + r.losses
        out.append(
            {
                "Rank": i,
                "Trend": explain(r.rule),
                "2025–26 W–L": f"{r.wins25}–{r.losses25}",
                "2025–26 u": r.net25,
                "2026–27 W–L": f"{r.wins}–{r.losses}",
                "2026–27 u": r.net,
                "Combined W–L": f"{w}–{l}",
                "Combined u": r.profit,
                "Bets": w + l,
                "Win %": w / (w + l),
                "ROI %": r.profit / (w + l),
                "Screen": screen[r.rule],
                "Paper ID": keys.get(r.rule, ""),
                "Source rule": r.rule,
            }
        )
    table = pd.DataFrame(out)
    table.to_csv(CACHE / "nba_203.csv", index=False, encoding="utf-8-sig")
    wb = Workbook()
    wb.remove(wb.active)
    tickets = picks.rename(
        columns={
            "net": "Profit u",
            "rules": "Rules backing pick",
            "against": "Opposing rules",
            "odds": "Decimal odds",
            "handicap": "Spread",
        }
    )
    for title, caption, frame in [
        (
            "All 203",
            "NBA ATS   /   Positive in 2026–27 through Dec 23    •    Ranked by combined profit    •    1u per game",
            table,
        ),
        (
            "Paper rules",
            "Eight requested rules and two extras    /    Final two rows resolve overlaps and skip ties",
            bot,
        ),
        (
            "Paper picks",
            "Ten-rule replay    /    547 distinct games at archived prices    •    See Paper rules for IDs",
            tickets,
        ),
        (
            "Reading guide",
            "How to read this historical simulation",
            pd.DataFrame(NOTES, columns=["Topic", "Explanation"]),
        ),
    ]:
        ws = sheet(wb, title, caption, frame)
        ws.auto_filter.ref = f"A2:{get_column_letter(len(frame.columns))}{len(frame)+2}"
        if title == "Paper picks":
            continue
        ws.column_dimensions["B"].width = 74
        for j in range(3, len(frame) + 3):
            ws.cell(j, 2).alignment = Alignment(wrap_text=True, vertical="center")
            ws.row_dimensions[j].height = 68 if title == "Reading guide" else 53
            for c, k in enumerate(frame.columns, 1):
                if k.endswith(" u"):
                    ws.cell(j, c).number_format = '"+ "0.00;[Red]"- "0.00;0.00'
    target = CACHE / "NBA 203 trends.xlsx"
    wb.save(target)
    check = load_workbook(target, read_only=True)
    assert (
        check["All 203"].max_row == 205
        and check["Paper picks"].max_row == len(picks) + 2
    )
    check.close()
    html = Path(__file__).with_name("nba_203.html").read_text(encoding="utf-8-sig")
    (CACHE / "nba_203.html").write_text(
        html.replace("/*DATA*/", table.iloc[:, :-1].to_json(orient="records")).replace(
            "/*BOT*/", bot.to_json(orient="records")
        ),
        encoding="utf-8",
    )
    print(target)


if __name__ == "__main__":
    build()
