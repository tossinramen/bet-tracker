"""Build the review workbook from the offline situational backtest outputs."""

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from signals.nba_trends import LABELS
from .situation_data import OUT

BOOK = OUT / "Trend review.xlsx"
PERCENT = {"roi", "low", "high"}
MONEY = {"net", "stress", "ex3", "book_same", "exchange", "worse", "new_net", "flat110"}
HEADERS = {
    "window": "Seasons",
    "direction": "Side",
    "roi": "ROI",
    "market": "Market",
    "low": "95% low",
    "high": "95% high",
    "ex3": "Ex top 3",
    "flat110": "At -110",
    "stress": "Lower payout",
    "both": "Both sides",
    "missing": "Unpriced",
    "book_n": "Book bets",
    "book_same": "Book, matched",
    "new_n": "Extra bets",
    "new_net": "Extra net",
    "worse": "At +2 cents",
    "raw_w": "Raw W",
    "raw_l": "Raw L",
    "raw_p": "Raw P",
    "wins": "W",
    "losses": "L",
    "pushes": "P",
}


def sheet(book, title, note, data):
    ws = book.create_sheet(title)
    ws.sheet_view.showGridLines = False
    ws.sheet_view.zoomScale = 90
    ws.freeze_panes = "C4"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.sheet_properties.tabColor = "107874"
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(data.columns))
    ws.cell(1, 1, note)
    ws.cell(1, 1).font = Font(name="Calibri", bold=True, size=13, color="153149")
    ws.cell(1, 1).alignment = Alignment(vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 40
    ws.row_dimensions[3].height = 25
    widths = {
        "rule": 59,
        "description": 103,
        "topic": 23,
        "day": 16,
        "team": 34,
        "opp": 34,
        "kind": 18,
        "window": 16,
        "game_id": 22,
    }
    for i, key in enumerate(data.columns, 1):
        label = HEADERS.get(key, key.replace("_", " ").title())
        cell = ws.cell(3, i, label)
        cell.fill = PatternFill("solid", fgColor="153149")
        cell.font = Font(bold=True, color="FFFFFF")
        cell.alignment = Alignment(vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = widths.get(
            key, max(13, len(label) + 5)
        )
    for n, row in enumerate(data.itertuples(index=False, name=None), 4):
        for i, (key, v) in enumerate(zip(data.columns, row), 1):
            if pd.isna(v):
                continue
            c = ws.cell(n, i, v)
            if n % 2 == 0:
                c.fill = PatternFill("solid", fgColor="EDF4F6")
            if key in MONEY:
                c.number_format = '"+ "0.00;"− "0.00;0.00'
                c.font = Font(
                    color="08746D" if v > 0 else "A13A26" if v < 0 else "153149",
                    bold=key == "net",
                )
            elif key in PERCENT:
                c.number_format = "0.0%"
            elif isinstance(v, float):
                c.number_format = "0.00"
            if key in ("description", "rule"):
                c.alignment = Alignment(wrap_text=True, vertical="center")
        ws.row_dimensions[n].height = 42 if "description" in data else 29
    ws.auto_filter.ref = f"A3:{get_column_letter(len(data.columns))}{len(data)+3}"


def run():
    s = pd.read_csv(OUT / "summary.csv")
    x = pd.read_csv(OUT / "exchange.csv")
    t = pd.read_csv(OUT / "tickets.csv", dtype={"game_id": str})
    cols = "sport rule market direction window bets wins losses pushes net roi stress ex3 low high flat110 raw_w raw_l raw_p both missing drawdown".split()
    s["market"] = s.market.str.upper()
    book = Workbook()
    book.remove(book.active)
    claims = s.kind.eq("Claim")
    primary = claims & (
        (s.direction == "Fade") == s.rule.str.startswith(("Dak", "Road", "Less"))
    )
    main = (
        (
            primary
            & (
                ((s.sport == "NHL") & (s.window == "2026"))
                | ((s.sport == "NFL") & (s.window == "All"))
            )
        )
        | ((s.kind == "Basket") & s.window.eq("Later"))
        | (s.rule.eq("Combined") & s.window.eq("All"))
    )
    sheet(
        book,
        "Overview",
        "Trend review   /   Through Dec 27, 2026     •     Later covers 2024–26. Combined applies the ten NBA spread rules to college games.",
        s.loc[main, cols],
    )
    guide = [
        (
            "Results",
            "All figures simulate risking one unit per bet. A push returns the stake. Rows share games and cannot be added.",
        ),
        (
            "Seasons",
            "The year is the season start. Train ends in 2021, Validation covers 2022–23, Later covers 2024–26. Earlier means through 2025. The 2026 season is partial.",
        ),
        (
            "Claims",
            "Back takes the named side. Fade takes its opponent at the opponent’s price. Raw counts include all qualifying sides before removing conflicts and missing prices.",
        ),
        (
            "Search",
            "Selected rules combines the three finalists for each sport and market by majority vote. Ties pass. Both teams need four prior games. See SITUATIONS.md for the selection method.",
        ),
        (
            "Robustness",
            "Lower payout reduces winning profits by 5%. Ex top 3 removes the three largest wins. ROI bounds use 3,000 weekly resamples and are unadjusted for multiple testing.",
        ),
        (
            "Exchange",
            "T−60 snapshots from 2025–26 with modeled fees and one cent of slippage. Extra bets exclude games the bot already picked on either side. See exchange.csv for the comparison.",
        ),
        (
            "Audit",
            "Coverage, screen, summary, exchange and tickets CSVs are in this folder. Ticket odds are decimal. Margin is the selected side’s score minus its opponent’s.",
        ),
        *LABELS.items(),
    ]
    sheet(
        book,
        "Guide",
        "Reading the results   /   NBA rule IDs appear at the bottom",
        pd.DataFrame(guide, columns=["topic", "description"]),
    )
    sheet(
        book,
        "Claims",
        "Both sides of the six claims   /   All, through 2025, and the partial 2026 season",
        s.loc[claims & s.window.isin(["All", "Earlier", "2026"]), cols],
    )
    sheet(
        book,
        "College",
        "NBA spread transfer to men’s college basketball   /   Rule definitions are on the Guide tab",
        s.loc[
            (s.kind == "NBA transfer") & s.window.isin(["All", "Later", "2026"]), cols
        ],
    )
    sheet(
        book,
        "New rules",
        "Rules selected through 2023   /   Only the later seasons are shown here",
        s.loc[s.kind.isin(["Search", "Basket"]) & s.window.eq("Later"), cols],
    )
    sheet(
        book,
        "Exchange",
        "Matched moneyline tickets   /   Eligible games use the original price and fee filters",
        x,
    )
    sheet(
        book,
        "All periods",
        "Filter by rule and season   /   Includes all sensitivity checks",
        s[["kind", *cols]],
    )
    sheet(
        book,
        "Recent bets",
        "2026 season   /   Main claims and combined strategies. The full history is in tickets.csv.",
        t[
            (t.season == 2026)
            & (t.kind.isin(["Claim", "Basket"]) | t.rule.eq("Combined"))
        ].sort_values("day", ascending=False)[
            [
                "sport",
                "rule",
                "day",
                "market",
                "direction",
                "team",
                "opp",
                "handicap",
                "odds",
                "margin",
                "net",
                "game_id",
            ]
        ],
    )
    book.save(BOOK)
    check = load_workbook(BOOK, read_only=True)
    assert (
        check["Overview"].max_row == 15 and check["All periods"].max_row == len(s) + 3
    )
    check.close()


if __name__ == "__main__":
    run()
