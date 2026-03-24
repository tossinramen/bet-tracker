import discord
from discord import app_commands 
from discord.ext import commands
import os
from dotenv import load_dotenv

load_dotenv()
token = os.getenv('DISCORD_TOKEN')

intents = discord.Intents.default()
intents.message_content = True
intents.members = True

class MyBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix="/", intents=intents)
    async def setup_hook(self):
        await self.tree.sync()
        print(f"Synced slash commands for {self.user}")

bot = MyBot()

@bot.tree.command(name="bet", description="Track a new bet")
@app_commands.describe(
    bet="What are you betting on? (e.g. Lakers ML)",
    units="How many units?",
    odds="What are the odds? (e.g. -110 or 1.90)"
)
async def bet(interaction: discord.Interaction, bet: str, units: float, odds: str):
    response_msg = f"✅ **Bet Tracked!**\n**Match:** {bet}\n**Units:** {units}\n**Odds:** {odds}"
    
    await interaction.response.send_message(response_msg)


@bot.tree.command(name="history", description="Show your bet history in this server")
async def history(interaction: discord.Interaction):
    if not os.path.exists(DATA_FILE):
        await interaction.response.send_message("No bets have been recorded yet!", ephemeral=True)
        return

    with open(DATA_FILE, "r") as f:
        data = json.load(f)

    user_key = f"{interaction.guild.id}_{interaction.user.id}"
    user_bets = data.get(user_key, [])

    if not user_bets:
        await interaction.response.send_message("You haven't placed any bets in this server yet.", ephemeral=True)
        return

    # Build the history message
    history_msg = f"📋 **Bet History for {interaction.user.display_name}:**\n"
    for i, b in enumerate(user_bets[-10:], 1): # Shows last 10 bets
        history_msg += f"{i}. {b['bet']} | {b['units']}u @ {b['odds']}\n"

    await interaction.response.send_message(history_msg)

























bot.run(token)