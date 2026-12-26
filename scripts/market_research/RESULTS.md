# Market movement and bid research · December 26, 2026

**No new market signal beat the existing bot. Better execution might.** Resting a no-fee bid at the signal price and crossing only near the start improved entry value by 2 to 3 points of ROI on every strategy tested. This is a replay from trade prints. Nothing was deployed and no bot file was changed.

## Signals

48 fixed tests on 1,896 NBA, 507 NFL and 1,988 NHL games (`signals_test.py`), judged on results and on the price five minutes before the start.

- Following price moves, dollar share, volume or both exchanges did not predict results after costs. Later prices moved by about 0.1¢ or less for these rules, against a crossing cost near 2.2¢.
- When Kalshi was 2¢+ away, Polymarket moved toward it by 0.4¢ to 1.0¢. That is real for NFL after correction and still smaller than the cost. NHL went 71–37 at T−60 and 74–71 at T−20, so treat the first as noise. No timed NBA Kalshi history is on file.
- A walk-forward model using move, exchange gap, flow and opener was worse than the market price in five of six sport and time tests, and not significantly better in the sixth.
- NHL prices 3¢+ from the sportsbook opener kept going (+4.4¢ edge, survived correction). In the untouched 2023 and 2024 seasons the edge was +0.9¢ (z 0.7). On games the bot passed it returned +0.2%. Do not add it.

## Bids

Polymarket's current fee schedule is taker-only. The bot replay pays signal + 1¢ + fee. The bid plan rests at the signal price (rounded down to a cent) from one minute after the signal. A fill requires a later taker sale **strictly below** the bid. If unfilled, it crosses at T−10 only if the price is within 1¢ of the signal. This was the only bid-then-cross setting tried.

See `data/market_research/bid_compare.csv`. "Mark" values each entry at the last pregame price, which removes most win/loss luck.

| Picks | Cross now | Bid, then cross | Equal-risk gain | Mark gain, 95% range |
|---|---|---|---:|---:|
| NBA bot | 191–143, +79.7u, 14.4% | 181–135, +86.0u, 16.5% | +11.8u | 1.9 to 2.8 pts |
| NFL bot | 45–23, +15.3u, 15.1% | 44–21, +21.1u, 21.5% | +6.5u | 2.7 to 3.6 pts |
| NHL bot | 357–235, +37.1u, 4.3% | 336–216, +59.8u, 7.5% | +27.2u | 2.0 to 2.6 pts |
| NFL trend extras | 72–52, +28.3u, 22.8% | 65–47, +27.0u, 24.1% | +1.5u | 2.1 to 3.3 pts |

- Bids at the signal price filled about 60% of the time in NBA and NHL and 79% for the NFL bot. Bids 2¢ lower filled 2% to 7% of the time.
- Every plan still has a **negative mark**. No strategy here beats the final pregame price after costs, so bot profits rest on results rather than closing-line value.
- With no opinion at all, NHL bids at the signal price made about +1% and NFL lost 3%. Bidding lowers cost. It does not create an edge.

## Trends at better prices

`max_price.py` regrades the annual walk-forward picks. ATS uses a flat 50¢ with no fee and assumes every bid fills. ML uses the closing no-vig price.

| Search | Record | Booked | At the fair price |
|---|---:|---:|---:|
| NBA original ATS | 727–668 | −6.6u | +59.0u, edge +2.1¢ ± 2.6 |
| NBA expanded ATS | 515–543 | −74.9u | −28.0u |
| NFL ATS | 204–202 | −15.9u | +2.0u |
| NBA ML | 718–675 | −34.4u | +24.2u |
| NFL ML | 209–179 | −14.7u | +1.2u |
| NHL ML | 762–646 | −106.1u | −48.7u |

`max_price.csv` lists a maximum no-fee bid per rule after shrinking archive win rates toward the later-season average (3% margin). NBA rules land at 50¢ to 53¢ and NFL at 49¢ to 51¢, for the spread the rule was graded on. The 3-point spread between rules is an assumption.

## Break-even bid prices

`python -m scripts.market_research.break_even` writes `break_even.csv` and prints the overlap with the bot. Cents are relative to the signal price, all-in, so a taker must subtract the fee (about 1.2¢ near 50¢). The suggested cap shrinks the observed edge toward zero (3¢ prior sd, an assumption) and takes the lower of all picks and picks a bid would have filled.

| Picks | Archive break-even | Suggested cap |
|---|---:|---:|
| NBA bot | +7.9¢ | +3.4¢ |
| NFL bot | +10.1¢ | +1.5¢ |
| NHL bot | +4.6¢ | +2.1¢ |
| NFL trend extras | +11.3¢ | +1.6¢ |
| NHL trends | +4.8¢ | +2.8¢ |

## Limits

- Replays cannot see queue position, order size, or the book. Requiring a trade through the bid is conservative on queue but a real order could change what others do.
- The T−10 cross assumes last trade + 1¢.
- Spread-market fills were not tested. No local history of spread prints exists.
- 2025 and 2026 have been inspected many times. Only new games are independent.
