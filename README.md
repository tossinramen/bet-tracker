# Bet Tracker

A Discord bot for tracking, settling, and comparing sports bets within a Discord server. Supports American and decimal odds, posting/editing/deleting bets with ease, a full stats profile per user, server-wide leaderboards and P/L charts, and a tail system that DMs you other bettors' picks as they post them.

**Bet Tracker has passed 10,000 users.** Contact me on Discord or by email for an invite link, or host it yourself using the code.

<img width="430" alt="Discord notice: Bet Tracker has reached 10,000 users" src="assets/Screenshot_354.jpg" />

Examples of usage:

<img width="364" height="511" alt="image" src="https://github.com/user-attachments/assets/624d9660-f36e-45fa-8d50-4a5988483d0c" />
<img width="425" height="800" alt="image" src="https://github.com/user-attachments/assets/1ad5401d-8562-46b5-8a86-a3f24bb1314d" />

---

## Features

- Post bets with `/bet`, settle them with reactions or interactive buttons, cash out early, edit or delete
- Profiles, bet history, leaderboards (all-time, weekly, monthly), server stats
- Cumulative P/L charts for the whole server or one bettor, with 1D / 7D / 1M / 6M / 1Y / ALL ranges
- `/tail` a bettor to get their picks by DM, optionally for one sport only; the DM is marked with the result when the bet settles
- Approved bots can post bets too, by mentioning Bet Tracker with `bet <sport> | <pick> | <units>u | <odds>`

---

## Setup

### Requirements

- Python 3.11+
- Packages in `requirements.txt` (`discord.py`, `python-dotenv`, `aiohttp`, `requests`, `websockets`, `eth-abi`, `matplotlib`, `cryptography`, `anthropic`)

```bash
pip install -r requirements.txt
```

### Discord Developer Portal

Under **Bot → Privileged Gateway Intents**, turn on:

- **Server Members Intent**
- **Message Content Intent** (needed for bets posted by other bots)

Without them Discord refuses the bot's login. Apps with 10,000+ users need Discord's approval for privileged intents.



### Running the Bot

```bash
python main.py
```

On startup the bot syncs all slash commands to Discord automatically. To keep it running on a server, run it as a service (for example with `systemd`).

### Project Layout

```
main.py              the bot
bet_store.py         loads and saves data/bets.json
signals/             NBA, NHL, NFL and men's NCAAB alerts, market data and grading
translator/          optional add-on module
assets/              images (avatars, README screenshots)
data/                live data the bot writes (bets, settings), created automatically
scripts/             tests and the offline NFL replay
requirements.txt
```

`data/`, `.env`, backups and keys are excluded from git.

### Alerts and pick notifications

Set `NFL_PICKS_CHANNEL_ID` to a Discord channel ID in `.env` and restart the bot to opt in. The old names `NFL_PAPER_CHANNEL_ID` and `NCAAB_PAPER_CHANNEL_ID` still work if the new ones are unset. Leave it unset or zero to keep NFL alerts off. NBA and NHL settings are independent. Deploy the entire `signals/` directory with `main.py`.

Set `NCAAB_PICKS_CHANNEL_ID` to enable men's college basketball alerts. The bot checks once at 60 minutes before tip for moves of at least 3¢ in the same direction on Polymarket and Kalshi, with less than 60% of Polymarket buy dollars on the rising team. It retries the live ask for up to three minutes, caps the price at 1¢ above the signal, and tracks 2 units per qualifying game in `data/ncaab_alerts.json`. There is no 20-minute fallback. See the [research and execution limits](scripts/college_mma.md).

The same channel gets two 1u moneyline trends an hour before tip, tracked in `data/ncaab_trend_alerts.json`: a home team off a win by 3 or less, or a neutral-site team off any win, in both cases against an opponent that has won at most 40% of its games. Neither beat luck in testing. Scores and neutral sites come from the public sportsdataverse schedule file, which is rebuilt every morning.

Set `BET_SIGNAL_MENTION_USER_ID` to one Discord user ID to ping that user on every new positive-unit strategy pick in the NBA, NHL, NFL and NCAAB alert channels. This includes NBA props, which post in their own channel. Passes and grading replies stay silent. Leave it unset to disable mentions.

For NFL games the bot checks Polymarket moneylines an hour before kickoff. The [original signal](scripts/nfl_research.md) has first priority. If it passes and a valid snapshot exists, eleven historical rules vote on a 1u pick. Ties pass. A qualifying original signal retains its quote window even if its ask is too high. The bot posts at most one NFL moneyline pick per game and grades at the saved ask in `data/nfl_alerts.json`. Replies include the combined record and a trend-only breakdown.

The NFL and NHL trend trackers check at T−60 and NBA checks at T−20. They use the main Polymarket line and its live ask. Kalshi supplies the price if Polymarket is unavailable or has no main line. Picks are graded after fees from the settlement of the market they were priced on, and the bot does not place orders itself. Set an override to `0` to disable its tracker. A blank or missing override uses the default channel.

| Tracker | Channel override | Default | Ledger |
|---|---|---|---|
| NFL spread, twelve-rule vote | `NFL_ATS_CHANNEL_ID` | NFL picks channel | `data/nfl_ats_alerts.json` |
| NHL moneyline, five-rule vote | `NHL_TREND_CHANNEL_ID` | NHL picks channel | `data/nhl_trend_alerts.json` |
| NBA spread, ten rules | `NBA_ATS_CHANNEL_ID` | NBA picks channel | `data/nba_ats_alerts.json` |

The [NBA spread tracker](scripts/trends/NBA_SPREADS.md) evaluates ten regular-season rules at T−20, including the original lower-points-allowed rule. It skips the NBA Cup championship. Each rule gets one vote and abstains if it matches both sides. The side with more votes gets one 1u pick and ties pass. The saved quote lists supporting and opposing rule IDs. Team turnovers come from the file our NBA model publishes with each update. Until a game is in it, only the three rules that need turnovers sit out. Results and past spreads come from `data/nba_results.json`, which the bot extends by itself from Polymarket. A missing prior score makes both teams pass, and a missing past spread disables only the rules that need it. Live quotes can differ from the archived closing prices. NBA props remain independent.

Before either NBA moneyline or spread pick posts, the two trackers compare sides (`signals/nba_agree.py`). If the price move and the spread trend back the same team, the moneyline goes up 1u (1u to 2u, or 2u to 3u) and the spread stays at 1u. If they back opposite teams, neither posts. Both sides are saved in the ledgers as `skipped` at 0u, so they never count in the record but can be checked later. If one side cannot be read within 100 seconds, the other posts at its normal size. In the replay through Dec 22, 2026, moneylines that agreed went 45–18 and those in conflict went 20–38, but the spread rules were chosen on those same games. With older rule sets, agreement still did better (35–14 and 24–11), while conflicts were about even (30–29 and 35–28).

The NHL tracker backs the home team when the visitor won exactly one of its last four and the home team averages at least four goals, or when the visitor is an underdog on consecutive days. Three more rules back a team whose opponent played yesterday: a team that won at least three of four and averages 3.5 goals, a favorite that won at most one of four, or a visitor that won at most one of four. The side with more votes gets one 1u pick and ties pass. These cards are independent of the existing exchange alerts, so the same game can appear in both and picks can differ. The bot uses nflverse schedules, weekly stats and play-by-play plus official NHL regular-season schedules. Missing inputs can cause a pass. Exchange lines at T−60 may differ from historical closing lines.

At 4 AM ET the bot posts a record card with the previous day and the running total by sport, read from the ledgers by `signals/daily_record.py`. NBA and NFL have separate ML and ATS lines. Channel IDs for NBA, NBA props, NHL and the record card are constants in `main.py`.

Deploy `main.py`, `bet_store.py` and the entire `signals/` folder together and restart the service. The live bot needs no new dependencies. It needs one data file, `data/nba_results.json`, built once per season on a PC and uploaded to the server's `data/` folder. Do not upload the rest of `data/`, which would overwrite live bets. Do not upload the file again mid-season unless the server copy is lost, because the server copy keeps growing.

```bash
python -m scripts.trends.seed_nba_results <folder with the season's logs and lines> 2026-27
```

NBA props are checked against a current injury list before posting. Players listed out, doubtful or suspended are skipped, and questionable players carry a warning. If no current list covers the game, its props are held until one does.

Run the research and tests offline from the project root.

The [situational trend study](scripts/trends/RESULTS.md) compares NFL, NHL and NBA moneyline alerts with historical team trends. Its [replay guide](scripts/trends/HANDOFF.md) describes the separate local data and research dependencies.

```bash
python -m scripts.backtest_nfl
python -m scripts.backtest_college_mma
python -m unittest discover -s scripts -p "test_*_signals.py"
```

---

## How Bets Work

### Units

Every bet is sized in **units**. Units are a relative stake: the bot tracks profit and loss in units rather than a currency amount. Admins can set unit and odds limits per server with `/serversettings`.

### Odds

You can enter odds in **American** or **Decimal** format. The bot handles the conversion automatically:

| Input | Format | Converts to |
|---|---|---|
| `+220` | American positive | `3.20` decimal |
| `-110` | American negative | `1.91` decimal |
| `1.91` | Decimal | stored as-is |

Odds are stored internally in decimal format. The display on bet slips shows both formats, e.g. `1.91 (-110)`.

### Profit Calculation

- **Win:** `(units × decimal odds) − units`
- **Loss:** `−units`
- **Void:** `0`
- **Cash Out:** calculated from a manual P/L amount or from cashout odds

### Data Storage

All bets are saved in `data/bets.json`. The bot keeps one copy in memory and saves by swapping in a complete new file. If the file is damaged, bet commands fail with an error instead of starting empty. Each bet record contains:

```
bet_id        — unique 8-character ID
sport         — sport/league category
pick          — event or selection description
units         — wager size
odds          — decimal odds (internal)
original_odds — odds as entered by the user
status        — Pending | Win | Loss | Void | Cashed Out
profit        — net units won/lost
user_name     — display name at time of bet
timestamp     — ISO 8601 timestamp in the server's timezone
settled_at    — when the bet was graded (used by the P/L charts)
```

---

## Settling Bets

There are two ways to settle a bet.

### Reaction Settling (Quick)

React directly to a bet slip message with:

| Reaction | Action |
|---|---|
| ✅ | Mark as **Win** |
| ❌ | Mark as **Loss** |
| ⏹️ | Mark as **Void** |
| 💩 | **Delete** the slip and remove the bet |

Removing a reaction resets the bet back to **Pending**.

> Only the bet owner, server administrators, and users with a `mod`, `moderator`, `staff`, or `admin` role can settle bets.

### Interactive Settling (via `/pending`)

Use `/pending` or `/pendingall` to open an interactive view with buttons: **Win**, **Loss**, **Void**, **Cash Out**, and **Edit**. Bets are navigated one at a time with Prev/Next controls. Settling here also adds the result reaction to the original bet slip.

---

## Commands

| Command | What it does |
|---|---|
| `/bet [sport] [pick] [units] [odds] (ping)` | Post a bet slip; tailers get a DM |
| `/profile (@user)` | Record, win rate, P/L, ROI, average odds and units, and a per-sport breakdown |
| `/history (@user) [sport] [status]` | Paginated bet history, newest first |
| `/pnl` | Your total P/L and record |
| `/leaderboard` | Rankings by units won: All-Time, Weekly, Monthly, and up to 4 weeks back |
| `/weekly (weeks_ago)` | Jump straight to a weekly leaderboard |
| `/serverstats` | Whole-server record, win rate, ROI, units wagered and the top bettor |
| `/serverpnl` · `/personalpnl (@user)` | Cumulative P/L chart for the server or one bettor |
| `/pending (@user)` · `/pendingall` | Settle pending bets with buttons (in `/pendingall`, staff only) |
| `/cashout [bet_id] [payout_amount] [cashout_odds]` | Settle a bet early |
| `/editbet [bet_id] [sport] [pick] [units] [odds] (@user)` | Replace a bet with corrected details |
| `/removebet [bet_id]` | Delete a bet (or react 💩 on the slip) |
| `/tail @user (sport)` | Get DMs when a bettor posts; add a sport to follow only that sport; run again to untail |
| `/help` | Command list and settling guide inside Discord |

**Admin commands:** `/edithistory` (override any field of a bet, including the exact result), `/serversettings` (unit and odds limits), `/settimezone`, `/resethistory`.

---

## Supported Sports

```
League             Basketball         CS2                Val
Dota               American Football  Tennis             MMA
Cricket            Baseball           Soccer             Hockey
Kalshi/Poly Trades COD                Table Tennis       Badminton
Volleyball         Rugby              Boxing             Darts
Electronic Sports  Mixed Parlay       Golf               Rainbow 6
Other
```

---

## Permissions Summary

| Action | Who can do it |
|---|---|
| Post a bet | Anyone |
| Settle own bets | Bet owner |
| Settle any bet | Admins, Mod/Staff roles |
| Settle via `/pendingall` | Admins, Mod/Staff roles only |
| Edit a bet | Bet owner, Admins, Staff |
| Remove a bet | Bet owner, Admins, Staff |
| `/edithistory`, `/serversettings`, `/settimezone`, `/resethistory` | Server Administrators only |

Staff roles recognized: `mod`, `moderator`, `staff`, `admin`
