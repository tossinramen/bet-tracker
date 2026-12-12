"""Auto-translation bot (English <-> Korean).

Runs as its own Discord bot (separate token) inside the bet tracker's process.
Started from main.py via start_translator(); does nothing if TRANSLATOR_TOKEN is unset.

/translate <language> toggles translation in a channel (owner only). While on:
  - the owner's English messages get a reply in the chosen language
  - anyone's messages in that language get a reply in English
"""
import asyncio
import logging
import os
import re

import aiohttp
import discord
from discord import app_commands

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


async def google_translate(session: aiohttp.ClientSession, text: str, target: str) -> str:
    """Translate text with Google Translate's free web endpoint."""
    params = {"client": "gtx", "sl": "auto", "tl": target, "dt": "t", "q": text}
    async with session.get(GOOGLE_URL, params=params, timeout=aiohttp.ClientTimeout(total=10)) as resp:
        resp.raise_for_status()
        data = await resp.json(content_type=None)
    return "".join(part[0] for part in data[0] if part and part[0]).strip()


class TranslatorBot(discord.Client):
    def __init__(self, owner_id: int, guild_id: int | None):
        intents = discord.Intents.default()
        intents.message_content = True  # also enable in the Developer Portal (Bot tab)
        super().__init__(intents=intents, max_messages=None)
        self.owner_id = owner_id
        self.guild_id = guild_id
        self.tree = app_commands.CommandTree(self)
        self.active: dict[int, str] = {}  # channel_id -> language key
        self.session: aiohttp.ClientSession | None = None
        self._register_commands()

    def _register_commands(self):
        @app_commands.command(name="translate", description="Toggle auto-translation in this channel on or off")
        @app_commands.describe(language="Language to translate your messages into")
        @app_commands.choices(language=[
            app_commands.Choice(name=lang["name"], value=key) for key, lang in LANGUAGES.items()
        ])
        async def translate(interaction: discord.Interaction, language: app_commands.Choice[str]):
            if interaction.user.id != self.owner_id:
                return await interaction.response.send_message(
                    "Only the bot owner can use this command.", ephemeral=True
                )

            key = language.value
            name = LANGUAGES[key]["name"]
            channel_id = interaction.channel_id

            # Same language already on -> turn off. Otherwise turn on (or switch language).
            if self.active.get(channel_id) == key:
                del self.active[channel_id]
                await interaction.response.send_message("🔴 Translation **off** in this channel.")
            else:
                self.active[channel_id] = key
                await interaction.response.send_message(
                    f"🟢 Translation **on**: your English → {name}, everyone's {name} → English. "
                    f"Run `/translate {key}` again to turn it off."
                )

        self.tree.add_command(translate)

    async def setup_hook(self):
        self.session = aiohttp.ClientSession()
        if self.guild_id:
            guild = discord.Object(self.guild_id)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)  # instant in that server
        else:
            await self.tree.sync()
        log.info("Translator: synced /translate")

    async def close(self):
        if self.session:
            await self.session.close()
        await super().close()

    async def on_ready(self):
        log.info("Translator: logged in as %s", self.user)

    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.content.strip():
            return

        key = self.active.get(message.channel.id)
        if not key:
            return
        lang = LANGUAGES[key]

        if lang["script"].search(message.content):
            target = "en"  # anyone writing Korean -> English
        elif message.author.id == self.owner_id:
            target = lang["code"]  # owner writing English -> Korean
        else:
            return  # someone else writing English: nothing to do

        try:
            text = await google_translate(self.session, message.content, target)
        except Exception as e:
            log.error("Translator: translation failed: %s", e)
            return

        if not text or text == message.content.strip():
            return

        await message.reply(
            text,
            mention_author=False,
            allowed_mentions=discord.AllowedMentions.none(),  # never ping anyone
        )


def start_translator(owner_id: int) -> asyncio.Task | None:
    """Start the translator bot on the running event loop. Keep the returned task referenced."""
    token = os.getenv("TRANSLATOR_TOKEN", "").strip()
    if not token:
        log.info("Translator: TRANSLATOR_TOKEN not set, translator bot disabled.")
        return None

    guild_raw = os.getenv("TRANSLATOR_GUILD_ID", "").strip()
    client = TranslatorBot(owner_id, int(guild_raw) if guild_raw.isdigit() else None)

    async def runner():
        try:
            await client.start(token)
        except Exception:
            log.exception("Translator: bot stopped with an error")

    return asyncio.create_task(runner())
