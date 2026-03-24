import discord
from discord import app_commands, ui
from discord.ext import commands
import os
import json
import uuid 
from dotenv import load_dotenv

load_dotenv()
token = os.getenv('DISCORD_TOKEN')

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.reactions = True 
DATA_FILE = "bets.json"

# --- DATA HELPERS ---
def convert_to_decimal(odds_input: float) -> float:
    if odds_input >= 100:  
        return round((odds_input / 100) + 1, 2)
    elif odds_input <= -100:  
        return round((100 / abs(odds_input)) + 1, 2)
    else:
        return round(odds_input, 2) 
    

def get_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r") as f:
            try:
                return json.load(f)
            except json.JSONDecodeError:
                return {}
    return {}

def save_data(data):
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=4)

# --- UI COMPONENTS ---
class LeaderboardPaginator(ui.View):
    def __init__(self, stats, guild_name):
        super().__init__(timeout=60)
        self.stats = stats
        self.guild_name = guild_name
        self.current_page = 0
        self.per_page = 10 # 10 users per page

    def create_embed(self):
        start = self.current_page * self.per_page
        end = start + self.per_page
        page_stats = self.stats[start:end]
        
        embed = discord.Embed(
            title=f"🏆 {self.guild_name} Betting Leaderboard",
            color=discord.Color.gold(),
            description="Ranked by total units won/lost."
        )
        
        leaderboard_text = ""
        for i, user in enumerate(page_stats, start + 1):
            # Medals for the top 3 spots overall (not just top of the page)
            medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"**#{i}**"
            
            pnl_val = user['pnl']
            pnl_display = f"+{pnl_val}u" if pnl_val > 0 else f"{pnl_val}u"
            
            leaderboard_text += f"{medal} **{user['name']}**: `{pnl_display}`\n"
        
        embed.add_field(name="Rankings", value=leaderboard_text or "No data for this page.", inline=False)
        
        total_pages = (len(self.stats) - 1) // self.per_page + 1
        embed.set_footer(text=f"Page {self.current_page + 1} of {total_pages}")
        return embed

    @ui.button(label="⬅️ Previous", style=discord.ButtonStyle.gray)
    async def previous(self, interaction: discord.Interaction, button: ui.Button):
        if self.current_page > 0:
            self.current_page -= 1
            await interaction.response.edit_message(embed=self.create_embed(), view=self)
        else:
            await interaction.response.send_message("First page reached!", ephemeral=True)

    @ui.button(label="Next ➡️", style=discord.ButtonStyle.gray)
    async def next(self, interaction: discord.Interaction, button: ui.Button):
        if (self.current_page + 1) * self.per_page < len(self.stats):
            self.current_page += 1
            await interaction.response.edit_message(embed=self.create_embed(), view=self)
        else:
            await interaction.response.send_message("Last page reached!", ephemeral=True)

class HistoryPaginator(ui.View):
    def __init__(self, bets, user_name):
        super().__init__(timeout=60)
        self.bets = bets
        self.user_name = user_name
        self.current_page = 0
        self.per_page = 5

    def create_embed(self):
        start = self.current_page * self.per_page
        end = start + self.per_page
        page_bets = self.bets[start:end]
        
        embed = discord.Embed(title=f"📋 Bet History: {self.user_name}", color=discord.Color.blue())
        
        for i, b in enumerate(page_bets, start + 1):
           
            status_emoji = "⏳" if b['status'] == "Pending" else ("✅" if b['status'] == "Win" else "❌")
            
            
            if b['status'] == "Win":
                result_str = f"+{b['profit']}u"
            elif b['status'] == "Loss":
                result_str = f"{b['profit']}u" 
            else:
                result_str = "0.0u" 

            embed.add_field(
                name=f"Bet #{i} - {status_emoji} {b['status']}", 
                value=(
                    f"**Match:** {b['match']}\n"
                    f"**Wager:** {b['units']}u\n"
                    f"**Odds:** {b['odds']}\n"
                    f"**Result:** {result_str}\n"
                    f"**ID:** `{b['bet_id']}`"
                ), 
                inline=False
            )
        
        total_pages = (len(self.bets) - 1) // self.per_page + 1
        embed.set_footer(text=f"Page {self.current_page + 1} of {total_pages}")
        return embed

    @ui.button(label="⬅️ Previous", style=discord.ButtonStyle.gray)
    async def previous(self, interaction: discord.Interaction, button: ui.Button):
        if self.current_page > 0:
            self.current_page -= 1
            await interaction.response.edit_message(embed=self.create_embed(), view=self)
        else:
            await interaction.response.send_message("You're on the first page!", ephemeral=True)

    @ui.button(label="Next ➡️", style=discord.ButtonStyle.gray)
    async def next(self, interaction: discord.Interaction, button: ui.Button):
        if (self.current_page + 1) * self.per_page < len(self.bets):
            self.current_page += 1
            await interaction.response.edit_message(embed=self.create_embed(), view=self)
        else:
            await interaction.response.send_message("You're on the last page!", ephemeral=True)

# --- BOT SETUP ---
class MyBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix="/", intents=intents)
    async def setup_hook(self):
        await self.tree.sync()
        print(f"Synced slash commands for {self.user}")

bot = MyBot()

@bot.tree.command(name="bet", description="Track a new bet")
async def bet(interaction: discord.Interaction, match: str, units: float, odds: float):
    user_id = str(interaction.user.id)
    guild_id = str(interaction.guild.id)
    user_key = f"{guild_id}_{user_id}"
    bet_id = str(uuid.uuid4())[:8]
    decimal_odds = convert_to_decimal(odds)

    data = get_data()
    if user_key not in data: 
        data[user_key] = []
    
    data[user_key].append({
        "bet_id": bet_id, 
        "match": match, 
        "units": units, 
        "odds": decimal_odds, 
        "original_odds": odds, 
        "status": "Pending", 
        "profit": 0.0,
        "user_name": interaction.user.display_name
    })
    save_data(data)

    
    embed = discord.Embed(
        title="Bet Tracked!",
        color=discord.Color.blue(),
        timestamp=interaction.created_at
    )
    
    embed.set_author(name=interaction.user.display_name, icon_url=interaction.user.display_avatar.url)
    
    embed.add_field(name="Match", value=f"**{match}**", inline=False)
    embed.add_field(name="Wager", value=f"`{units}u`", inline=True)
    embed.add_field(name="Odds", value=f"`{odds}`", inline=True)
    
    
    embed.set_footer(text=f"Status: Pending | ID: {bet_id}")

    await interaction.response.send_message(embed=embed)

@bot.event
async def on_raw_reaction_add(payload):
    if payload.user_id == bot.user.id:
        return

    if str(payload.emoji) not in ["✅", "❌"]:
        return

    channel = bot.get_channel(payload.channel_id) or await bot.fetch_channel(payload.channel_id)
    message = await channel.fetch_message(payload.message_id)

   
    if message.embeds and message.embeds[0].footer.text:
        footer_text = message.embeds[0].footer.text
        if "ID: " in footer_text:
        
            bet_id = footer_text.split("ID: ")[1]
            
            
            user_key = f"{payload.guild_id}_{payload.user_id}"
            data = get_data()
            

            if user_key in data:
                for b in data[user_key]:
                    if b["bet_id"] == bet_id:
                        if str(payload.emoji) == "✅":
                            b["status"] = "Win"
                            b["profit"] = round((b["units"] * b["odds"]) - b["units"], 2)
                        else:
                            b["status"] = "Loss"
                            b["profit"] = -float(b["units"])
                        
                        save_data(data)
                        user_name = payload.member.display_name if payload.member else "User"
                        await channel.send(f"📊 Bet `{bet_id}` settled as **{b['status']}** for {user_name}!", delete_after=5)
                        return

@bot.event
async def on_raw_reaction_remove(payload):
    if payload.user_id == bot.user.id:
        return

    channel = bot.get_channel(payload.channel_id) or await bot.fetch_channel(payload.channel_id)
    message = await channel.fetch_message(payload.message_id)

    if "**ID:** `" in message.content:
        bet_id = message.content.split("**ID:** `")[1].split("`")[0]
        user_key = f"{payload.guild_id}_{payload.user_id}"
        data = get_data()

        if user_key in data:
            for b in data[user_key]:
                if b["bet_id"] == bet_id:
                    b["status"] = "Pending"
                    b["profit"] = 0.0
                    save_data(data)
                    await channel.send(f"🔄 Bet `{bet_id}` set back to **Pending**.", delete_after=5)
                    break

@bot.tree.command(name="history", description="Show your full bet history")
async def history(interaction: discord.Interaction):
    data = get_data()
    user_key = f"{interaction.guild.id}_{interaction.user.id}"
    user_bets = data.get(user_key, [])

    if not user_bets:
        await interaction.response.send_message("No bets recorded for you in this server.", ephemeral=True)
        return

    view = HistoryPaginator(user_bets, interaction.user.display_name)
    await interaction.response.send_message(embed=view.create_embed(), view=view)

@bot.tree.command(name="pnl", description="Show your total Profit/Loss")
async def pnl(interaction: discord.Interaction):
    data = get_data()
    user_key = f"{interaction.guild.id}_{interaction.user.id}"
    user_bets = data.get(user_key, [])
    
    total_pnl = round(sum(b["profit"] for b in user_bets), 2)
    wins = len([b for b in user_bets if b["status"] == "Win"])
    losses = len([b for b in user_bets if b["status"] == "Loss"])
    
    color = discord.Color.green() if total_pnl >= 0 else discord.Color.red()
    embed = discord.Embed(title=f"💰 PnL Report: {interaction.user.display_name}", color=color)
    embed.add_field(name="Total Profit/Loss", value=f"**{total_pnl} units**", inline=False)
    embed.add_field(name="Record", value=f"{wins}W - {losses}L", inline=True)
    
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="leaderboard", description="Show the top profitable bettors in this server")
async def leaderboard(interaction: discord.Interaction):
    data = get_data()
    guild_id = str(interaction.guild.id)
    server_stats = []
    
   
    for key, user_bets in data.items():
        if key.startswith(f"{guild_id}_"):
            total_pnl = round(sum(b["profit"] for b in user_bets), 2)
            user_name = user_bets[0].get("user_name", "Unknown User")
            
            server_stats.append({
                "name": user_name,
                "pnl": total_pnl
            })
    
    if not server_stats:
        await interaction.response.send_message("No bets recorded in this server yet!", ephemeral=True)
        return

   
    server_stats.sort(key=lambda x: x["pnl"], reverse=True)

    
    view = LeaderboardPaginator(server_stats, interaction.guild.name)
    await interaction.response.send_message(embed=view.create_embed(), view=view)

@bot.tree.command(name="help", description="List all available commands and how to use them")
async def help(interaction: discord.Interaction):
    embed = discord.Embed(
        title="🎲 Bet Tracker Help Menu",
        description="Welcome to the Bet Tracker! Here is how to use the available commands:",
        color=discord.Color.gold()
    )

   
    embed.add_field(
        name="📝 `/bet`",
        value=(
            "**How to use:** `/bet match: <Type in what you're betting> units: <amount> odds: <decimal/american odds>`\n"
            "*Example:* `/bet match: Warriors ML units: 2.0 odds: 1.95`\n"
            "After posting, react with ✅ to win or ❌ to loss."
        ),
        inline=False
    )

    
    embed.add_field(
        name="💰 `/pnl`",
        value="Shows your total Profit/Loss and your Win/Loss record in this server.",
        inline=False
    )

   
    embed.add_field(
        name="📋 `/history`",
        value="View your full betting history.",
        inline=False
    )

    embed.add_field(
        name="🏆 `/leaderboard`",
        value="See the top profitable bettors in the server ranked by units.",
        inline=False
    )

    
    embed.set_footer(text="Tip: You can untrack a bet by removing your reaction!")

    await interaction.response.send_message(embed=embed)











bot.run(token)