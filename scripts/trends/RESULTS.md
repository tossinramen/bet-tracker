# Can situational trends improve Bet Tracker?

**Keep the current signals. Track the NFL add-on separately on new games.** NFL was the only league where adding rules learned from older sportsbook games improved both total profit and return per unit in each exchange season. The 2026 improvement is small at equal risk, sensitive to three wins and statistically uncertain. NHL and NBA had lower combined returns over the two seasons.

These are paper replays of the code's moneyline decisions. No order was placed. The comparison excludes props, Discord members' bets and any live results unavailable locally. The workbook is [Trend research.xlsx](../../data/trends/Trend%20research.xlsx).

## What happened on the same markets

Each cell shows profit / stake in units, then ROI. The last column rescales the combination to the bot's total stake. This arithmetic comparison leaves the timing and volatility of the bets unchanged in relative terms.

| 2026 season to date | Matched games | Current bot | Bot plus historical trends | Equal-stake difference |
|---|---:|---:|---:|---:|
| NFL through Dec 24 | 223 | +6.49 / 53 (12.2%) | +16.13 / 106 (15.2%) | +1.58 |
| NHL through Dec 22 | 592 | +16.80 / 197 (8.5%) | +23.04 / 263 (8.8%) | +0.46 |
| NBA through Dec 22, exploratory | 437 | +46.77 / 155 (30.2%) | +19.09 / 262 (7.3%) | −35.48 |

| 2025 and partial 2026 seasons | Current bot | Bot plus historical trends | Equal-stake difference |
|---|---:|---:|---:|
| NFL | +15.26 / 101 (15.1%) | +43.58 / 225 (19.4%) | +4.30 |
| NHL | +37.07 / 856 (4.3%) | +27.41 / 1,073 (2.6%) | −15.20 |
| NBA | +79.68 / 555 (14.4%) | +62.90 / 878 (7.2%) | −39.92 |

The 2026 unadjusted 95% intervals for the **raw profit difference** were −7.32 to +27.54 units for NFL, −4.09 to +16.74 for NHL and −52.71 to −8.22 for NBA. For the pooled NFL comparison the unadjusted interval just excluded zero (+0.29 to +59.32). That comparison required 124 more units of turnover. The advantage did not survive the multiple-comparison checks.

### NFL candidate for a forward test

At 60 minutes before kickoff retain any bot pick. If it passes, give each of the nine historical rules one vote. Skip a tie. Simulate one unit on the side with more votes if eligible. Each game gets at most one pick. [The exact nine rules](../../data/trends/nfl_transfer.json) are in the workbook's Rules sheet too. For example, one rule selects a road team in weeks 1–6 when the opponent lost its last game and averaged at least 240 passing yards entering the matchup.

The **124 extra picks** went 72–52, +28.32 units. By season they added +18.68 and +9.64. Repricing them five minutes before kickoff gave +28.02 combined. Paying an extra cent at the original cutoff gave +24.44. The average five-minute trade was 2.09¢ below the modeled initial cost, so the price movement gives little support to the result. The three largest 2026 wins turn +9.64 into −2.58 if omitted. Maximum end-of-day drawdown for the combined NFL approach rose to 8.92 units, compared with 4.96 for the bot across both seasons.

Before reconsidering live use, freeze the rules and log new qualifying games, actual asks, available size, fees, passes and results. Keep a separate ledger for the extra picks. The bot has already been studied on these market histories, so even the later-season replay is retrospective.

## What the posts left uncertain

I used the start year as season year, pregame records, same-season histories, an NFL tie as half a win and actual side-specific prices. Each qualifying bet risks 1 unit. The original dates, exact sportsbook lines, exclusions and definitions are unavailable. None of the eight quoted records reproduced exactly.

| Filter | Quoted | Local record | Profit |
|---|---:|---:|---:|
| NFL from 2022, opponent scored 28+, own pass defense ≤ −0.10 EPA | 26–7–2 ATS | 49–50–4 | −5.51 |
| Same, assigning the defense to the opponent | | 65–54–2 | +6.13 |
| NFL from 2023, allowed 28+, outside division vs winning team | 23–9–1 ATS | 91–96–1 | −13.04 |
| Packers under LaFleur from 2018, road division vs .500 or better | 17–7–1 ATS | 6–4–1 | +1.82 |
| NFL from 2023, winning record, 3+ giveaways, superior passing EPA | 24–9–1 ATS | 37–24–2 | +9.00 |
| NFL from 2023, winning record, scored <14, 240+ passing yards per game | 40–7 ML | 24–16 | −0.17 |
| NHL from 2021, road team won exactly one of four vs 4+ goals per game | 5–32 ML | 11–46 | −29.27 |
| NHL from 2023, road after home loss vs <2.7 goals allowed per game | 6–28 ML | 49–83 | −15.16 |
| NHL 2026 road underdog on consecutive days | 5–30 ML | 21–54 | −24.27 |

The three NHL examples recommend backing the **opponent**. At that side's price those returns were +12.35, **−2.51 despite winning 83 of 132**, and +9.39 units. NHL sportsbook odds end Dec 18. All LaFleur road division games combined produced 24 opportunities in the sample before the record filter. The Claims sheet also tests defensive EPA cutoffs of −0.05 and zero, both interpretations, plus season splits.

## Search and safeguards

- The scan considered one to four conditions among 78–92 flags per market. It covered 1,297,840 distinct training selections counted separately across seven market searches. The same games can occur in many rules. The search is bounded by the [condition list](conditions.py) and sample floors. Team and coach names were reserved for the specific Packers check.
- NFL sportsbook discovery used 2014–21, validation 2022–24. NHL used 2018–22 and NBA 2019–22, both validating on 2023–24. The test began in 2025. Minimum discovery counts were 100 NFL and 200 NHL or NBA. I ranked profitable rules by stressed profit divided by the square root of summed squared stressed returns, rounded to thousandths for screening. Of the first 5,000, qualifying rules needed positive stressed validation profit and at least 30% of the discovery count floor. A basket retained up to ten with less than 40% pairwise overlap relative to the smaller training sample.
- Held-out sportsbook baskets earned **+16.00u on 183 NFL spread bets** (102–77–4), +17.04u on 168 NFL moneylines, −11.45u on 373 NHL moneylines and −16.74u on 481 NBA moneylines. The NFL spread leader opposed a nondivision opponent that just won by 14+ and allowed ≤ −0.10 passing EPA per dropback. It went 16–6 for +8.61u. That small sample warrants caution. The sportsbook stress test reduces winning profits by 5%.
- The historical add-on transfers moneyline rules only. It discards rules requiring current sportsbook spreads or totals and uses the exchange snapshot for favorite status. Historical prices determine sportsbook underdogs using relative implied probability. Prior-game covers are known before kickoff. Both-side matches cancel within a rule. Votes break conflicts between rules.
- A separate search trained directly on the 2025 exchange markets with floors of 35 NFL and 100 NHL or NBA. Its ten-rule baskets earned +76.60, +171.62 and +149.59 units in training, then **−4.45, −18.02 and +1.14** in 2026. Adding that NBA basket to the bot increased profit to +49.19 but reduced ROI to 16.3% on 301 units. This illustrates why large backtest profits alone are weak evidence.
- Pricing uses the existing replay formula. Entry is the signal plus 1¢ with cost per share equal to price plus 0.05 × price × (1 − price). Stress adds a second cent. Trend entries require signal above 2¢ and at least 1.20 decimal after fees. The bot retains its own decisions and sizing. NFL and NHL use T−60, NBA T−20. NHL can still use a T−20 bot pick if unbet. An earlier trend can therefore replace a later NHL pick. Exact fills and historical ask size are unknown.
- I resampled 40,000 paired Thursday–Wednesday weeks including empty betting weeks within the matched slates. 2026 has only 17 NFL, 12 NHL and 10 NBA weeks. The screen requires positive net and stressed net plus higher profit and ROI with positive one-sided lower bounds after Bonferroni correction over five alternatives × three sports × two endpoints. No candidate passed. The correction covers these portfolio comparisons. It cannot remove bias from unreported tweet searches, previously tuned bot rules or repeated inspection.

## Data coverage

- NFL includes 3,520 games including playoffs. I matched 2,320 scores in lolmodel, used 2,450 local play-by-play games and added 2014–17 play-by-play, [nflverse schedules and odds](https://nflreadr.nflverse.com/articles/dictionary_schedules.html) and [weekly team stats](https://nflreadr.nflverse.com/articles/dictionary_team_stats.html). EPA uses summed play EPA divided by pass/run dropbacks excluding spikes, including sacks and scrambles. The last two games lack local plays and neither affects a subsequent game. Gross passing yards and interceptions plus lost fumbles come from weekly stats. All 507 local decisive exchange markets matched.
- NHL uses 10,347 local regular-season games plus 34 [NHL daily score](https://api-web.nhle.com/v1/score/2026-12-19) results. It uses final scores including shootouts and actual calendar gaps. Of 1,985 paired venue snapshots, 1,902 matched regular-season games.
- NBA uses 8,741 local regular-season team-log matchups, with 8,643 verified pairs of sportsbook prices. I retained the Eastern-date slug for five duplicate markets. Of 1,890 remaining T−20 snapshots, 1,663 matched. All moves large enough for the bot had pre-cutoff buy dollars. The NBA trend scan omits buy-share filters due to partial coverage on smaller moves. Neutral sites use designated home and road teams.
- Prices, market coverage and as-revised game logs can differ from what was available live. Missing odds do not generate bets. [Handoff and reproduction steps](HANDOFF.md) describe the local input folders and outputs.

