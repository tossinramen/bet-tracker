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

    data = get_data()
    if user_key not in data:
        data[user_key] = []
    
    new_bet = {
        "bet_id": bet_id,
        "match": match,
        "units": units,
        "odds": odds,
        "status": "Pending", 
        "profit": 0.0,
        "user_name": interaction.user.display_name # Storing name for security check
    }
    data[user_key].append(new_bet)
    save_data(data)

    response_msg = (
        f"**Bet Tracked!**\n"
        f"**Bettor:** {interaction.user.display_name}\n"
        f"**Match:** {match}\n"
        f"**Units:** {units}\n"
        f"**Odds:** {odds}\n"
        f"**ID:** `{bet_id}`\n\n"
        f"*React with ✅ for Win or ❌ for Loss*"
    )
    
    await interaction.response.send_message(response_msg)
    msg = await interaction.original_response()
    await msg.add_reaction("✅")
    await msg.add_reaction("❌")

@bot.event
async def on_raw_reaction_add(payload):
    if payload.user_id == bot.user.id:
        return

    if str(payload.emoji) not in ["✅", "❌"]:
        return

    channel = bot.get_channel(payload.channel_id) or await bot.fetch_channel(payload.channel_id)
    message = await channel.fetch_message(payload.message_id)
    
    if "**ID:** `" in message.content:
        bet_id = message.content.split("**ID:** `")[1].split("`")[0]
        
        # SECURITY: Only let the person named as Bettor settle it
        if f"Bettor: {payload.member.display_name}" not in message.content:
            return 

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
                    await channel.send(f"📊 Bet `{bet_id}` settled as **{b['status']}** for {payload.member.display_name}!", delete_after=5)
                    break

@bot.event
async def on_raw_reaction_add(payload):
    if payload.user_id == bot.user.id:
        return

    if str(payload.emoji) not in ["✅", "❌"]:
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
                    # Found the bet and confirmed it belongs to this user ID
                    if str(payload.emoji) == "✅":
                        b["status"] = "Win"
                        b["profit"] = round((b["units"] * b["odds"]) - b["units"], 2)
                    else:
                        b["status"] = "Loss"
                        b["profit"] = -float(b["units"])
                    
                    save_data(data)
                    user_name = payload.member.display_name if payload.member else "User"
                    await channel.send(f"📊 Bet `{bet_id}` settled as **{b['status']}** for {user_name}!", delete_after=5)
                    return # Exit after finding and updating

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
                    # We don't have payload.member on removal, so we just send the ID
                    await channel.send(f"🔄 Bet `{bet_id}` set back to **Pending**.", delete_after=5)
                    break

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

bot.run(token)