"""Readable review of the December player research and NFL rule changes."""

from openpyxl import Workbook, load_workbook
import pandas as pd

from .player_data import DIR
from .situation_report import sheet

BOOK = DIR / "Quarterbacks and goalies.xlsx"


def read(stem):
    return pd.read_csv(DIR / (stem + ".csv"))


def run():
    book = Workbook()
    book.remove(book.active)
    guide = [
        (
            "NFL changes",
            "Four new votes in the local paper tracker. The Prescott and Monday versions reconstruct the quoted counts. They were identified after looking at the games.",
        ),
        (
            "Prescott",
            "Take the winning nondivision opponent ATS when Dallas is favored and Prescott is listed. Includes playoffs. Spread favorite uses the paper board at signal time.",
        ),
        (
            "Monday",
            "Take the home moneyline against a road underdog after a road Monday with under seven days between games. Includes playoffs and Monday afternoons. Paper uses exchange underdog status.",
        ),
        (
            "Rest",
            "Regular season. Take a team above .600 against an opponent with less rest and at most one win in its previous four games.",
        ),
        (
            "Rebound",
            "Regular season. Take a team ATS one week after losing by 17+ when favored by more than three. One historical win lacked a payout price.",
        ),
        (
            "Original claims",
            "These use the broader original definitions. P is a one-sided market simulation. Holm corrects for six tests. Neither statistic tests the reconstructed filters.",
        ),
        (
            "Player screens",
            "Both teams need four prior games. Back takes the side named before vs. Fade takes the other side. The condition after vs describes the opponent of the named side.",
        ),
        (
            "Form",
            "Averages for teams use the current season before the game. Player EPA and save rates use four prior starts across teams and seasons. Off means the previous start.",
        ),
        (
            "Dates",
            "Training ended in 2021, validation used 2022–23, later games cover 2024 through Dec 27, 2026. The year denotes the start of the season.",
        ),
        (
            "Shortlist",
            "17 finalists chosen on earlier results. The larger table has 287 survivors. Sorting by later results introduces hindsight. The Walk tab reselects before each season.",
        ),
        (
            "Risk",
            "One unit at risk per ticket. Lower payout cuts winning profits by 5%. Ex top 3 removes the three biggest wins. ROI intervals resample active weeks. Rows overlap.",
        ),
        (
            "Starter checks",
            "QB identity uses the first QB dropback. Agree columns restrict to games where both QBs matched schedule listings. NHL uses actual starting goalies. Pregame confirmation times are unknown.",
        ),
        (
            "Exchange",
            "Saved 2025–26 exchange prices at T−60, including modeled fees and one cent of slippage. Extra bets exclude existing price-move picks. These are simulated returns.",
        ),
    ]
    sheet(
        book,
        "Guide",
        "Quarterbacks and goaltenders   /   Dec 28, 2026",
        pd.DataFrame(guide, columns=["topic", "description"]),
    )
    g = read("paper_games")
    summary = (
        g.assign(wins=g.result.gt(0), losses=g.result.lt(0), pushes=g.result.eq(0))
        .groupby(["strategy", "market"])
        .agg(
            bets=("net", "size"),
            wins=("wins", "sum"),
            losses=("losses", "sum"),
            pushes=("pushes", "sum"),
            net=("net", "sum"),
            stress=("stress", "sum"),
            roi=("net", "mean"),
        )
        .reset_index()
    )
    sheet(
        book,
        "Paper rules",
        "The four additions in isolation   /   Priced wagers only, before combining votes",
        summary,
    )
    sheet(
        book,
        "Old vs new",
        "Combined NFL ballots   /   ATS uses archived spreads. Poly uses exchange moneylines after the price-move rules pass.",
        read("paper_comparison"),
    )
    sheet(
        book,
        "Rule games",
        "Historical selections   /   Standalone versions. Handicaps for moneylines show favorite status only.",
        g[
            [
                "strategy",
                "day",
                "team",
                "opp",
                "market",
                "game_type",
                "handicap",
                "odds",
                "margin",
                "net",
                "game_id",
            ]
        ],
    )
    common = "sport rule market direction bets wins losses pushes net roi stress ex3 low high p".split()
    sheet(
        book,
        "Original claims",
        "Original wording and proxy cutoffs   /   See Guide for the two narrower reconstructions.",
        read("claim_checks")[common + ["holm"]],
    )
    detail = "kind train_n valid_n train_stress valid_stress bets2024 net2024 bets2025 net2025 bets2026 net2026 agree_n agree_net".split()
    sheet(
        book,
        "Shortlist",
        "2024–26 results   /   Ranked with data through 2023. Holm corrects for 17 finalists.",
        read("finalists")[common + ["holm"] + detail],
    )
    sheet(
        book,
        "All survivors",
        "Exploratory   /   Holm All corrects for all 287 survivors. Selected marks the original shortlist.",
        read("all_validated")[common + ["holm_all", "selected"] + detail],
    )
    sheet(
        book,
        "Walk",
        "One vote per rule   /   Reselecting on earlier data before each season",
        read("walk"),
    )
    sheet(
        book,
        "Exchange",
        "2025–26 moneylines only   /   Actual starters may have been unknown at the time of the snapshot.",
        read("exchange"),
    )
    for ws in book:
        for c in ws[3]:
            if c.value in ("P", "Holm", "Holm All") and c.column > 9:
                if c.value == "P":
                    c.value = "p-value"
                for col in ws.iter_cols(min_col=c.column, max_col=c.column, min_row=4):
                    for val in col:
                        val.number_format = "0.0000"
    book.save(BOOK)
    check = load_workbook(BOOK, read_only=True)
    assert check["Rule games"].max_row == 188 and check["All survivors"].max_row == 290
    check.close()


if __name__ == "__main__":
    run()
