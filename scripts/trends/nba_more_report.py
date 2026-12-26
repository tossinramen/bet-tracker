"""Export each individual rule, every finalist ticket and the full validation list."""

import numpy as np
import pandas as pd
from openpyxl import Workbook, load_workbook
from .download import CACHE
from .nba_more import dataset, extended
from .search import match
from .markets import grade
from .workbook import sheet, style, NAVY, TEAL, PAPER


def build():
    data = dataset(False)
    base, new = extended(data)
    flags = {**base, **new}
    approved = pd.read_csv(CACHE / "nba_extended_candidates.csv").query("passed").copy()
    recent = data.season.eq(2026).to_numpy()
    gr = grade(data, "ats")
    choices = []
    for rule in approved.rule:
        hit = match(flags, rule.split(" & ")) & gr.eligible
        net = gr.net[hit & recent].to_numpy()
        prior = gr.net[hit & data.season.eq(2025)].to_numpy()
        choices.append(
            dict(
                wins25=(prior > 0).sum(),
                losses25=(prior < 0).sum(),
                net25=prior.sum(),
                wins=(net > 0).sum(),
                losses=(net < 0).sum(),
                pushes=(net == 0).sum(),
                net=net.sum(),
                roi=net.mean() if len(net) else np.nan,
            )
        )
    approved = approved.reset_index(drop=True).join(pd.DataFrame(choices))
    approved.to_csv(CACHE / "nba_extended_audit.csv", index=False)
    bets = pd.read_csv(CACHE / "nba_extended_picks.csv")
    results = pd.read_csv(CACHE / "nba_extended_results.csv")
    for r in results.itertuples():
        t = bets[bets.selection == r.selection]
        assert not t.game_id.duplicated().any()
        assert np.isclose(t.net.sum(), r.net_both)
        assert np.isclose(t[t.season == 2026].net.sum(), r.net_2026)
    assert np.allclose(
        approved[approved.selected].net,
        results[results.selection.str.startswith("Expanded ")].iloc[:-1].net_2026,
    )
    wb = Workbook()
    wb.remove(wb.active)
    cols = {
        "selection": "Rule",
        "rule": "Required conditions",
        "record_2025": "2025 W-L-P",
        "net_2025": "2025 net u",
        "record_2026": "2026 W-L-P",
        "net_2026": "2026 net u",
        "roi_2026": "2026 ROI %",
        "ex3_2026": "2026 ex top 3 u",
        "record_both": "Both W-L-P",
        "net_both": "Both net u",
        "roi_both": "Both ROI %",
        "low_2026": "2026 low %",
        "high_2026": "2026 high %",
    }
    for name, caption in [
        ("Original", "Original finalists    /    Both seasons follow selection"),
        (
            "Expanded",
            "Expanded finalists    /    2025 used for selection. Only 2026 follows selection",
        ),
    ]:
        df = results[results.selection.str.startswith(name)][list(cols)].rename(
            columns=cols
        )
        ws = sheet(wb, name, caption, df)
        for cell in ws[ws.max_row]:
            style(cell, TEAL)
        for i, note in enumerate(
            [
                "2025 is the 2025–26 season. The partial 2026–27 season ends Dec 23. Each bet risks 1u at the archived price.",
                "Both summarizes the two seasons. Group rows count one side per game by vote. Individual rows overlap.",
                "Opp means opponent. 5g means the prior five games. The ATS margin is the scoring margin plus the signed handicap.",
                "The final columns give unadjusted 95% weekly ROI intervals. Small samples and repeated tests can exaggerate results.",
                "Original 1 is the only new bot rule. It uses the lower pregame points allowed average, total ≤220 and 45–55% no-vig probability.",
            ],
            15,
        ):
            ws.merge_cells(start_row=i, end_row=i, start_column=1, end_column=len(cols))
            ws.row_dimensions[i].height = 22
            style(ws.cell(i, 1, note), PAPER, NAVY)
    sheet(
        wb,
        "All candidates",
        "Passed validation    /    Ordered by results through 2025. Right-hand columns show 2026 only",
        approved[
            [
                "rule",
                "selected",
                "train_n",
                "n23_24",
                "n25",
                "wins25",
                "losses25",
                "net25",
                "wins",
                "losses",
                "pushes",
                "net",
                "roi",
            ]
        ].rename(
            columns={
                "rule": "Required conditions",
                "selected": "Finalist",
                "train_n": "2019–22 bets",
                "n23_24": "2023–24 bets",
                "n25": "2025 bets",
                "wins25": "2025 wins",
                "losses25": "2025 losses",
                "net25": "2025 net u",
                "wins": "2026 wins",
                "losses": "2026 losses",
                "pushes": "2026 pushes",
                "net": "2026 net u",
                "roi": "2026 ROI %",
            }
        ),
    )
    sheet(
        wb,
        "Tickets",
        "Filter by rule before summing    /    Margins from the selected team’s perspective",
        bets[
            [
                "selection",
                "season",
                "day",
                "team",
                "opp",
                "handicap",
                "margin",
                "cover",
                "odds",
                "net",
                "book",
                "rule",
            ]
        ].rename(
            columns={
                **cols,
                "cover": "ATS margin",
                "net": "Net u",
                "odds": "Decimal odds",
            }
        ),
    )
    sheet(
        wb,
        "Search inputs",
        "All 131 conditions    /    One to four per rule. At least 120 qualifying training bets.",
        pd.DataFrame(
            {
                "Condition": list(flags),
                "Source": ["Original"] * len(base) + ["New"] * len(new),
            }
        ),
    )
    target = CACHE / "NBA expanded ATS.xlsx"
    wb.save(target)
    check = load_workbook(target, read_only=True)
    assert check["Tickets"].max_row == len(bets) + 2
    check.close()
    print(target, len(approved), int((approved.net > 0).sum()), len(bets))


if __name__ == "__main__":
    build()
