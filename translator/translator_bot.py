"""Auto-translation (English <-> Korean), built into the bet tracker bot.

main.py calls setup_translator() before syncing commands. It adds /translate and a
message listener to the bot; there is no separate bot or token.

/translate <language> toggles translation for the whole server (owner only). While on:
  - the owner's English messages get a reply in the chosen language
  - anyone's messages in that language get a reply in English
The setting is saved, so it stays on across restarts. With a guild id given, the
command and the translating only work in that server.

Reading messages needs the Message Content intent, switched on both in main.py and
in the Developer Portal (Bot tab) for the bet tracker bot.
"""
import json
import logging
import os
import re

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

log = logging.getLogger("translator")

# Languages offered by /translate. Add more here later.
LANGUAGES = {
    "korean": {
        "name": "Korean",
        "code": "ko",
        "script": re.compile(r"[ᄀ-ᇿ㄰-㆏가-힯]"),  # Hangul
    },
}

GOOGLE_URL = "https://translate.googleapis.com/translate_a/single"

# Which servers have translation on, and in which language. Kept in a file so a
# restart doesn't switch it off.
STATE_FILE = "translator_state.json"


def load_state() -> dict[int, str]:
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return {int(guild_id): key for guild_id, key in json.load(f).items() if key in LANGUAGES}
    except (OSError, ValueError):
        return {}


def save_state(active: dict[int, str]) -> None:
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({str(guild_id): key for guild_id, key in active.items()}, f, indent=2)
    os.replace(tmp, STATE_FILE)


async def google_translate(session: aiohttp.ClientSession, text: str, target: str) -> str:
    """Translate text with Google Translate's free web endpoint."""
    params = {"client": "gtx", "sl": "auto", "tl": target, "dt": "t", "q": text}
    async with session.get(GOOGLE_URL, params=params, timeout=aiohttp.ClientTimeout(total=10)) as resp:
        resp.raise_for_status()
        data = await resp.json(content_type=None)
    return "".join(part[0] for part in data[0] if part and part[0]).strip()


class Translator:
    def __init__(self, owner_id: int, guild_id: int | None):
        self.owner_id = owner_id
        self.guild_id = guild_id
        self.active: dict[int, str] = load_state()  # guild_id -> language key
        self.session: aiohttp.ClientSession | None = None

    def allowed_guild(self, guild_id: int | None) -> bool:
        """With a guild id set, only that server; otherwise any server. Never DMs."""
        if guild_id is None:
            return False
        return self.guild_id is None or guild_id == self.guild_id

    async def toggle(self, interaction: discord.Interaction, language: app_commands.Choice[str]):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message(
                "Only the bot owner can use this command.", ephemeral=True
            )
        if not self.allowed_guild(interaction.guild_id):
            return await interaction.response.send_message(
                "Translation isn't available in this server.", ephemeral=True
            )

        key = language.value
        name = LANGUAGES[key]["name"]
        guild_id = interaction.guild_id

        # Same language already on -> turn off. Otherwise turn on (or switch language).
        if self.active.get(guild_id) == key:
            del self.active[guild_id]
            save_state(self.active)
            await interaction.response.send_message("🔴 Translation **off** for this server.")
        else:
            self.active[guild_id] = key
            save_state(self.active)
            await interaction.response.send_message(
                f"🟢 Translation **on** in every channel: your English → {name}, everyone's {name} → English. "
                f"Run `/translate {key}` again to turn it off."
            )

    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.content.strip():
            return
        guild_id = message.guild.id if message.guild else None
        if not self.allowed_guild(guild_id):
            return

        key = self.active.get(guild_id)
        if not key:
            return
        lang = LANGUAGES[key]

        if lang["script"].search(message.content):
            target = "en"  # anyone writing Korean -> English
        elif message.author.id == self.owner_id:
            target = lang["code"]  # owner writing English -> Korean
        else:
            return  # someone else writing English: nothing to do

        if self.session is None or self.session.closed:
            self.session = aiohttp.ClientSession()
        try:
            text = await google_translate(self.session, message.content, target)
        except Exception as e:
            log.error("Translator: translation failed: %s", e)
            return

        if not text or text == message.content.strip():
            return

        try:
            await message.reply(
                text,
                mention_author=False,
                allowed_mentions=discord.AllowedMentions.none(),  # never ping anyone
            )
        except discord.HTTPException as e:
            log.error("Translator: could not reply in channel %s: %s", message.channel.id, e)


def setup_translator(bot: commands.Bot, owner_id: int, guild_id: int | None) -> discord.Object | None:
    """Add /translate and the message listener to the bot.

    Returns the server the command is registered to, so the caller can sync it
    there (instant); None means it was added globally.
    """
    translator = Translator(owner_id, guild_id)
    guild = discord.Object(guild_id) if guild_id else None

    @app_commands.command(name="translate", description="Toggle auto-translation for this server on or off")
    @app_commands.describe(language="Language to translate your messages into")
    @app_commands.choices(language=[
        app_commands.Choice(name=lang["name"], value=key) for key, lang in LANGUAGES.items()
    ])
    async def translate(interaction: discord.Interaction, language: app_commands.Choice[str]):
        await translator.toggle(interaction, language)

    bot.tree.add_command(translate, guild=guild)
    bot.add_listener(translator.on_message, "on_message")
    bot.translator = translator
    if translator.active:
        log.info("Translator: on for server(s) %s", ", ".join(f"{g} ({k})" for g, k in translator.active.items()))
    return guild
