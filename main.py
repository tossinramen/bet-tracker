import discord
from discord import app_commands # New import for slash commands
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

    # This "syncs" your slash commands with Discord when the bot starts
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

bot.run(token)