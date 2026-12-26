# Bet Tracker overfitting audit · December 26, 2026

**Keep the new rules on paper.** None of six annual searches made money across the next-season tests. The NBA paper basket's +114.59u is a correct calculation on the archive, but much of that performance could arise simply from choosing winners after seeing results. The NFL exchange add-on is worth following separately. Its improvement at equal risk is small and uncertain. The audit did not change the bot.

[Excel audit](../../data/trends/Overfitting%20audit.xlsx) · [Detailed CSVs and rule selections](../../data/trends/Overfitting%20data.zip) · [Corrected NBA table](../../data/trends/overfit/nba_198.csv)

## How the search performed on later games

Each column gives the profit from picking rules using earlier seasons and then holding them fixed for that season. Season labels use the start year. Each sportsbook pick risks 1u and no game can contribute two bets to a strategy. Do not add profits across rows because methods share games.

| Search | 2023 | 2024 | 2025 | 2026 partial | W–L–P | Total u | ROI | 95% weekly range for ROI |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| NBA expanded ATS | −41.45 | +6.45 | −24.85 | −15.06 | 515–543–4 | −74.91 | −7.1% | −12.5% to −1.6% |
| NBA original ATS | +0.45 | +6.73 | −2.05 | −11.73 | 727–668–8 | −6.60 | −0.5% | −5.2% to +4.2% |
| NBA moneyline | −37.40 | −5.69 | +15.59 | −6.87 | 718–675–0 | −34.37 | −2.5% | −9.4% to +4.7% |
| NFL ATS | −4.58 | −16.13 | +5.64 | −0.87 | 204–202–13 | −15.95 | −3.8% | −11.8% to +4.1% |
| NFL moneyline | −22.79 | +0.61 | +8.43 | −0.96 | 209–179–1 | −14.71 | −3.8% | −14.0% to +6.6% |
| NHL moneyline | −18.32 | −54.27 | −23.70 | −9.77 | 762–646–0 | −106.06 | −7.5% | −11.7% to −3.3% |

The annual test measures the rule selection procedure. The current NBA ten were chosen later, including five handpicked expanded examples, two additions and three from the original search. They have **no independent post-selection sample on file**. Applying them to older seasons also reuses training games. The NFL and NHL paper rules differ from the annually refreshed baskets too.

## What luck alone produced in NBA spreads

The full replay re-ranked 1,550,952 expanded training selections in each of 200 simulations. It repeated the validation screens, diversity filter and voting. Game outcomes came from the two archived prices with the margin removed, with one draw per game and pushes held fixed. The original-outcome control recovered 796 legacy qualifiers and all ten original expanded finalists.

| Stage | Real ROI | Median simulated ROI | Profitable simulations |
|---|---:|---:|---:|
| Training 2019–22 | +10.5% | +13.6% | 200/200 |
| Validation 2023–25 | +17.6% | +19.3% | 200/200 |
| Following season 2026 | −12.1% | −5.4% | 64/200 |

Validation was part of selection. The high validation profits were achievable without predictive information. The ten winners of that earlier process went 57–67 for −15.06u on the following season.

**What about the later +114.59u?** There is no deterministic record of every manual choice. A separate experiment fixed the 3,514 expanded candidates qualifying through 2024 and ten original candidates. It simulated both recent seasons 5,000 times, repeated the 2025 gate and positive 2026 screen, then chose three original rules by combined net and seven expanded rules in descending profit with less than 40% overlap against prior picks. It used majority voting. This approximation earned +120.56u on real outcomes. The median simulated result was +105.47u and 16.7% reached the approximation's observed net. **28.2% reached +114.59u** as a descriptive benchmark. That last figure is not a formal probability that the handpicked basket is overfit.

**The 22–5 rule.** In the partial 2026 season it went 13–3. A single-rule simulation gave a one-sided probability of 0.0066 of a gain at least that large. Comparing with the best standardized gain among all 806 rules available going into that season raised this to 0.9138. The 806 comprise the ten originals and 796 expanded rules. Correlated rules share simulated games. This correction asks what stands out across that entire list. It cannot account for every prior analyst decision.

**Correction to the 203.** Nine prior validation results were effectively zero, with positive floating-point residues below 0.00000001u. Excluding these leaves 787 qualifiers, of which 198 earned a profit in 2026. Five rows drop from the original 203. None affected the paper bot or either preselected ten. The workbook identifies the nine and preserves the prior ranks. The historical tests keep the original list to reproduce the actual procedure.

## Sensitivity of the fixed paper rules

These two-season results reuse some or all of the selection history. The NHL replay applies both rules in both years, including the back-to-back rule originally advertised only for 2026. NFL extras include only games the exchange bot passed.

| Paper portfolio | Bets | 2025 u | 2026 u | Combined u | Worse prices | Remove five best wins | Remove best team | Remove best month |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| NBA spread | 547 | +89.14 | +25.45 | +114.59 | +98.81 | +109.59 | +98.66 | +87.63 |
| NFL spread | 183 | +5.64 | +10.36 | +16.00 | +11.35 | +10.93 | +6.84 | +8.46 |
| NFL exchange extras | 124 | +18.68 | +9.64 | +28.32 | +24.44 | +8.33 | +17.83 | +20.03 |
| NHL home moneyline | 287 | +1.00 | +10.59 | +11.59 | +6.11 | +7.05 | +4.61 | +4.40 |

Each stress changes one thing. Worse prices reduce sportsbook winning profits by 5% or add one cent to the modeled exchange entry. Removing a team excludes games on either side. The workbook also tests a 10% payout reduction, best season deletion and end-of-day drawdown.

- A half-point worse spread at the same odds reduced NBA to +103.59u and NFL to +6.43u. A full point left NBA at +91.59u and NFL at −1.42u. These regrade the original tickets without changing eligibility.
- Of 268 one-at-a-time cutoff variants, 94/100 NBA, 47/88 NFL spread, 52/69 NFL extras and 8/11 NHL variants were profitable. These checks share picks. Zero-pick variants count as nonprofitable. The defense rule earned +5.41u at 215, +10.71u at 217.5, +15.17u at 220, +12.95u at 222.5 and +10.24u at 225. The wider 225 group earned only +0.58u this season.
- Treating teams with equal rest as eligible for the NBA less-rest rule changed that rule from +11.81u to −38.45u. The two original hot-streak rules lost 7.43u and 8.22u this season.
- Any rules sharing at least 40% of the smaller game list were grouped transitively. Majority voting inside each group followed by one vote per group reduced NFL extras from nine rules to five votes and +24.64u. The other portfolios had no such pairs. The workbook reports opposite sides, correlation of selection and the net change when removing each rule.
- Across 5,000 joint simulations, no fixed NFL ATS or NHL rule stood out after comparing standardized gains with the maximum in its family. NFL included 960 eligible historical alternatives, NHL 56 nearby combinations. The latter cannot recover the unknown search behind social posts.

## Comparison with the existing bot

The exchange replay covers 2025 and partial 2026 with the existing timing and stake sizes. The comparison below adds historical moneyline rules, separate from the sportsbook paper portfolios. Only NFL has this exchange add-on in the local bot.

| Sport | Existing bot profit / units staked | With historical rules | Difference scaled to bot stake | 95% range for change in ROI |
|---|---:|---:|---:|---:|
| NBA | +79.68 / 555 | +62.90 / 878 | −39.92u | −12.9 to −1.6 pp |
| NFL | +15.26 / 101 | +43.58 / 225 | +4.30u | −12.8 to +21.7 pp |
| NHL | +37.07 / 856 | +27.41 / 1,073 | −15.20u | −3.9 to +0.5 pp |

In partial 2026, the equal-risk NFL improvement was +1.58u. Its three largest extra wins turned +9.64u into −2.58u when omitted. In a separate same-market test, grading bot sides at 1u on the same priced slate, the rolling NBA expanded spread, NFL spread and NHL moneyline strategies trailed by 55.60u, 3.53u and 79.13u at equal risk. No adjusted lower bound for improvement cleared zero.

- The original NBA and NHL bots remained profitable at all six nearby cutoffs per sport. NFL lost 3.62u when the required move was relaxed from five cents to four. The NBA archive did not support relaxing the move below four cents. Variable sizing had no clear advantage over flat staking in any league.
- The later trade on the selected side at five minutes before start was about 1.95¢, 2.33¢ and 2.19¢ below modeled all-in entry for NBA, NFL and NHL, respectively. The raw moves before costs averaged +0.14¢, −0.21¢ and approximately zero. Matched coverage was 333/334, 68/68 and 592/592. These are stake-weighted trade comparisons. Actual fills and sportsbook closing-line value are unavailable.
- The exchange simulation assumed win probabilities equal to the signal trade price. The NBA bot and NFL extras beat this narrow benchmark after adjusting across four comparisons. This excludes the original bot development search, so it cannot establish an independent advantage. Testing the original bot from scratch would require the full history of its design decisions.

## Audit design and limits

The audit checked paired opponents and recomputed 15 prior or average fields each for NBA and NFL and 11 for NHL. The archive contained 8,741 NBA games through Dec 23, 3,520 NFL through Dec 24 and 10,381 NHL through Dec 22. NHL book prices end Dec 18. NBA and NHL exchange samples end Dec 22. Older NBA ATS prices through 2024 use −110. The two latest seasons have 1,681 games with matching spreads and archived prices. The live T−20 or T−60 quote may differ.

The original searches use expanding training windows, up to four conditions and a 5% reduction in winning payout during selection. Training minimums are 100 NFL and 200 otherwise. Validation uses the preceding three seasons for NFL or two otherwise, with positive stressed net and at least 30% of the training minimum. Expanded NBA uses 120 training picks and two validation stages. It keeps at least three training seasons, so earlier tests shorten the first validation stage to one year or omit it. The last validation year always requires 25 picks and positive stressed profit. The original 2025 base selections and 2026 expanded selections were checked against the saved choices. See the [rolling forecast methodology](https://otexts.com/fpptr/tscv.html) and [research on backtesting multiple signals](https://www.nber.org/papers/w21329).

Intervals use 20,000 paired resamples of Thursday–Wednesday weeks within season, including no-pick weeks. Adjusted one-sided lower bounds divide 5% across 34 comparisons of alternative strategies and sizing. The six annual market tests use 20,000 simulations each and a six-way Bonferroni correction. The market simulations assume independent games with archived probabilities. They fix the observed pregame features, including lagged outcomes, instead of reconstructing synthetic team histories. They measure the effect of selection conditional on these inputs. Shared games are simulated jointly within each rule family. Weekly intervals allow within-week dependence but omit search uncertainty, longer correlations and any biases in the archives. Results remain retrospective.

## Next independent check

Freeze the current versions and track new paper picks, abstentions, supporting and opposing rules, signal-time executable quotes, available size and closing quotes. Keep the bot's baseline on the same games. Compare the next full season at equal stake with paired weekly intervals and predeclare all portfolio comparisons. Track the current partial season separately. Any rule revisions start a new evaluation period. The existing archive alone cannot settle whether these rules will profit in future.

