# NFL moneyline replay

**Paper tracking only.** The hour-before-kickoff rule earned a simulated 6.49 units in the 2026 sample. Removing its three biggest wins changes that to a 2.90-unit loss. The 95% interval for return on stake spans **−18.9% to +44.6%** when resampling whole NFL weeks. The sample leaves substantial uncertainty about future returns.

## Rule

1. At 60 minutes before scheduled kickoff, compare the latest Polymarket trade with the average of the first ten trades. Express both prices from the same team's perspective. Require at least 15 trades and a last trade within six hours.
2. Follow a team whose price rose at least 5¢. Measure its share of all Polymarket BUY dollars through that cutoff. Simulate 2 units below 40% or 1 unit at 80% and above. Skip the middle.
3. Cap the ask at the signal price plus 1¢, rounded down to an exchange tick. Require at least 1.20 decimal odds after fees at the cap. For three minutes the bot can retry the quote while keeping the signal fixed.

## What transferred from the other sports

All rows use NFL moneylines. The NBA rule uses the last completed minute at T−20, a 4¢ move and the same buy-share tiers. The NHL rule requires both venues to move together. At T−60 it needs a 3¢ move and under 60% buy share for 2 units. Otherwise it checks at T−20 for a 2¢ move and at least 60% share for 1 unit. It can select each game once.

| Rule | 2025 season, 284 games | 2026 through Dec 24, 223 games |
| --- | ---: | ---: |
| NBA | 23–15, +1.89u | 25–14, +5.33u |
| NHL | 79–44, −4.37u | 57–35, −14.53u |
| NFL candidate | 21–10, +8.77u on 48u | 24–13, +6.49u on 53u |

The 2025 screen compared 60 combinations of five lead times, four move thresholds and three sizing plans. The plans were flat, double below 60% buy share, and the NBA tiers. Ranking by profit with 2¢ of slippage and a minimum of 30 picks selected the candidate. With a 60-pick minimum, the leader lost 8.61u in 2026. With a 100-pick minimum, even the best 2025 result was negative. Reducing the candidate's threshold to 4¢ also lost money in both seasons. These checks make the candidate exploratory.

## Execution assumptions

The replay models entry at the signal plus 1¢ and applies the [Polymarket sports taker fee](https://docs.polymarket.com/trading/fees) of `0.05 × price × (1 − price)` per share in both seasons. Units include fees. At 2¢ above the signal, the candidate returned +7.73u in 2025 and +5.35u in 2026. Historical best asks and available size are unknown.

As a separate check, a same-team buy printed at or below the cap within the following three minutes for 24 of 31 picks in 2025 and 27 of 37 in 2026. Those subsets returned +8.73u and +2.93u at the modeled price. A trade by another buyer cannot confirm a fill. The last pregame trade averaged about 2¢ below modeled cost in both seasons, another reason to track actual quotes.

## Reproduce

Run `python -m scripts.backtest_nfl --picks nfl_picks.csv` from the project root. The script runs offline and exports the 68 candidate picks. Weekly intervals use 10,000 resamples of Thursday–Wednesday groups with picks. They do not correct for testing multiple rules.

`nfl_moneylines.csv` contains derived snapshots from [Polymarket events](https://gamma-api.polymarket.com/events) and [trades](https://data-api.polymarket.com/v2/trades), plus [Kalshi historical trades](https://docs.kalshi.com/api-reference/historical/get-historical-trades) and recent trades. It includes decisive two-outcome markets only. Three 50/50 settlements were excluded. The Eastern kickoff date determines the season, including the playoffs.

- `start` is Unix time. The slug gives team A then team B. Winner 0 means A and 1 means B. Prices use team A's perspective. Openings average the first ten trades sorted by timestamp then price.
- Numeric suffixes give minutes before kickoff. Snapshots include trades through the cutoff. The NBA columns use trades strictly before T−20 and the last completed minute. Buy totals are dollars by team.
- Kalshi prices align both team contracts to team A. Blank prices indicate a Polymarket move below 2¢ or no usable market with the same teams and Eastern date. Four games in the 2025 season lacked usable Kalshi data for at least one move of 2¢ or more. Missing confirmation cannot qualify.
- Only the 68 candidate picks have a last pregame price and, where available, a minimum same-team buy in the next three minutes. Both fields are withheld from selection and read only for the execution check.
