# Handoff for Claude or Codex

## Live trackers moved off ESPN, December 26 (Claude)

ESPN blocks the server, so the three trend trackers never posted there. They now use `signals/exchange.py` (Polymarket first, Kalshi as price backup), `signals/nba_results.py` (scores and past spreads in `data/nba_results.json`) and `signals/injuries.py` (prop check). Sections below that describe ESPN quotes refer to the research and the old tracker.

- All ten rules are live. Official team turnovers come from `https://lolmodel.vercel.app/nba_team_turnovers.json`, written by `nba/nbasim/team_turnovers.py` in lolmodel during its automatic update. Player turnovers do not add up to team totals.
- Historical vote: 346–201, +114.59u. The rules were chosen on this same history, so it is not a forecast.
- Rebuild the history file with `python -m scripts.trends.seed_nba_results`. It is needed at the start of each season.
- The NBA Cup final is a listed game that does not count as regular season. Remove it from the server's file next December.
- The user uploads files to the server personally.

## Market and bid research, December 26 (Claude)

Read [the results](../market_research/RESULTS.md). Code is in `scripts/market_research/`, never imported by the bot. Outputs are in `data/market_research/` (ignored by git). Trade prints are in `../bet-research/fills/`, outside the repo. No production file was changed and nothing was deployed.

Status: signal tests, opener replication, walk-forward model, bid replay and fair-price regrade are finished. No new signal qualified. The open candidate is execution: bid at the signal price, then cross at T−10 if still within 1¢.

Next, in order, each needing the user's approval before touching the bot:

1. Paper-log bids beside the existing alerts: bid, ask, sizes, time, fill evidence, T−10 quote, final price. Keep existing alerts and grading as the baseline.
2. Compare on new games only, with the rules above frozen. Judge on mark to the final price first, results second.
3. Collect Polymarket and Kalshi spread prints before claiming any NBA or NFL ATS trend works with bids.
4. Save timed NBA Kalshi quotes. That comparison is currently impossible.

```powershell
python -m scripts.market_research.fetch_trades nfl   # also nhl, nba. Resumes, skips saved games
python -m scripts.market_research.panel
python -m scripts.market_research.signals_test
python -m scripts.market_research.opener_test
python -m scripts.market_research.opener_overlap
python -m scripts.market_research.walk_model
python -m scripts.market_research.max_price
python -m scripts.market_research.bids
python -m scripts.market_research.bid_compare
python -m scripts.market_research.bid_delay
python -m scripts.market_research.break_even
python -m unittest scripts.test_market_research
```

## Overfitting audit completed December 26

Read [the audit](OVERFITTING.md), [24-sheet workbook](../../data/trends/Overfitting%20audit.xlsx) and [corrected 198-row list](../../data/trends/overfit/nba_198.csv). The audit changed no production signals. All 62 tests passed. The five-hour meter was 88% used at 09:10 ET with a reset expected around 13:07 ET. Preserve the ignored data/trends/overfit folder or the [CSV and JSON archive](../../data/trends/Overfitting%20data.zip).

Use the original Python environment plus scipy and numba. The commands below run offline with the saved inputs, sibling lolmodel NBA lines and bet-research/strategy snapshots. The first command reuses completed fold JSON and ticket CSV pairs. For a clean rerun, archive the existing overfit folder elsewhere first and start with an empty output folder. Keep this dated run separate from new games. The 200 full searches can take several minutes.

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$env:MKL_NUM_THREADS='1'
python -m scripts.trends.walk_audit
python -m scripts.trends.null_audit
python -m scripts.trends.full_null
python -m scripts.trends.robust_audit
python -m scripts.trends.bot_audit
python -m scripts.trends.overfit_report
python -m unittest discover -s scripts -p "test_*.py"
```

The original 203 list is retained for reproduction. Use a positive profit tolerance of 1e-8 units for future validation to exclude floating-point ties. Nine of 796 legacy candidates fail this check, including five of 203 with positive 2026 profit. All ten current NBA paper rules remain unchanged. The next independent evidence requires new games.

## Earlier bot implementation

Dec 26 update. The four recommended NFL and NHL paper trackers and ten NBA spread rules are implemented locally in main.py and signals/. See the [deployment notes](../../README.md#paper-alerts-and-pick-notifications). The remote service was not changed. The original Dec 25 [research results](RESULTS.md) and [workbook](../../data/trends/Trend%20research.xlsx) remain the reference for pre-change signals. The [NBA spread study](NBA_SPREADS.md) covers the expanded search and reproduction steps. All 57 tests passed. The five-hour meter showed 54% used at 08:50 ET with a reset expected at 13:07 ET.

Run `python -m scripts.trends.nba_203` to reproduce the [203-row report](../../data/trends/nba_203.html), Excel workbook and CSVs using the saved audit and archived prices. It verifies the ten fixed rules in signals/nba_trends.py across 1,681 priced games, checks all 760 votes and replays the eight requested rules plus the two extras. The full replay went 346–201 for +114.59u. This is a hindsight selection. Keep these rules fixed for forward testing and separate new T−20 alerts from the original single-rule entries. New entries in data/nba_ats_alerts.json include rules and opposing_rules. No real orders are placed.

Run `python -m scripts.trends.check_signals` after verification to compare the production rule decisions against the original tickets. Run `python -m scripts.trends.nba_spreads` for the NBA spread workbook, or add `--fetch` to populate missing archived prices. The new NBA spread search is separate from the original seven searches.

## Resume from the saved inputs

Use the bet-tracker root with Python 3.12, the bot dependencies and pandas, numpy, pyarrow and openpyxl. The run used pandas 2.3.3, numpy 1.26.4, pyarrow 14.0.2 and openpyxl 3.1.2. Six small input snapshots in data/trends end in _history.parquet and _matched.parquet. They retain the ordered away and home rows and original market decisions. The data directory is ignored by git. Preserve the snapshots if moving machines.

```powershell
python -m scripts.trends.run nfl --saved
python -m scripts.trends.run nhl --saved
python -m scripts.trends.run nba --saved
python -m scripts.trends.verify
python -m scripts.trends.workbook
python -m unittest discover -s scripts -p "test_*.py"
```

Run one sport to resume that stage. The last two research commands use all three sports. Close the workbook before replacing it. Verification checks per-strategy uniqueness and recomputes profit from recorded odds. All 8,601 strategy rows reconciled, including repeated games across alternatives. All 41 unit tests passed. The three chart endpoints matched the pooled results.

## Full rebuild

Without --saved, each run rebuilds and replaces its paired snapshots. The raw source files can change, so prefer --saved for exact comparison. The download commands fill absent public inputs only.

```powershell
python -m scripts.trends.download nfl
python -m scripts.trends.download nhl
python -m scripts.trends.run nfl
python -m scripts.trends.run nhl
python -m scripts.trends.run nba
```

- NFL uses scripts/nfl_moneylines.csv, ../lolmodel/nfl/data/margin_teamgames.parquet and cache/epa under that data folder, plus nflverse downloads.
- NHL uses ../lolmodel/nhl/data/nhl_games.csv and odds.csv, the NHL scores for Dec 19–24 and ../bet-research/strategy/nhl_extended.json with nhl_poly, nhl_poly_extra and nhl_kal JSONL snapshots.
- NBA uses ../lolmodel/nba/data/sim/T_logs_* and lines_* with ../bet-research/strategy/checkpoints.csv, flow_sample.jsonl, extra_flow.jsonl and share_picks.csv. Each saved bot pick was checked against the local reference for eligibility, signal price and size. The NBA prop engine is outside this moneyline comparison.
- No trade keys, .env, Discord session or production data are needed. The research imports the existing decision functions.

## Progress and output map

1. Reproduced the repository NFL replay. Verified local game results, built season-lagged features and checked the eight quoted trends. Use *_claims.csv and *_claim_picks.csv.
2. Ranked one- through four-condition rules on older games. NFL used 2014–21 for discovery and 2022–24 for validation. NHL used 2018–22 and NBA 2019–22, both validating in 2023–24. Use *_counts.json and *_leaders.csv. The selected column marks the accepted basket.
3. Tested sportsbook rules on 2025 onward and ran exchange comparisons with the bot. Use *_book.csv, *_exchange.csv and their *_picks.csv files. The rules field separates simultaneous votes with a vertical bar. The *_transfer.json files record rules eligible for exchange use.
4. The user explicitly requested NBA exploration after the first two sports. The final simultaneous check covers all three leagues. The NHL defense average was recomputed directly from scores to keep 2.7 out of the strict under-2.7 group. The adjusted check stayed negative.
5. Isolated the NFL additions in nfl_additions.csv. See nfl_price_checks.csv for later-price sensitivity. For future research, keep the nine rules fixed and collect genuinely new games with signal-time asks and sizes. Do not feed 2026 outcomes into selection and call it a fresh test.

## Usage checkpoint

The five-hour Codex meter began at 0% used, was 8% near the NFL checkpoint and showed 28% used at 20:55 ET. The reset reported was Dec 26 at about 01:42 ET. The weekly meter showed 79% used. These are session readings at the time of work, not a live monitor. No credit balance was reported.

