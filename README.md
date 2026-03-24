# 🎲 Discord Bet Tracker


## ✨ Features

* **Custom Bet Slips**: Clean Embed UI featuring a "Dark Mode" aesthetic and custom thumbnails.
* **Dual Odds Support**: Automatically detects and converts between American odds (e.g., `-110`, `+150`) and Decimal odds (e.g., `1.91`).
* **Reaction-Based Settlement**: Settle bets instantly by reacting with ✅ (Win) or ❌ (Loss).
* **PnL Tracking**: Comprehensive Profit/Loss reporting for every user.
* **Paginated History**: Browse your entire betting history using interactive Discord buttons.
* **Global Leaderboard**: Compete with other members in the server to see who is the most profitable bettor.
* **Secure**: Only the user who placed the bet can settle it via reactions.

---

## 🚀 Quick Start

### [Invite the Bot to your Server](https://discord.com/oauth2/authorize?client_id=1485938016437407824&permissions=326418033728&integration_type=0&scope=bot)

---

## 🛠️ Installation & Setup

If you want to host the bot yourself:

1.  **Clone the repository:**
    ```bash
    git clone [https://github.com/YOUR_USERNAME/bet-tracker.git](https://github.com/YOUR_USERNAME/bet-tracker.git)
    cd bet-tracker
    ```

2.  **Install requirements:**
    ```bash
    pip install discord.py python-dotenv
    ```

3.  **Setup Environment Variables:**
    Create a `.env` file in the root directory and add your Discord Token:
    ```env
    DISCORD_TOKEN=your_bot_token_here
    ```

4.  **Add Assets:**
    Ensure your local image `spongebob.jfif` is in the root folder to be used as the Bet Slip thumbnail.

5.  **Run the Bot:**
    ```bash
    python main.py
    ```

---

## 📖 How to Use

### 1. Placing a Bet
Use the `/bet` command. You can enter odds in any format.
* **Decimal Example**: `/bet match: Lakers ML units: 2 odds: 1.95`
* **American Example**: `/bet match: Warriors -4.5 units: 5 odds: -110`

### 2. Settling a Bet
Once the match is over, find your Bet Slip and:
* React with ✅ if you **won**.
* React with ❌ if you **lost**.
* Remove your reaction to set the bet back to **Pending**.

### 3. Checking Stats
* `/pnl`: View your total profit, losses, and W/L record.
* `/history`: Flip through your previous bets using pagination buttons.
* `/leaderboard`: See how you rank against the rest of the server.

---

## 📂 Data Storage
The bot uses a local `bets.json` file to store all transaction data. Data is organized by `GuildID_UserID` to ensure stats are kept separate across different Discord servers.

