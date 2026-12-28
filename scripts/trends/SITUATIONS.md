# Men's college basketball, NFL and NHL trend review

Games through December 27, 2026 · One unit risked per priced bet · Seasons labeled by start year

**Keep college trends out of the bot.** The existing NBA rules lost in all nine college seasons. The strongest new result was a group of three NHL moneyline rules against teams playing on consecutive days. The NFL rest-disadvantage claim reproduced exactly through 2025. All promising results warrant paper tracking before any deployment.

[Review workbook](../../data/trends/situations/Trend%20review.xlsx) · [Results by season and variant](../../data/trends/situations/summary.csv) · [Simulated tickets](../../data/trends/situations/tickets.csv) · [Search through 2023](../../data/trends/situations/screen.csv) · [Exchange comparison](../../data/trends/situations/exchange.csv)

## Men's college basketball

The archive contains 49,874 completed games for team histories, including 43,126 with matched spreads and side prices. [Coverage by season](../../data/trends/situations/coverage.csv) includes 2,057 priced games in partial 2026–27. The prior price-movement study used a different sample, timing and market. No price-move returns enter these figures.

| Strategy | Seasons | W–L–P | Profit | ROI |
|---|---|---:|---:|---:|
| Ten unchanged NBA rules | 2018–26 | 6,701–6,772–164 | −675.62u | −4.95% |
| Same rules | 2024–26 | 1,989–2,075–17 | −267.20u | −6.55% |
| Same rules | 2026 only | 262–294–0 | −55.06u | −9.90% |
| Three college ATS finalists | 2024–26 | 271–293–3 | −46.45u | −8.19% |
| Three college ML finalists | 2024–26 | 517–163–0 | −18.80u | −2.77% |

Nine NBA rules triggered and all nine lost individually. The 230+ total rule never triggered. The ten-rule combination lost 680.18u even at uniform −110. I ran the [original votes and tie-breaker](../../signals/nba_trends.py) unchanged and independently replayed the tracker's game histories. Both paths selected the same 13,637 sides.

**One college moneyline rule deserves a closer look.** At a neutral site, take a team coming off a win against an opponent whose pregame win rate is at most 40%. Both teams need four prior games. The later sample went 98–41 for +3.68u, or +2.65% ROI. Results by season were +5.75u, −3.25u and +1.18u. Removing the three biggest wins turned the profit into −2.22u. This was the only profitable college finalist among six tested on later seasons.

## Checking the six claims

Raw results count the named team before removing conflicts or missing prices. The final columns reflect the actual side tested at its own price. ATS means against the spread and ML means outright. Ties and pushes return the stake.

| Claim and start season | Quoted | Raw result | Priced side | W–L–P | Net | ROI |
|---|---:|---:|---|---:|---:|---:|
| Prescott vs winning team outside division, 2016 | 6–21 | 15–31 | Opponent ATS | 31–15–0 | +13.52u | +29.4% |
| Road again on short rest after road MNF, 2011 | 2–22 | 15–23 | Opponent ML | 23–15–0 | +0.34u | +0.9% |
| Less rest, ≤1 win in four vs >.600, 2022 | 5–34 | 7–43 | Opponent ML | 43–7–0 | +6.84u | +13.7% |
| Lost by 17+ as more than a 3-point favorite, 2009 | 21–9–1 | 50–33–2 | Team ATS | 49–33–2 | +12.24u | +14.6% |
| Facing 28+ last game and strong pass defense, 2022 | 26–7–2 | 60–52–2 | Team ATS | 56–48–2 | +3.95u | +3.7% |
| NHL high-scoring team after loss, 2026–27 | 34–7 | 54–49 | Team ML | 49–44–0 | −9.55u | −10.3% |

- **Rest disadvantage** matched 5–34 through the 2025 regular season. The affected teams went 2–9 in 2026. Opponents earned +5.89u through 2025 and +0.95u this season. A tie counts as half a win for standings and zero wins in the four-game count. The opponent must be strictly above .600 before kickoff.
- **Prescott** started for Dallas against an opponent above .500 before kickoff. Dallas went 17–28–1 straight up. Opponents went 11–3 ATS for +6.90u since 2024, including 5–0 for +4.50u in 2026. Playoff inclusion changed Dallas's full ATS record to 15–37. The original post's cutoff and other filters are unknown.
- **Road MNF** requires two true road games, a previous Monday kickoff at 6 p.m. Eastern or later and fewer than seven days between games. Opponents lost 0.42u after a 5% cut to winning payouts. Treating every Monday game and designated away team alike gave the subject 17–24.
- **Favorite rebound** uses the previous handicap strictly below −3 and the next scheduled week, excluding byes. One win lacked a payout price. Since 2024 the priced result was 12–3–1 for +7.75u. Including −3 favorites gave 81–55–2 for +20.38u over the full period.
- **Pass defense** uses opponent season-to-date EPA allowed per non-spike dropback at or below −0.10 and 28+ scored in its last game. Both sides qualified in four games, so those games were skipped. Net varied from −2.79u at −0.05 to +8.43u at −0.15. Assigning the defensive condition to the bet team instead lost 7.74u. The −0.10 version earned just +0.19u since 2024.
- **NHL offense** uses at least 3.5 goals per game over at least five previous games this season. Five games qualified on both sides. Raising the threshold to 4.0 produced 14–10 for +0.71u this season. The 3.5 version went 608–514 for −74.09u since 2018. The original definition and publication date are unknown.

## New rules chosen on earlier games

I screened 6,162 rule and market combinations, including overlapping choices. Training ended in 2021 and validation covered 2022–23. The table uses only 2024 through partial 2026. These later results are retrospective. Prior work and the submitted claims may already reflect those seasons.

| Three-rule group | W–L–P | Profit | ROI | 95% weekly ROI interval | Profit after 5% payout cut |
|---|---:|---:|---:|---:|---:|
| NHL ML | 166–104–0 | +13.51u | +5.0% | −5.3% to +15.1% | +7.64u |
| NFL ATS | 59–49–2 | +4.46u | +4.1% | −14.8% to +22.0% | +1.78u |
| NFL ML | 97–49–1 | −1.31u | −0.9% | −15.2% to +13.8% | −3.69u |
| College ATS | 271–293–3 | −46.45u | −8.2% | −16.6% to +0.0% | −58.78u |
| College ML | 517–163–0 | −18.80u | −2.8% | −7.4% to +2.0% | −26.01u |

The most consistent new group earned +3.76u, +2.27u and +7.48u across the three NHL seasons. Each rule faces an opponent that played yesterday. Individual profits overlap.

| Take this NHL team on the moneyline | Later record | Net |
|---|---:|---:|
| Won at least three of four and averages at least 3.5 goals | 48–21 | +4.78u |
| Favorite that won at most one of four | 102–59 | +5.53u |
| Road team that won at most one of four | 52–53 | +4.24u |

One additional NFL rule took the home team ATS after a loss of at least 14 points against an opponent coming off two losses. It went 19–14 for +3.18u across the later seasons. That falls to +0.24u without its three largest wins.

**Exchange replay.** I matched the sportsbook selections to the project's 2025–26 T−60 snapshots, through Dec 24 for NFL and Dec 22 for NHL. The NHL group went 109–68 for +11.35u after modeled fees and one cent of slippage, or +8.04u at two cents. The 110 games without an existing bot selection earned +4.45u. The NFL rest-disadvantage fade earned +2.18u on 16 eligible exchange bets. The new NFL ML group lost 10.95u on 82. The earlier replay requires a signal over 2¢ and decimal odds of at least 1.20 after costs. This reprices historical selections. A sportsbook favorite at closing could differ at T−60, and actual fill size is unknown.

## Method and data

- [hoopR schedules and team boxes](https://github.com/sportsdataverse/hoopR-mbb-data) provide scores, venues and turnovers. [Action Network's full-game archive](https://api.actionnetwork.com/web/v2/scoreboard/ncaab?bookIds=15,30&date=20250201) provides the box score's latest odds. The archive does not verify an exact pre-tip closing timestamp or an executable price. Team IDs were linked using repeated unique date and score matches, requiring at least four matches and over 90% agreement. Each priced game also required both IDs, date and both final scores in the same order, symmetric spreads and plausible prices. Ambiguous same-day games and zero-score forfeits were excluded. Unpriced scores still contribute to form.
- [nflverse schedules](https://github.com/nflverse/nfldata/blob/master/data/games.csv) and [play-by-play](https://github.com/nflverse/nflverse-data/releases/tag/pbp) supplement the local EPA history. Main NFL tests are regular season. NHL regular-season prices come from the project archive through Dec 18, then Action Network. I checked the added scores against the prior local games and the [NHL scoreboard](https://api-web.nhle.com/v1/score/2026-12-26). Form resets each season and excludes the current game.
- New rules pair two or three conditions about recent performance, the opponent and game context. Both teams need four prior games. Training starts in 2014 for NFL and 2018 for the other sports. Minimum training and validation counts are 60 and 15 for NFL, 100 and 40 for NHL, 200 and 80 for college. The search caps decimal odds at 4.0 and requires both implied ML probabilities to sum to 100–120% for ML bets. Each stage must profit with winning payouts reduced by 5%. Rank by the weaker stage's stressed profit divided by the square root of summed squared returns. Take the top three per market, skipping overlap of 40% or more of the smaller early game set. A rule backing both sides abstains. Majority vote selects one side per game, skipping ties.
- Intervals resample active Thursday–Wednesday weeks 3,000 times. They are descriptive and unadjusted for selection or multiple comparisons. Very small or one-sided samples can give misleading intervals. Every new individual finalist's later interval includes zero. Results from different rows share games and should never be added.

## Reproduce

From the repository root, retain the project's NFL and NHL history and matched parquet files in data/trends. The first command caches public inputs in a separate folder and skips existing files. The remaining commands run offline.

~~~powershell
python -m scripts.trends.situation_data
python -m scripts.trends.situations
python -m scripts.trends.situation_report
python -m unittest scripts.test_situations scripts.test_trends scripts.test_nba_paper
~~~
