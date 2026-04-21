# Bet Tracking Bot Tester

A Discord bot for tracking, settling, and comparing sports bets within a discord server. Supports American and decimal odds, posting/editing/deleting bets with ease, a full stats profile per user, a server-wide leaderboard, and a tail system to follow other bettors with bets being directly sent to DMs.

Currently used by 3 different servers, with 1000+ users in total.
Contact me on discord on email for an invite link for the bot, or host it yourself using the code. 

Examples of usage:
<img width="364" height="511" alt="image" src="https://github.com/user-attachments/assets/624d9660-f36e-45fa-8d50-4a5988483d0c" />
<img width="425" height="800" alt="image" src="https://github.com/user-attachments/assets/1ad5401d-8562-46b5-8a86-a3f24bb1314d" />



---

## Setup

### Requirements

- Python 3.11+
- `discord.py` 
- `python-dotenv`

Install dependencies:

```bash
pip install -r requirements.txt
```

### Environment

Create a `.env` file in the root directory:

```
DISCORD_TOKEN=your_bot_token_here
```

### Running the Bot

```bash
python main.py
```

On startup the bot syncs all slash commands to Discord automatically.

---

## How Bets Work

### Units

Every bet is sized in **units** (0–10). Units are a relative stake — the bot tracks profit and loss in units rather than a currency amount.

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

All bets are saved in `bets.json` in the project root. Each bet record contains:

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
timestamp     — ISO 8601 timestamp in EST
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

Use `/pending` or `/pendingall` to open an interactive view with buttons: **Win**, **Loss**, **Void**, **Cash Out**, and **Edit**. Bets are navigated one at a time with Prev/Next controls.

---

## Commands

### `/bet [sport] [pick] [units] [odds]`

Posts a new bet slip.

- **sport** — select from the dropdown (see supported sports below)
- **pick** — the event or selection (free text)
- **units** — wager size, 0–10
- **odds** — American (`+220`, `-110`) or decimal (`1.91`)

A bet slip embed is posted in the channel. Any users tailing you will receive a DM automatically.

---

### `/profile (@user)`

Displays a bettor's full stats profile.

- Record (W-L), Win Rate, P/L, ROI, Avg Odds, Avg Units
- Sport-by-sport breakdown showing record and P/L for each sport
- Pending bet count if applicable

Defaults to yourself if no user is mentioned.

---

### `/history (@user) [sport] [status]`

Shows a paginated bet history (5 per page, most recent first).

- Optional `@user` to view another member's history
- Optional `sport` filter to narrow to a specific sport/league
- Optional `status` filter: `Win`, `Loss`, `Void`, `Cashed Out`, `Pending`

---

### `/leaderboard`

Shows a server-wide leaderboard ranked by total units won.

Each entry displays:
- Record (W-L)
- Win rate
- ROI %
- Avg units

Use the timeframe selector to switch between:
- **All-Time**
- **Weekly** (Monday 12:00 AM – Sunday 11:59 PM EST)
- **Monthly** (last 30 days)

Paginated at 10 users per page.

---

### `/pnl`

Quick summary of your own stats:
- Total profit/loss in units
- Record: Wins, Losses, Cash Outs/Voids

---

### `/pending (@user)`

Opens an interactive view of a user's pending bets. Defaults to yourself.

Buttons available:
- ✅ **Win** — settle as a win
- ❌ **Loss** — settle as a loss
- ⏹️ **Void** — settle as void (no profit/loss)
- 💰 **Cash Out** — opens a modal to enter profit/loss amount or cashout odds
- ✏️ **Edit** — opens a modal to update the sport, pick, units, or odds
- ⬅️ / ➡️ — navigate between pending bets

The bet owner can settle their own bets. Admins and staff can settle any bet.

---

### `/pendingall`

Same interactive view as `/pending`, but shows **all** pending bets across the entire server, sorted by timestamp (oldest first).

> In this view, **only administrators and staff** can settle bets. Regular users can browse but not act.

---

### `/cashout [bet_id] [payout_amount] [cashout_odds]`

Settles your own bet early before the match ends.

Provide one of:
- `payout_amount` — net P/L in units (e.g. `-0.5` or `+1.8`)
- `cashout_odds` — cashout odds in decimal (e.g. `1.5`); profit is calculated from your original stake

The bet is marked as **Cashed Out** and the profit is recorded.

---

### `/editbet [bet_id] [sport] [pick] [units] [odds] (@user)`

Replaces an existing bet with corrected details.

- The original slip is deleted from the channel
- A new slip is posted with the corrected info and a new bet ID
- Status is reset to **Pending**

Optional `@user` parameter allows staff/admins to edit bets on behalf of another member.

---

### `/removebet [bet_id]`

Permanently deletes a bet by its ID. The bet owner, admins, and staff can remove bets. You can also react with 💩 on the slip itself.

---

### `/edithistory [bet_id] [pick] [units] [odds] [status] [result_units]`

**Administrator only.** Manually overrides every field of an existing bet, including the exact profit/loss amount. Useful for fixing historical records that need a custom result.

---

### `/tail @user`

Subscribe to a bettor's activity. You will receive a **private DM** every time that user posts a new bet via `/bet`.

Run the same command again on the same user to **untail** them.

- You cannot tail yourself
- You cannot tail a bot

---

### `/help`

Displays the full command list and a quick settling guide inside Discord.

---

## Supported Sports

```
League           Basketball       CS2              Valorant
Dota             Tennis           MMA              Cricket
Baseball         Soccer           Hockey           Kalshi/Poly Trades
COD              Table Tennis     Badminton        Volleyball
Rugby            Boxing           Darts            Snooker
Electronic Sports  Mixed Parlay   Golf             Rainbow 6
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
| `/edithistory` | Server Administrators only |

Staff roles recognized: `mod`, `moderator`, `staff`, `admin`
