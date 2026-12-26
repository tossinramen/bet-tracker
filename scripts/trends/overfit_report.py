"""Assemble the audit results without searching or choosing more rules."""

import zipfile
import numpy as np
import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.formatting.rule import ColorScaleRule
from .walk_audit import OUT
from .download import CACHE
from .workbook import sheet, TEAL, NAVY


def cutoff_audit():
    """Keep the old 203 intact and publish a corrected subset using a numeric tolerance."""
    all_rules = pd.read_csv(CACHE / "nba_extended_audit.csv")
    raw = pd.read_csv(CACHE / "nba_203.csv")
    tiny = all_rules.loc[
        all_rules[["stress23_24", "stress25"]].min(axis=1) <= 1e-8
    ].copy()
    corrected = raw[~raw["Source rule"].isin(tiny.rule)].copy()
    corrected.rename(columns={"Rank": "Old rank"}, inplace=True)
    corrected.insert(0, "Rank", np.arange(len(corrected)) + 1)
    assert (
        len(tiny) == 9 and len(corrected) == 198 and corrected["Paper ID"].count() == 7
    )
    tiny = tiny[["rule", "stress23_24", "stress25", "net25", "net"]].copy()
    tiny["on_203"] = tiny.rule.isin(raw["Source rule"])
    tiny.to_csv(OUT / "zero_validation.csv", index=False, encoding="utf-8-sig")
    corrected.to_csv(OUT / "nba_198.csv", index=False, encoding="utf-8-sig")
    return corrected, tiny


def load(name):
    return pd.read_csv(OUT / (name + ".csv"))


def table(wb, title, caption, frame):
    frame = frame.copy()
    frame.columns = [k.replace("_", " ") for k in frame]
    ws = sheet(wb, title, caption, frame)
    ws.freeze_panes = "B3"
    ws.auto_filter.ref = f"A2:{get_column_letter(len(frame.columns))}{len(frame)+2}"
    ws.sheet_view.zoomScale = 85
    for i, k in enumerate(frame.columns, 1):
        col = get_column_letter(i)
        if k in ("rule", "text", "check", "What to remember", "clusters"):
            ws.column_dimensions[col].width = min(
                75, max(20, max(frame[k].map(str).map(len)) + 1)
            )
        if k in ("method", "group", "sport", "Approach", "strategy"):
            ws.column_dimensions[col].width = 24
        if k in (
            "Net u",
            "ROI",
            "2023 u",
            "2024 u",
            "2025 u",
            "2026 u",
            "Net change u",
            "ROI change",
        ):
            ws.conditional_formatting.add(
                f"{col}3:{col}{len(frame)+2}",
                ColorScaleRule(
                    start_type="num",
                    start_value=-0.10 if "ROI" in k else -40,
                    start_color="F3B7A7",
                    mid_type="num",
                    mid_value=0,
                    mid_color="FAFBFC",
                    end_type="num",
                    end_value=0.10 if "ROI" in k else 40,
                    end_color="8DD9C4",
                ),
            )
        for j in range(3, 3 + len(frame)):
            cell = ws.cell(j, i)
            if cell.data_type == "f":
                cell.data_type = "s"
            if isinstance(cell.value, str) and len(cell.value) > 55:
                cell.alignment = Alignment(wrap_text=True, vertical="center")
                ws.row_dimensions[j].height = max(
                    ws.row_dimensions[j].height or 0, 18 * (len(cell.value) // 55 + 1)
                )
            if isinstance(cell.value, float):
                if (
                    "roi" in k.lower()
                    or k.startswith("diff ")
                    or k in ("adj lower", "overlap", "Rate", "Positive share", "Win %")
                ):
                    cell.number_format = "0.0%;[Red](0.0%);0.0%"
                if k in (
                    "adjusted",
                    "raw p",
                    "p market",
                    "fraction at least",
                    "max adjusted",
                ):
                    cell.number_format = "0.0000"
    return ws


def build():
    roll = load("rolling")
    folds = load("folds")
    full = load("full_search")
    proxy = load("nba_random_shortlists")
    assert len(folds) == 24 and len(full) == 201 and len(proxy) == 5001
    assert full.iloc[0].validated == 796 and np.isclose(
        full.iloc[0].test_net, -15.0601349479
    )
    assert np.allclose(roll.net, folds.groupby("method").net.sum().loc[roll.method])
    fixed = load("fixed")
    assert len(fixed) == 35 and len(load("nba_806_tests")) == 806
    wb = Workbook()
    wb.remove(wb.active)
    corrected, tiny = cutoff_audit()
    piv = (
        folds.pivot(index="method", columns="test", values="net")
        .loc[roll.method]
        .reset_index()
    )
    piv.columns = ["Approach", "2023 u", "2024 u", "2025 u", "2026 u"]
    piv["W–L–P"] = [f"{v.wins}–{v.losses}–{v.pushes}" for v in roll.itertuples()]
    piv["Bets"] = roll.bets
    piv["Net u"] = roll.net
    piv["ROI"] = roll.roi
    piv["Low ROI"] = roll.roi_lo
    piv["High ROI"] = roll.roi_hi
    ws = table(
        wb,
        "Walk forward",
        "Next-season results   /   One unit per game   •   2026 is partial   •   Historical replays",
        piv,
    )
    for j in range(3, 9):
        ws.row_dimensions[j].height = 29
    notes = [
        (
            "Verdict",
            "None of the six annual search methods earned a positive pooled return. Do not combine rows because markets and games overlap.",
        ),
        (
            "Read the year",
            "Season labels are start years. Every test uses prior years only for ranking and validation. NBA spreads before 2025 use −110 prices.",
        ),
        (
            "NBA paper rules",
            "The +114.59u result used both seasons to choose rules. Expanded annual search results here are from separately selected baskets.",
        ),
        (
            "Uncertainty",
            "Low and high are pointwise 95% ranges from 20,000 weekly resamples by season. These ranges omit selection bias.",
        ),
        (
            "Price tests",
            "Sportsbook stress reduces winning profit 5%. Exchange stress adds one cent to the modeled price. A worse spread is graded at the same payout.",
        ),
        (
            "Bot comparison",
            "Same market uses 1u on each team's sportsbook side. Exchange uses the bot's usual stake, slippage and fee assumptions. Only NFL extras are implemented as an exchange add-on.",
        ),
        (
            "Simulations",
            "Market nulls assume independent results across games at no-vig book or signal probabilities. Both teams share a result. Pregame inputs and pushes stay fixed.",
        ),
        (
            "Interpretation",
            "See OVERFITTING.md for cutoffs, caveats, multiple testing and reproduction. Only new games after the selection date can assess the current rules prospectively.",
        ),
    ]
    for j, (k, v) in enumerate(notes, 11):
        for a, b, txt in [(1, 2, k), (3, 11, v)]:
            ws.merge_cells(start_row=j, end_row=j, start_column=a, end_column=b)
            c = ws.cell(j, a, txt)
            c.font = Font(
                name="Calibri", size=12, bold=a == 1, color="FFFFFF" if a == 1 else NAVY
            )
            c.fill = PatternFill("solid", fgColor=TEAL if a == 1 else "EEF5F8")
            c.alignment = Alignment(wrap_text=True, vertical="center", indent=1)
        ws.row_dimensions[j].height = 45
    sim = full.iloc[1:]
    summary = pd.DataFrame(
        [
            {
                "Metric": k,
                "Real": full[k].iloc[0],
                "Simulated median": sim[k].median(),
                "Low": sim[k].quantile(0.025),
                "High": sim[k].quantile(0.975),
                "Positive share": (sim[k] > 0).mean(),
            }
            for k in ("train_roi", "validate_roi", "test_roi", "test_net", "validated")
        ]
    )
    summary.to_csv(OUT / "full_summary.csv", index=False)
    table(
        wb,
        "Full search",
        "Entire 1,550,952-selection NBA screen   /   200 simulations against the observed screen",
        summary,
    )
    comp = load("same_market")
    table(
        wb,
        "Same market",
        "Same priced games and 1u per pick   /   Fixed rules include hindsight. Bot sides are repriced at the same book.",
        comp[
            [
                "method",
                "games",
                "bot_n",
                "bot_net",
                "bot_roi",
                "bets",
                "net",
                "roi",
                "equal_risk",
                "delta_roi",
                "diff_lo",
                "diff_hi",
                "adj_lower",
            ]
        ],
    )
    t = load("thresholds")
    summary = (
        t.assign(positive=t.net > 0)
        .groupby(["group", "rule"])
        .agg(
            variants=("net", "size"),
            profitable=("positive", "sum"),
            lowest=("net", "min"),
            highest=("net", "max"),
        )
        .reset_index()
    )
    f = fixed.merge(summary, how="left", on=["group", "rule"])
    table(
        wb,
        "Paper rules",
        "Selected rules   /   Recent two seasons   •   Variant range changes one threshold at a time",
        f[
            [
                "group",
                "rule",
                "bets",
                "wins",
                "losses",
                "pushes",
                "net2025",
                "net2026",
                "net",
                "roi",
                "marginal_net",
                "variants",
                "profitable",
                "lowest",
                "highest",
                "text",
            ]
        ],
    )
    x = load("exchange")
    x.loc[(x.strategy == "bot+basket") & (x.period != "2026"), "strategy"] = (
        "bot+basket (includes fit)"
    )
    table(
        wb,
        "Exchange",
        "Historical exchange replays   /   Filter by period   •   Compare equal risk and delta ROI",
        x,
    )
    table(
        wb,
        "Corrected 198",
        "NBA   /   198 profitable in 2026 of 787 qualifying   •   Break-even validation rows excluded",
        corrected,
    )
    ws = table(
        wb,
        "Rounding",
        "Nine break-even rows   /   Five were on the 203 list   •   None in the paper bot",
        tiny,
    )
    for cell in ws["B"][2:]:
        cell.number_format = "0.00E+00"
    for title, path, caption in [
        (
            "Walk details",
            "folds",
            "Training, validation and test shown separately   /   Validation starts the year after training and ends before the test",
        ),
        (
            "Search stress",
            "rolling",
            "Pooled annual tests   /   Cost and concentration checks   •   One-sided market p adjusted across six methods",
        ),
        (
            "Fixed stress",
            "fixed",
            "All paper rules   /   Deletion, cost and line tests   •   Individual confidence intervals exclude selection bias",
        ),
        (
            "Thresholds",
            "thresholds",
            "One change per row   /   Last column gives the full portfolio after changing just this rule",
        ),
        (
            "Bot cutoffs",
            "bot_thresholds",
            "Existing moneyline thresholds   /   Moves are price changes in cents per dollar",
        ),
        (
            "Later trades",
            "late",
            "Five minutes before start   /   Stake-weighted move in cents   •   No guarantee of available fills",
        ),
        (
            "Stake size",
            "sizing",
            "Variable staking against 1u on the same picks   /   ROI differences in percentage points",
        ),
        (
            "Overlap",
            "overlap",
            "Same games as a fraction of the smaller rule   /   Phi is correlation of game selection",
        ),
        (
            "Grouped voting",
            "clusters",
            "Collapse connected rules with ≥40% overlap   /   Majority within each group, then one vote each",
        ),
        (
            "Simulation checks",
            "nba_null",
            "5,000 simulated NBA seasons   /   Observed vs simulated   •   Proxy approximates manual selection",
        ),
        (
            "NBA tests",
            "nba_806_tests",
            "2026 only   /   Filter paper key to see selected rules   •   Adjustment uses the best standardized result in 806",
        ),
        (
            "NFL and NHL tests",
            "families_null",
            "5,000 simulated outcomes   /   Family adjustment includes alternatives and portfolio",
        ),
        (
            "Exchange tests",
            "bot_sim",
            "20,000 simulated outcomes at signal prices   /   Adjustment covers these four comparisons only",
        ),
        (
            "Seasons",
            "season",
            "Apply fixed rules backwards   /   Earlier seasons include discovery and selection",
        ),
        (
            "Annual selections",
            "walk_rules",
            "Exact rules selected for each test year   /   Vote once per rule and skip ties",
        ),
        (
            "Coverage",
            "quality",
            "Game archive before price exclusions   /   Recomputed previous and expanding statistics",
        ),
        (
            "Full draws",
            "full_search",
            "Run 0 uses real outcomes   /   Runs 1–200 simulate the original expanded search",
        ),
    ]:
        table(wb, title, caption, load(path))
    target = CACHE / "Overfitting audit.xlsx"
    wb.save(target)
    check = load_workbook(target, read_only=True)
    assert (
        check["NBA tests"].max_row == 808 and check["Annual selections"].max_row == 242
    )
    print("Verified", len(check.sheetnames), "sheets", target)
    check.close()
    with zipfile.ZipFile(
        CACHE / "Overfitting data.zip", "w", zipfile.ZIP_DEFLATED
    ) as z:
        for f in OUT.iterdir():
            if f.suffix in (".csv", ".json", ".txt") and f.name != "full_random.csv":
                z.write(f, f.name)
    print(load("full_summary").round(4).to_string(index=False))


if __name__ == "__main__":
    build()
