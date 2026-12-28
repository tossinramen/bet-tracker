# NFL paper rules and player research

December 28, 2026 · Games through December 27 · One unit risked per priced ticket

[Review workbook](../../data/trends/situations/players/Quarterbacks%20and%20goalies.xlsx) · [Original claims by game](../../data/trends/situations/players/claim_games.csv) · [Four standalone NFL strategies](../../data/trends/situations/players/paper_games.csv) · [Player tickets](../../data/trends/situations/players/tickets.csv)

## Why the earlier results differed

The [initial study](SITUATIONS.md) used regular seasons, included both favorites and underdogs, and interpreted Monday night as a kickoff at or after 6 p.m. Eastern. The quotes omitted the source query, book and publication date. Two narrower definitions recover the exact records. Because I looked for matches after seeing the numbers, these are plausible explanations, not independently confirmed definitions.

| Rule | What changed | Side in local paper vote | Historical record on priced bets | Net |
|---|---|---|---:|---:|
| Prescott since 2016 | Dallas 15–31 ATS in the original sample. Favorites went 6–17. Four playoff losses as favorites make it 6–21. | Winning nondivision opponent ATS when Dallas is favored with Prescott listed | 21–6 | +13.82u |
| Road Monday since 2011 | Road team 15–23 outright. Underdogs were 2–19, then 2–21 with playoffs. Counting the Dec 25, 2023 Raiders game at 1 p.m. makes it 2–22. | Home ML against an underdog playing a second true road game less than seven days after a road Monday | 22–2 | +8.05u |
| Rest disadvantage since 2022 | The team with less rest and at most one win in four went 5–34 through 2025 and 2–9 in 2026. | Opponent above .600 ML, regular season | 43–7 | +6.84u |
| Favorite rebound since 2009 | 50–33–2 ATS instead of 21–9–1. One win lacked a price. The first 31 were 13–18, ruling out a date cutoff alone with the same definitions. | Team ATS the next week after losing by at least 17 as a favorite of more than three, regular season | 49–33–2 | +12.24u |

The Monday rule is particularly sensitive to favorite status. On the same road Monday definition, betting against teams that were not underdogs lost 7.05u. The reconstructed Prescott rule had just three qualifying games since 2024. The rest-disadvantage rule also returned +4.54u on 100 priced bets in 2009–21, outside the stated window. Removing the three largest wins from that older sample turned the result into −0.26u.

Two claims remain outside the vote. For NFL opponents that scored 28+ in their last game, using pass EPA allowed ≤−0.10 produced 60–52–2 before conflicting selections. Defining elite at −0.05 versus −0.15 moved the bet's profit from −2.79u to +8.43u. For NHL offense, 3.5+ goals per game after five games gave 54–49 before conflicts this season. The original defensive and offensive thresholds are unknown. Neither 26–7–2 nor 34–7 was verified.

## Removed from the tracker, December 28

The Prescott, road Monday, Josh Allen and Linus Ullmark rules described below are no longer in the bot. The first two were fitted to match quoted records, and the players were chosen after seeing their later results. The rest disadvantage, favorite rebound, QB sacks, two-win and three NHL rest rules remain.

## Local paper tracker

**Follow-up implementation.** The paper tracker also uses the four player rules in the table below and the [three NHL rules against opponents playing on consecutive days](SITUATIONS.md). The replay figures in this section cover the initial four NFL rules only. The updated vote keeps a single selection per market and skips ties. NFL price moves retain priority. NHL trend cards can now select either team.

The new rules use at least four prior regular-season games for each team. New moneyline votes require a signal price of at least 25¢. NFL player votes use the scheduled starter's ID, previous game sacks and QB EPA over his last four starts with at least 80 dropbacks. Earlier starts can come from a previous team or season. A missing starter or incomplete history disables the affected vote. The NHL goalie rule needs Linus Ullmark marked confirmed for the exact team, date and matchup on [RotoWire](https://www.rotowire.com/hockey/nhl-lineups.php) when checked. Late changes can cause differences from historical starters.

Run `python -m scripts.trends.check_player_signals` with the research archives to verify the seven standalone selection sets against their 520 historical rule matches, including overlap. This check uses historical starters and prices. It cannot establish what was available before each game.

The four additions participate in the existing majority vote, one vote per rule with ties skipped. The spread is signed from the evaluated side. The tracker uses its current exchange spread for the Prescott favorite test, the exchange moneyline for Monday underdog status and the prior game's sportsbook spread for rebound eligibility. The moneyline price-move signal still has priority. No server deployment or order placement occurred.

| Saved 2025 and partial 2026 replay through Dec 24 | Original | With additions | Change |
|---|---:|---:|---:|
| NFL spreads at archived sportsbook prices | +16.00u on 183 | +23.12u on 188 | +7.12u |
| NFL trend moneylines at modeled exchange prices | +28.32u on 124 | +31.17u on 134 | +2.85u |

These are retrospective changes in the full vote. The standalone profits overlap. Exchange entries use historical T−60 snapshots with estimated fees and slippage. Historical sportsbook spreads may differ from the exchange handicap available then. The earlier extracts and the 2026 schedule can change, particularly starting QB listings.

## Quarterbacks and goalies

I used 3,390 NFL regular-season games since 2014 and 10,399 NHL regular-season games since 2018. The inputs included the local lolmodel play-by-play cache, player IDs and nhl_goalies.csv, the [nflverse archive](https://github.com/nflverse/nflverse-data/releases/tag/pbp), and [NHL box scores](https://api-web.nhle.com/v1/gamecenter/2026020567/boxscore) for the last 52 games. Results below use season start years 2024–26. Each team needed at least four earlier games that season.

| Side | Record | Net | 2024 | 2025 | 2026 | Net after removing best 3 |
|---|---:|---:|---:|---:|---:|---:|
| Team ATS whose QB took 4+ sacks in his previous start, facing a winning nondivision opponent | 36–24 | +9.07u | −1.53u | +8.57u | +2.03u | +6.07u |
| Team ML that won its last two, facing a QB with negative EPA per dropback over four starts | 65–21–1 | +8.67u | +3.35u | +0.69u | +4.62u | +4.26u |
| Josh Allen's team ML vs an opponent above .500 | 15–3 | +6.47u | +1.39u | +2.05u | +3.03u | +3.53u |
| Linus Ullmark's team ML vs an opponent that scored 5+ last game | 15–5 | +5.59u | +0.11u | +2.35u | +3.13u | +2.54u |

The first two were shortlisted using only older games. Allen and Ullmark stood out after looking through the larger results table, so their later returns carry extra selection bias. The two-win ML rule returned +5.89u on 47 eligible saved exchange quotes. Allen returned +4.32u on 13 and Ullmark +5.40u on 14. These are overlapping subsets of the same games.

The first identifiable QB dropback is a proxy for the starter. The schedule differed in 81 of 6,780 team-games, including 61 where the listed QB had no matched dropbacks. Restricting both sides to schedule agreement left +10.29u on 55 bets for the sacks rule and +8.27u on 81 for the two-win rule. NHL starters come from final box scores. Starter confirmation times are unknown. A real alert would require pregame confirmation. Player histories use only earlier starts across teams and seasons. Rates require 80 dropbacks or shots over four starts. Team stats reset each season.

## How much could be luck?

The [screen](../../data/trends/situations/players/screen.csv) kept 2,346 player, market and direction combinations with enough early tickets. I required positive profit after a 5% cut to winning payouts in both training through 2021 and validation in 2022–23. Odds were capped at 4.0 decimal. Named players needed 20 starts through 2021 and at least 12 training and five validation tickets. Player-stat rules needed 60 and 16 for NFL or 100 and 35 for NHL. The weaker period's stressed return divided by root sum of squared returns determined rank. Up to three choices per group survived a 40% early game overlap limit.

Of [287 survivors](../../data/trends/situations/players/all_validated.csv), 265 triggered later and 95 earned a profit. The [shortlist](../../data/trends/situations/players/finalists.csv) had 17 rules. Reselecting before each season and combining votes within each group lost money in all six groups over 2024–26. The [annual results](../../data/trends/situations/players/walk.csv) show the individual years.

For each strategy I simulated 20,000 sets of independent game outcomes using the two sides' normalized implied probabilities, fixed actual payouts and observed pushes. The one-sided p-value estimates how often that model reaches at least the observed profit. It does not give the probability the rule is real. I also resampled active weeks 3,000 times for ROI intervals. Holm correction across the 17 shortlisted tests, and separately across all 287 survivors, left no player result significant at 5%. The six original claims also missed that threshold after correction. The two reconstructed filters are exploratory and outside that six-test correction. No historical test can fully account for undisclosed searches behind the quoted trends.

## Reproduce locally

Keep the original trend research caches and adjacent lolmodel data. The first command fills any missing NHL box scores. The rest run offline.

~~~powershell
python -m scripts.trends.player_data
python -m scripts.trends.player_review
python -m scripts.trends.check_nfl_review
python -m scripts.trends.player_report
python -m unittest scripts.test_player_review scripts.test_trend_signals scripts.test_nfl_signals
~~~
