# MMA and college basketball moneylines

## What was tested

All results are simulated. Each row represents a rule applied to the sport being studied. The NBA, NFL and NHL labels describe the source of the rule.

| Market | Earlier sample | Later sample | Clock |
| --- | --- | --- | --- |
| UFC-tagged MMA | 306 fights through June 2026 | 327 fights from July 2026 | Earliest listed start on the card's Eastern date |
| Men's college basketball | 2,541 games in Nov–Dec 2025 | 2,724 games in Nov–Dec 2026 | Listed tip |
| Women's college basketball | 2,310 games in Nov–Dec 2025 | 2,551 games in Nov–Dec 2026 | Listed tip |

The basketball windows both run from November 1 through December 24. They cover early-season games and exclude March Madness. The MMA data span November 15, 2025 through December 12, 2026. Some cards list a common start for every bout. Using the earliest scheduled time for the whole date keeps later fights on the same clock, though it can put a signal hours before the actual fight.

## Results

**Men's college basketball merits paper tracking, especially the 60-minute check on both venues.** The strongest evidence comes from applying the existing NHL rule unchanged. Its two checks combined earned +32.87u in the earlier period and +17.01u in the later one. The later 95% ROI interval was −7.1% to +33.7%. Only 26 of the later 112 signals had a same-side buy inside the cap within three minutes. Those 26 returned +4.03u at modeled prices.

| Market and rule | Earlier net | Later W–L | Later net | Later net at +2¢ | Later net without top 3 wins |
| --- | ---: | ---: | ---: | ---: | ---: |
| Men's, NHL | +32.87u | 66–46 | +17.01u | +13.81u | +4.31u |
| Men's, earlier leader | +17.14u | 50–43 | +14.00u | +10.80u | −1.56u |
| Men's, NBA | −6.83u | 34–36 | −9.61u | −11.43u | −22.31u |
| Men's, NFL | +2.51u | 22–16 | +5.45u | +4.19u | −6.99u |
| UFC, NBA | +1.05u | 28–19 | +2.27u | +0.98u | −8.14u |
| UFC, NFL | −6.44u | 21–14 | −1.87u | −2.71u | −11.23u |
| UFC, NHL | +3.20u | 63–35 | −20.35u | −21.92u | −27.03u |
| UFC, earlier leader | +13.95u | 17–13 | −0.56u | −1.29u | −7.47u |
| Women's, NBA | +1.12u | 8–8 | −4.60u | −4.95u | −9.12u |
| Women's, NFL | +0.21u | 5–6 | −5.57u | −5.78u | −9.23u |
| Women's, NHL | +0.12u | 17–7 | −2.52u | −2.94u | −6.12u |

The men's earlier leader used a 4¢ move at 60 minutes, weighted sizing and no additional activity filter. Its later signals used prices with a median age of 21 minutes. Only 12 of 93 had a qualifying buy within three minutes, and that subset lost 3.78u. The UFC earlier leader used a 3¢ move at 30 minutes, extreme buy shares and the activity filter. It failed to hold up. No women's grid variant qualified. Only 82 of the 2,551 later women's games had enough history to evaluate the NBA rule.

### Where the men's two-venue returns came from

| Check | Nov–Dec 2025 | Nov–Dec 2026 | Later net at +2¢ | Later net without top 3 wins |
| --- | ---: | ---: | ---: | ---: |
| 60 minutes | 36–32, +30.91u | 18–9, +24.75u | +22.94u | +12.04u |
| 20 minutes, only if no earlier pick | 123–35, +1.96u | 48–37, −7.74u | −9.13u | −15.38u |

The timing split is exploratory because it was examined after seeing both periods. The 60-minute rule requires both markets to move at least 3¢ toward the same team while that team attracts under 60% of Polymarket buy dollars. Each pick risks 2u. The 27 later picks had a median last-trade age of 17 minutes. Only 3 had a qualifying buy within three minutes. Extending the observation window to tip found 17 such picks, 13–4 for +22.23u. In 2025 there were 51 of 68, 28–23 for +28.26u. The longer window is a retrospective diagnostic. It cannot establish that resting orders would have filled. A useful next check is to record live asks and depth for the early rule on new games.

## Rules and selection

- **NBA** follows a move of at least 4¢ at the last completed minute 20 minutes before the start. It simulates 2u when the rising side has less than 40% of BUY dollars and 1u when it has at least 80%. Other shares are skipped.
- **NFL** uses the same tiers at 60 minutes with a 5¢ minimum move.
- **NHL** needs the same move direction on Polymarket and Kalshi. At 60 minutes it requires at least 3¢ on both venues and under 60% Polymarket buy share for 2u. If that fails, at 20 minutes it requires 2¢ on both and at least 60% buy share for 1u. Unmatched events cannot qualify.
- **Earlier leader** compares 144 combinations on the earlier sample only. The grid uses 120, 60, 30, 20, 10 or 5 minutes, thresholds of 2–5¢ and three sizing plans. Flat means 1u. Weighted means 2u below 60% buy share and 1u otherwise. Extremes means the NBA tiers. Each plan runs with and without a filter requiring at least $2,000 in buys and a trade within five minutes. The leader maximizes earlier net units with 2¢ slippage over at least 10 event dates and 30 picks (100 for men's basketball). No qualifying variant means no leader.

Each rule allows one pick per event. Quotes for the NBA, NFL and grid must offer at least 1.20 decimal odds after estimated fees at the 1¢ cap. At each cutoff the opening price averages the first ten trades. The NBA rule requires ten completed trading minutes and excludes trades exactly at the cutoff. Other rules require at least 15 trades and a most recent trade within six hours.

## Costs and checks

The model charges the signal price plus 1¢ and the [Polymarket sports fee](https://docs.polymarket.com/trading/fees) of `0.05 × price × (1 − price)` per share in both periods. A winning unit returns `1 / all-in cost − 1` profit. Losses cost the full stake. The stress test adds 2¢ instead of 1¢.

The observed subset requires a later BUY on the same side at or below the 1¢ cap within three minutes. This check happens after selection. It gives evidence that someone traded there, without establishing order-book depth or a fill for the bot. The three-largest-wins check removes the most profitable wins from each individual sample. The 95% ROI intervals resample whole event dates with picks 5,000 times. They do not account for testing multiple rules.

## Offline replay

From the project root, run `python -m scripts.backtest_college_mma --output data/college_mma/results`. The output includes a summary, the 144 earlier variants per sport, and individual picks. A game can appear under several rules. Adding the rows together would double count games.

The compressed JSON Lines fixture contains derived snapshots from [Polymarket market listings](https://docs.polymarket.com/api-reference/markets/list-markets), [Polymarket trades](https://data-api.polymarket.com/v2/trades) and [Kalshi trade histories](https://docs.kalshi.com/api-reference/historical/get-historical-trades). Only settled, decisive two-outcome moneylines with scheduled times were included. Duplicate same-day basketball matchups were excluded. Cross-venue matching required a unique same-date pair using fighter names or school names and team codes. Kalshi snapshots were collected only when the Polymarket side passed the corresponding NHL move and share filters.

Each record has the event slug, team order, winning index, Eastern date, scheduled reference time and available snapshots. Each snapshot stores the opening and latest prices for side zero, buy dollars by side, latest trade age, trade count, and the lowest subsequent three-minute BUY price by side. The final pre-start trade and subsequent BUY prices are used only for diagnostics. The separate NBA snapshot implements the completed-minute convention.
