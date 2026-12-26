# NBA spread study · Dec 26, 2026

**Audit update.** The [overfitting audit](OVERFITTING.md) found five break-even validation entries among the 203. Use the [corrected 198](../../data/trends/overfit/nba_198.csv) or the [audit workbook](../../data/trends/Overfitting%20audit.xlsx). The original files below preserve the selection history. No paper rule was affected. New games are needed to evaluate them independently.

**The local NBA spread tracker now includes ten paper rules.** Open [the searchable 203 trends](../../data/trends/nba_203.html), [the Excel workbook](../../data/trends/NBA%20203%20trends.xlsx) or [the CSV](../../data/trends/nba_203.csv). Each trend shows both seasons through Dec 23, 2026. The [547 replayed picks](../../data/trends/nba_paper_picks.csv) include supporting and opposing rule IDs.

| Historical simulation | 2025–26 W–L | Net | 2026–27 W–L | Net | Combined W–L | Net | ROI |
|---|---:|---:|---:|---:|---:|---:|---:|
| Eight requested rules | 165–103 | +46.93u | 74–50 | +17.43u | 239–153 | +64.36u | 16.4% |
| Eight plus the two extras | 251–140 | +89.14u | 95–61 | +25.45u | 346–201 | +114.59u | 20.9% |

The ten rules were selected after inspecting these results. Treat the replay as exploratory. The first independent test starts with new alerts after deployment. Each rule abstains if it qualifies both sides. The bot takes the side with more votes at 1u and skips ties. Of 47 games with opposing votes, 30 tied. The replay used archived prices. A missing spread or price skips that game. A missing total, moneyline or prior statistic only affects rules using that input.

The eight requested rules include three from the first search and five from the 203. For extras, require at least 60 bets overall, 15 this season, a 60% win rate overall, 55% each season, +10u overall and +2u this season. In descending order of combined profit, skip candidates sharing at least 40% of the smaller game list with any retained rule. Two additional rules passed and nine were skipped for overlap. The road rule went 73–41 for +25.84u and the rested teams facing a winning opponent after a close ATS loss went 72–48 for +17.87u. Run `python -m scripts.trends.nba_203` after the expanded search to verify all votes against the game archive and regenerate the reports.

## Earlier comparison with NBA moneyline alerts

The original NBA moneyline alerts remain unchanged. Grading the bot's 334 team selections against the spread with its original stakes produced +46.42 units on 555 staked. Its existing simulated moneyline return on those teams was +79.68 units. The spread alternative was profitable but earned 33.26 fewer units.

[Open the workbook](../../data/trends/NBA%20spread%20research.xlsx) or inspect [the individual tickets](../../data/trends/nba_ats_picks.csv). Each row in the following table is an alternative strategy. They share games and their profits cannot be added together.

| Strategy | 2025–26 net | 2026–27 to date | Combined W–L | Units risked | Combined net | ROI |
|---|---:|---:|---:|---:|---:|---:|
| Original moneylines | +32.91 | +46.77 | 191–143 | 555 | +79.68 | 14.4% |
| Same teams ATS, original stakes | +14.60 | +31.83 | 187–147 | 555 | +46.42 | 8.4% |
| Same teams ATS, flat 1u | +6.56 | +16.48 | 187–147 | 334 | +23.05 | 6.9% |
| First qualifying ATS rule | +6.31 | +8.86 | 22–5 | 27 | +15.17 | 56.2% |
| Ten ATS rules together | −2.05 | −22.35 | 261–262 | 523 | −24.40 | −4.7% |
| Historical sportsbook ML rules applied to spreads | +19.52 | −37.69 | 243–240 | 483 | −18.17 | −3.8% |

## One small sample to watch

The first qualifying rule took the team allowing fewer points per game in a matchup with a total of 220 or lower and a normalized moneyline probability from 45% to 55%. The normalization divides one side's implied probability by the sum for both sides. That rule went 9–2 and then 13–3. The workbook lists these 27 picks as “First ATS rule”. The sample is small and drawn from a large search. The new paper alert uses a simultaneous book quote 20 minutes before tipoff. The same rule on archived closing inputs matched all 27 saved picks. ESPN team schedules reproduced the pregame averages across all 3,362 team rows. The [NBA Cup final](https://www.nba.com/news/nba-cup-frequently-asked-questions) is excluded.

## Expanded search

[The expanded workbook](../../data/trends/NBA%20expanded%20ATS.xlsx) gives separate results for the ten original rules, the ten new finalists, the 796 candidates passing validation and the betting records for the finalists. Its selection column identifies the original finalists. See the 203 workbook for the later paper choices.

- Three original rules made money across both seasons combined. Only the first rule made money in each season. The other two earned +8.41u and +5.00u overall but lost 7.43u and 8.22u in the partial 2026–27 season.
- The second screen used 131 conditions including 49 new ones, with up to four per selection and a 120-pick minimum. It evaluated 1,550,952 distinct 2019–22 training selections, including some from the original search. The highest-ranked 20,000 included 16,976 combinations with a new condition. All moving averages are lagged. An ATS margin of +4 means beating the line by four points.
- Candidates needed at least 50 picks in 2023–24 combined and 25 in the 2025 season, with positive profit in each of those windows after reducing winning payouts by 5%. Pricing was −110 up to 2024, then archived prices for the 1,681 games with lines in the last two seasons. The ten finalists were chosen by their weakest period's risk-adjusted score, requiring less than 40% overlap relative to the smaller selection. The 2025 season contributed to selection, so use only 2026 for the subsequent check.
- Of 796 candidates, 203 showed a positive 2026 result. Many overlap. The ten finalists together went 57–67 for −15.06u in the partial 2026 season, with four profitable individually. The full candidate list can be sorted by recent profit, which introduces hindsight bias. Earlier work had already inspected both seasons. New game results are needed to test any additional ideas independently.
- Reproduce from the repository root using `python -m scripts.trends.nba_more --fetch`, `python -m scripts.trends.nba_more_report` and `python -m scripts.trends.check_nba --schedules`. Cached prices and schedules are reused.

## How it was tested

- The local team logs and `../lolmodel/nba/data/sim/lines_*.parquet` yielded 8,647 regular-season games with matching dates, teams, scores and spreads. The saved NBA history ends Dec 23, 2026. The exchange bot sample ends Dec 22. Home handicaps are signed from the home's perspective. A zero margin after handicap pushes.
- Selection used 2019–22 seasons for discovery, 2023–24 for validation and 2025 onward for evaluation. The new ATS search used the existing NBA condition grid, 149,768 distinct training selections, a 200-pick training minimum and −110 assumed prices. The leader and ten-rule basket were selected before applying the later archived prices. Some earlier team and moneyline research had already seen these seasons.
- The local files record the spread but omit the price per side. For all 988 unique games used in evaluation, the script matched the same provider, game ID and handicap to the [ESPN odds archive](https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/401909088/competitions/401909088/odds). Three Nov 24, 2025 DraftKings entries lacked explicit closes. Those use the provider's non-live spread and price fields. The workbook also shows uniform −110 results.
- The comparison reuses the bot's T−20 side with the recorded sportsbook line. It does not establish that this line was available when the bot signaled. The exchange baseline includes modeled fees and slippage. For the ATS comparison original stakes means preserving 1u or 2u on each pick. The weekly 95% ROI interval for that alternative spans −1.6% to +17.4%, before correcting for multiple tests.
- Run `python -m scripts.trends.nba_spreads` from the project root with the local snapshots and price cache. Add `--fetch` to retrieve missing prices. Both the scripts and result files are separate from live NBA alerts.

