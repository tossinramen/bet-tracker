import discord
from discord import app_commands, ui
from discord.ext import commands
import os
import json
from dotenv import load_dotenv

load_dotenv()
token = os.getenv('DISCORD_TOKEN')

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
DATA_FILE = "bets.json"

# Helper function to handle saving
def save_bet_to_json(user_id, guild_id, bet_text, units, odds):
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r") as f:
            data = json.load(f)
    else:
        data = {}
    
    user_key = f"{guild_id}_{user_id}"
    if user_key not in data:
        data[user_key] = []
    
    data[user_key].append({"bet": bet_text, "units": units, "odds": odds})
    
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=4)

# Pagination View Class
class HistoryPaginator(ui.View):
    def __init__(self, bets, user_name):
        super().__init__(timeout=60)
        self.bets = bets
        self.user_name = user_name
        self.current_page = 0
        self.per_page = 5 # Number of bets per page

    def create_embed(self):
        start = self.current_page * self.per_page
        end = start + self.per_page
        page_bets = self.bets[start:end]
        
        embed = discord.Embed(title=f"📋 Bet History: {self.user_name}", color=discord.Color.blue())
        
        for i, b in enumerate(page_bets, start + 1):
            embed.add_field(
                name=f"Bet #{i}", 
                value=f"**Match:** {b['bet']}\n**Units:** {b['units']}u\n**Odds:** {b['odds']}", 
                inline=False
            )
        
        total_pages = (len(self.bets) - 1) // self.per_page + 1
        embed.set_footer(text=f"Page {self.current_page + 1} of {total_pages}")
        return embed

    @ui.button(label="Previous", style=discord.ButtonStyle.gray)
    async def previous(self, interaction: discord.Interaction, button: ui.Button):
        if self.current_page > 0:
            self.current_page -= 1
            await interaction.response.edit_message(embed=self.create_embed(), view=self)
        else:
            await interaction.response.send_message("You're on the first page!", ephemeral=True)

    @ui.button(label="Next", style=discord.ButtonStyle.gray)
    async def next(self, interaction: discord.Interaction, button: ui.Button):
        if (self.current_page + 1) * self.per_page < len(self.bets):
            self.current_page += 1
            await interaction.response.edit_message(embed=self.create_embed(), view=self)
        else:
            await interaction.response.send_message("You're on the last page!", ephemeral=True)

class MyBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix="/", intents=intents)
    async def setup_hook(self):
        await self.tree.sync()
        print(f"Synced slash commands for {self.user}")

bot = MyBot()

@bot.tree.command(name="bet", description="Track a new bet")
async def bet(interaction: discord.Interaction, bet: str, units: float, odds: str):
    save_bet_to_json(interaction.user.id, interaction.guild.id, bet, units, odds)
    response_msg = f"✅ **Bet Tracked for {interaction.user.display_name}!**\n**Match:** {bet}\n**Units:** {units}\n**Odds:** {odds}"
    await interaction.response.send_message(response_msg)

@bot.tree.command(name="history", description="Show your full bet history")
async def history(interaction: discord.Interaction):
    if not os.path.exists(DATA_FILE):
        await interaction.response.send_message("No bets found.", ephemeral=True)
        return

    with open(DATA_FILE, "r") as f:
        data = json.load(f)

    user_key = f"{interaction.guild.id}_{interaction.user.id}"
    user_bets = data.get(user_key, [])

    if not user_bets:
        await interaction.response.send_message("No bets recorded for you.", ephemeral=True)
        return

    view = HistoryPaginator(user_bets, interaction.user.display_name)
    await interaction.response.send_message(embed=view.create_embed(), view=view)

bot.run(token)