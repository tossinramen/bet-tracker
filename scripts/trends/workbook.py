"""Create the local research workbook from the completed CSV replays."""

import json
import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .download import CACHE

NAVY, TEAL, PAPER = "152E49", "087968", "EFF5F8"
LABELS = {
    "bot": "Bot",
    "transfer": "Historical rules",
    "bot+transfer": "Bot + historical",
    "leader": "Exchange leader",
    "basket": "Exchange basket",
    "bot+basket": "Bot + basket",
}
OUTPUT = CACHE / "Trend research.xlsx"


def tables(key):
    return pd.concat(
        [
            pd.read_csv(CACHE / f"{s}_{key}.csv").assign(sport=s.upper())
            for s in (("nfl", "nhl") if key == "claims" else ("nfl", "nhl", "nba"))
        ],
        ignore_index=True,
    )


def style(cell, bg, fg="FFFFFF", size=11):
    cell.fill = PatternFill("solid", fgColor=bg)
    cell.font = Font(name="Calibri", color=fg, bold=True, size=size)
    cell.alignment = Alignment(vertical="center", indent=1)


def sheet(book, title, caption, df):
    ws = book.create_sheet(title)
    ws.sheet_view.showGridLines = False
    ws.sheet_view.zoomScale = 85
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.sheet_properties.tabColor = TEAL
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(df.columns))
    ws.cell(1, 1, caption)
    style(ws["A1"], NAVY, size=14)
    ws.row_dimensions[1].height = 34
    ws.row_dimensions[2].height = 24
    ws.freeze_panes = "C3"
    for i, k in enumerate(df.columns, 1):
        style(ws.cell(2, i, k), TEAL)
        longest = max(df[k].map(str).map(len).max(), len(k))
        ws.column_dimensions[get_column_letter(i)].width = min(
            75, max(12, len(k) + 5, longest + 3 if df[k].dtype == "object" else 14)
        )
    for r, values in enumerate(df.itertuples(index=False, name=None), 3):
        for c, (k, v) in enumerate(zip(df.columns, values), 1):
            cell = ws.cell(r, c, None if pd.isna(v) else v)
            if r % 2 == 1:
                cell.fill = PatternFill("solid", fgColor=PAPER)
            if isinstance(v, float):
                cell.number_format = (
                    "0.0%;[Red](0.0%);0.0%"
                    if k.endswith("%")
                    else "0.00;[Red](0.00);0.00"
                )
            if isinstance(v, str) and len(v) > 68:
                cell.alignment = Alignment(wrap_text=True, vertical="center")
                ws.row_dimensions[r].height = 18 * (1 + len(v) // 65)
    ws.auto_filter.ref = ws.dimensions
    return ws


def build():
    book = Workbook()
    book.remove(book.active)
    x = tables("exchange")
    x["strategy"] = x.strategy.map(LABELS)
    x["season"] = x.season.replace({"pooled": "Both"})
    x["scope"] = x.season
    x.loc[
        (x.season == "2025")
        & (~x.strategy.isin(["Bot", "Historical rules", "Bot + historical"])),
        "scope",
    ] = "2025 fit"
    cols = {
        "sport": "Sport",
        "scope": "Season",
        "strategy": "Strategy",
        "bets": "Picks",
        "risk": "Risk u",
        "net": "Net u",
        "roi": "ROI %",
        "stress": "Worse u",
        "drawdown": "Drawdown u",
        "ex3": "Ex top 3 u",
        "equal_risk_delta": "Equal risk vs bot u",
        "delta": "vs bot u",
        "delta_low": "Low 95% u",
        "delta_high": "High 95% u",
    }
    show = x[x.strategy.isin(["Bot", "Bot + historical"]) & (x.season != "2025")].copy()
    show = show.sort_values(
        ["season", "sport", "strategy"],
        key=lambda col: (
            col.map({"NFL": 1, "NHL": 2, "NBA": 3}) if col.name == "sport" else col
        ),
    )
    overview = sheet(
        book,
        "Results",
        "01    /    Bot vs historical add-on     •     Paper results through December 2026",
        show[list(cols)].rename(columns=cols),
    )
    for i, note in enumerate(
        [
            "Read first    /    No NFL or NHL strategy cleared both adjusted tests for higher profit and ROI. NBA is exploratory.",
            "Both includes 2025 plus partial 2026. The bot has already been studied on these games. All profits are simulated.",
            "Prices include estimated fees and 1¢ slippage. Worse adds another 1¢. Equal risk scales each strategy to the bot’s total stake.",
            "The last two columns bound the raw profit difference by paired week resampling. They are unadjusted for multiple comparisons.",
            "See Exchange for the complete screen, Claims for the supplied examples and Picks for every matched exchange bet.",
        ],
        17,
    ):
        overview.merge_cells(
            start_row=i, start_column=1, end_row=i, end_column=len(cols)
        )
        style(overview.cell(i, 1, note), PAPER, NAVY)
        overview.row_dimensions[i].height = 22
    sheet(
        book,
        "Exchange",
        "02    /    Exchange simulations     •     2025 fit rows are in-sample",
        x[list(cols)].rename(columns=cols),
    )
    claims = tables("claims")
    cc = [
        "sport",
        "claim",
        "side",
        "market",
        "period",
        "bets",
        "wins",
        "losses",
        "pushes",
        "net",
        "roi",
        "stress",
    ]
    sheet(
        book,
        "Claims",
        "03    /    Sportsbook checks     •     Fade bets the opponent at its own odds",
        claims[cc].rename(columns=cols),
    )
    b = tables("book")
    b = b[b.period.isin(["test", "2025", "2026"])]
    sheet(
        book,
        "Sportsbook",
        "04    /    Test includes both seasons     •     Worse reduces win profit by 5%",
        b[
            [
                "sport",
                "market",
                "strategy",
                "period",
                "wins",
                "losses",
                "pushes",
                "risk",
                "net",
                "roi",
                "stress",
                "ex3",
                "drawdown",
            ]
        ].rename(columns=cols),
    )
    rules = []
    for sport in ["nfl", "nhl", "nba"]:
        for market in ["ats", "ml", "poly"] if sport == "nfl" else ["ml", "poly"]:
            leaders = pd.read_csv(CACHE / f"{sport}_{market}_leaders.csv")
            transferred = json.loads((CACHE / f"{sport}_transfer.json").read_text())
            for i, row in enumerate(leaders[leaders.selected].itertuples(), 1):
                rules.append(
                    [
                        sport.upper(),
                        market,
                        i,
                        row.rule,
                        row.train_n,
                        row.train_stress,
                        row.validation_n,
                        row.validation_stress,
                        market == "ml" and row.rule.split(" & ") in transferred,
                    ]
                )
    sheet(
        book,
        "Rules",
        "05    /    Selected rules     •     Only transferred ML rules enter the historical add-on",
        pd.DataFrame(
            rules,
            columns=[
                "Sport",
                "Market",
                "Rank",
                "All conditions required",
                "Fit picks",
                "Fit worse u",
                "Validation picks",
                "Validation worse u",
                "Transferred",
            ],
        ),
    )
    p = tables("exchange_picks")
    p["strategy"] = p.strategy.map(LABELS)
    p = p.sort_values(["sport", "strategy", "day", "game_id"])
    sheet(
        book,
        "Picks",
        "06    /    Exchange picks     •     Filter by strategy before totaling. A vertical bar separates rule votes",
        p[
            [
                "sport",
                "strategy",
                "day",
                "team",
                "opp",
                "season",
                "game_id",
                "minute",
                "units",
                "odds",
                "net",
                "stress",
                "rules",
            ]
        ].rename(columns=cols),
    )
    prices = pd.read_csv(CACHE / "nfl_price_checks.csv")
    sheet(
        book,
        "NFL checks",
        "07    /    Additional NFL picks only     •     Decisions fixed at 60 minutes, repriced closer to kickoff",
        prices.rename(
            columns={
                **cols,
                "entry": "Minutes to game",
                "avg_drift_cents": "5m vs 60m cost (cents)",
            }
        ),
    )
    for sport, t in p.groupby("sport", sort=False):
        t = t[t.strategy.isin(["Bot", "Bot + historical"])]
        equity = (
            t.pivot_table(
                index="day",
                columns="strategy",
                values="net",
                aggfunc="sum",
                fill_value=0,
            )
            .sort_index()
            .cumsum()
        )
        ws = sheet(
            book,
            sport + " curve",
            sport + "   /   Cumulative paper profit in units",
            equity.reset_index(),
        )
        ws.column_dimensions["A"].width = 22
        chart = LineChart()
        chart.add_data(
            Reference(ws, min_row=2, min_col=2, max_col=3, max_row=ws.max_row),
            titles_from_data=True,
        )
        chart.set_categories(Reference(ws, min_col=1, min_row=3, max_row=ws.max_row))
        chart.title = sport + "    /    Simulated profit at each strategy’s stakes"
        chart.y_axis.title = "Cumulative net units"
        chart.x_axis.tickLblSkip = max(1, len(equity) // 7)
        chart.legend.position = "b"
        chart.width = 24
        chart.height = 11
        for line, color in zip(chart.series, [NAVY, TEAL]):
            line.graphicalProperties.line.solidFill = color
            line.smooth = False
        ws.add_chart(chart, "E3")
    book.save(OUTPUT)
    check = load_workbook(OUTPUT, read_only=True)
    assert check["Picks"].max_row == len(p) + 2 and len(check.sheetnames) == 10
    check.close()
    print(OUTPUT)


if __name__ == "__main__":
    build()
