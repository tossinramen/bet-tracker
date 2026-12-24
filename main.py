import asyncio
import collections
import datetime
import hashlib
import io
import json
import logging
import math
import os
import random
import re
import time
import uuid
from zoneinfo import ZoneInfo
import aiohttp
import discord
import requests
import websockets
from discord import app_commands, ui
from discord.app_commands import Choice, Range
from discord.ext import commands, tasks
from dotenv import load_dotenv
import concurrent.futures
import traceback

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MaxNLocator

from translator.translator_bot import setup_translator

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler()] 
)
log = logging.getLogger(__name__)


token: str = os.getenv("DISCORD_TOKEN", "")
POLY_CHANNEL_ID: int = int(os.getenv("CHANNEL_ID", "0"))
POLL_INTERVAL: float = 2.0 


intents = discord.Intents.default()
intents.reactions = True
intents.members = True
intents.message_content = True
TRANSLATOR_GUILD_ID: int | None = int(os.getenv("TRANSLATOR_GUILD_ID", "0") or 0) or None




TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "")
TARGET_GUILD_ID: int = int(os.getenv("TARGET_GUILD_ID", "502028081121329153"))

async def send_to_telegram(text: str):
    """Fires a formatted HTML message to the designated Telegram group."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
        
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload) as resp:
                if resp.status != 200:
                    log.error(f"Telegram API Error: {await resp.text()}")
    except Exception as e:
        log.error(f"Failed to send to Telegram: {e}")

BOT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BOT_DIR, "data")
DATA_FILE_NAMES = (
    "bets.json", "whale-track.json", "subs.json", "join_roles.json", "sunshine_results.json",
    "nba_injury_posts.json", "nba_injury_snapshot.json", "nba_top20_posts.json", "translator_state.json",
)
os.makedirs(DATA_DIR, exist_ok=True)
for _name in DATA_FILE_NAMES:
    _old, _new = os.path.join(BOT_DIR, _name), os.path.join(DATA_DIR, _name)
    if os.path.exists(_old) and not os.path.exists(_new):
        os.replace(_old, _new)

DATA_FILE = os.path.join(DATA_DIR, "bets.json")

SPORTS_LIST = [
    "League", "Basketball", "CS2", "Val", "Dota", "American Football", "Tennis", "MMA",
    "Cricket", "Baseball", "Soccer", "Hockey", "Kalshi/Poly Trades",
    "COD", "Table Tennis", "Badminton", "Volleyball", "Rugby",
    "Boxing", "Darts", "Electronic Sports", "Mixed Parlay",
    "Golf", "Rainbow 6", "Other"
]


_wallets_raw = os.getenv("TRACKED_WALLETS", "")
TRACKED_WALLETS: list[str] = [w.strip() for w in _wallets_raw.split(",") if w.strip()]

_wallet_names_raw = os.getenv("WALLET_NAMES", "")
WALLET_NAMES: dict[str, str] = {}
for _entry in _wallet_names_raw.split(","):
    if ":" in _entry:
        _addr, _name = _entry.strip().split(":", 1)
        _addr = _addr.strip()
        _name = _name.strip()
        WALLET_NAMES[_addr] = _name
        WALLET_NAMES[_addr.lower()] = _name

POLYMARKET_API = "https://data-api.polymarket.com/v2/activity"  
POLYMARKET_MARKET_URL = "https://polymarket.com/event/{slug}"
GAMMA_API = "https://gamma-api.polymarket.com/markets"
WHALE_TRACK_FILE = os.path.join(DATA_DIR, "whale-track.json")


POLYMARKET_CTF_EXCHANGE = "0x4bFb41d5B3570DeFd03C39a9A4D8dE6Bd8B8982E"
POLYMARKET_NEG_RISK_EXCHANGE = "0xC5d563A36AE78145C45a50134d48A1215220f80a"
POLYMARKET_CTF_EXCHANGE_V2 = "0xE111180000d2663c0091e4f400237545B87b996B"
POLYMARKET_V2_EXCHANGES = [
    POLYMARKET_CTF_EXCHANGE_V2,
    "0xe2222d279d744050d28e00520010520000310f59",
    "0xe3333700ca9d93003f00f0f71f8515005f6c00aa",
]
POLYMARKET_V2_EXCHANGES_LOWER = {a.lower() for a in POLYMARKET_V2_EXCHANGES}
POLYGON_RPC_WS_URL: str = os.getenv("POLYGON_RPC_WS_URL", "").strip()

POLYGON_RPC_HTTP_URL: str = (
    POLYGON_RPC_WS_URL.replace("wss://", "https://").replace("ws://", "http://")
    if POLYGON_RPC_WS_URL else ""
)
POLYGON_PUBLIC_RPC_URL = os.getenv("POLYGON_PUBLIC_RPC_URL", "").strip() or "https://polygon-bor-rpc.publicnode.com"
RPC_BACKFILL_INTERVAL: float = float(os.getenv("RPC_BACKFILL_INTERVAL", "30"))
RPC_BACKFILL_BLOCKS: int = int(os.getenv("RPC_BACKFILL_BLOCKS", "40"))


ORDER_FILLED_TOPIC: str = "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6"
ORDER_FILLED_V2_TOPIC: str = "0xd543adfd945773f1a62f74f0ee55a5e3b9b1a28262980ba90b1a89f2ea84d8ee"


_ORDER_TUPLE = (
    "(uint256,address,address,address,uint256,uint256,uint256,"
    "uint256,uint256,uint256,uint8,uint8,bytes)"
)


_MATCH_ORDERS_SEL = "0f0c055b"
_FILL_ORDER_SEL   = "729aaf39"
_FILL_ORDERS_SEL  = "98eff667"

last_seen: dict[str, str] = {}             
rpc_detections: dict[str, list[str]] = {}  
alerted_trades: set[str] = set()          
_decoded_negrisk_txs: set[str] = set()     
_token_id_cache: dict[str, dict] = {}      
rpc_scheduled_alerts: set[str] = set()     
alerted_wallet_txs: set[str] = set()       
rpc_alerted_txs: set[str] = set()          

SECRET_PASSCODE: str = os.getenv("SECRET_PASSCODE", "").strip()
secret_subscribers: set[int] = set()

GODMODE_WALLET: str = os.getenv("GODMODE_WALLET", "")
_godmode_added_wallets_raw = os.getenv("GODMODE_ADDED_WALLETS", "")
GODMODE_ADDED_WALLETS: list[str] = [
    w.strip() for w in _godmode_added_wallets_raw.split(",") if w.strip()
]
GODMODE_WALLETS: list[str] = []
for _wallet in [GODMODE_WALLET, *GODMODE_ADDED_WALLETS]:
    if _wallet and _wallet.lower() not in {w.lower() for w in GODMODE_WALLETS}:
        GODMODE_WALLETS.append(_wallet)

HADES_WALLET: str = os.getenv("HADES_WALLET", "")
if HADES_WALLET:
    WALLET_NAMES.setdefault(HADES_WALLET.lower(), "karlanthonytowns")

PEDRO_WALLET: str = os.getenv("PEDRO_WALLET", "0xB19a070c65A28f2C7C6E6C81949304988C7C28Bd")
PEDRO_PASSCODE: str = os.getenv("PEDRO_PASSCODE", "").strip()
PEDRO_GUILD_ID: int = int(os.getenv("PEDRO_GUILD_ID", "1537931448734973962"))
PEDRO_CHANNEL_ID: int = int(os.getenv("PEDRO_CHANNEL_ID", "1547252135446708254"))

pedro_subscribers: set[int] = set()
if PEDRO_WALLET:
    WALLET_NAMES.setdefault(PEDRO_WALLET.lower(), "pedro")


VERITAS_GUILD_ID: int = 1571624620539248761
VERITAS_NAME = "Veritas"
_BOT_DIR = os.path.dirname(os.path.abspath(__file__))

VERITAS_AVATAR_PATHS = (
    os.path.join(_BOT_DIR, "assets", "veritas.png"),
    os.path.join(_BOT_DIR, "veritas.png"),
)

TRANSLATOR_BRAND_GUILD_ID = TRANSLATOR_GUILD_ID
TRANSLATOR_BRAND_NAME = "번역하다"
TRANSLATOR_AVATAR_PATHS = (
    os.path.join(_BOT_DIR, "assets", "cats.jpg"),
    os.path.join(_BOT_DIR, "cats.jpg"),
)


SUNSHINE_PASSCODE: str = os.getenv("SUNSHINE_PASSCODE", "").strip()
SUNSHINE_CHANNEL_ID = 1572521736568569968

SUNSHINE_QUIET_SECONDS = 60
sunshine_state = {"active": False}

SUNSHINE_RESULTS_FILE = os.path.join(DATA_DIR, "sunshine_results.json")

MODMAIL_SUPPORT_CHANNEL_ID = 1571631165742252052
MODMAIL_INBOX_CHANNEL_ID = 1572038988842270771
MODMAIL_COOLDOWN_SECONDS = 120

JOIN_ROLE_ID = 1571657448396427294
JOIN_ROLE_DAYS = 17
JOIN_ROLE_FILE = os.path.join(DATA_DIR, "join_roles.json")

VERIFY_MEMBER_ROLE_ID = 1572536450648383532
VERIFY_MIN_ACCOUNT_AGE_DAYS = 3
VERIFY_MAX_FAILS = 3
VERIFY_LOCKOUT_SECONDS = 600

RAID_JOIN_THRESHOLD = 10
RAID_JOIN_WINDOW_SECONDS = 60
RAID_CALM_MINUTES = 10
RAID_ALERT_CHANNEL_ID = 1572038988842270771

NBA_INJURY_CHANNEL_ID = 1584885136145645679
NBA_TZ = ZoneInfo("America/New_York")
NBA_DAILY_REPORT_TIME = datetime.time(12, 0, tzinfo=NBA_TZ)
NBA_PREGAME_MINUTES = 60
NBA_POSTED_FILE = os.path.join(DATA_DIR, "nba_injury_posts.json")
NBA_SNAPSHOT_FILE = os.path.join(DATA_DIR, "nba_injury_snapshot.json")
NBA_UPDATE_CHECK_MINUTES = 5
ESPN_NBA_SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
ESPN_NBA_INJURIES = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
# NBA Top 20 sims (lolmodel repo): posted an hour before the first tip, then kept current with injuries
NBA_TOP20_CHANNEL_ID = int(os.getenv("NBA_TOP20_CHANNEL_ID", "1571908193104302131"))
NBA_TOP20_URL = os.getenv("NBA_TOP20_URL", "https://lolmodel.vercel.app/nba_top20.json")
NBA_TOP20_PASSWORD = os.getenv("NBA_SIMS_PASSWORD", "").strip()
NBA_TOP20_FILE = os.path.join(DATA_DIR, "nba_top20_posts.json")
NBA_TOP_SHOWN = 5                                  # picks posted; the rest of the list are replacements
NBA_TOP20_REMOVE = {"out", "doubtful"}             # pulled from the list, next spare moves in
NBA_TOP20_WARN = {"questionable", "day-to-day"}    # kept, flagged, alerted once per status
NBA_FLOW_GUILD_ID = 1584884015004131411
NBA_FLOW_CHANNEL_ID = 1584884015612043317
NBA_FLOW_FILE = os.path.join(DATA_DIR, "nba_flow.json")
NBA_FLOW_FIRST_HOUR = 9
NBA_FLOW_MOVE_ALERT = 0.03
NBA_FLOW_CHECK_MINUTES = 1
NBA_FLOW_FINAL_MINUTES = 60
NBA_FLOW_FINAL_EVERY_MINUTES = 20
NBA_FLOW_HISTORY_DIR = os.path.join(DATA_DIR, "flow_history")
NBA_FLOW_RLM_SHARE = 0.65
NBA_FLOW_RLM_MOVE = 0.05
NBA_FLOW_RLM_MIN_BUYS = 2000
NBA_FLOW_BIG_BET = 1000
BET_SIGNAL_CHANNEL_ID = 1585281249038045327
BET_SIGNAL_MINUTES = 20
BET_SIGNAL_MOVE = 0.03
BET_SIGNAL_UNITS = {"nba": 1.0, "nhl": 1.0}
BET_SIGNAL_MONEY_SHARE = 0.60
BET_SIGNAL_FILE = os.path.join(DATA_DIR, "bet_signals.json")
BET_SIGNAL_GRADE_HOURS = 4
NBA_SIMS_URL = os.getenv("NBA_SIMS_URL", "https://lolmodel.vercel.app/nba_sims.json")
GAMMA_EVENTS_API = "https://gamma-api.polymarket.com/events"
POLYMARKET_TRADES_API = "https://data-api.polymarket.com/v2/trades"


SUB_ROLE_ID = 1571634846533685359
SUB_PRICE_USD = 39.99

SUB_PERIOD_DAYS = 30
SUB_REMIND_DAYS = 3
CRYPTO_INVOICE_MINUTES = 60

CRYPTO_LATE_GRACE_HOURS = 24

CRYPTO_AMOUNT_MIN_CENTS = 3990
CRYPTO_AMOUNT_MAX_CENTS = 4100
CRYPTO_MIN_CLAIM_CENTS = 3900
CRYPTO_NATIVE_MIN_RATIO = 0.97

CRYPTO_NETWORKS: dict[str, dict] = {
    "polygon": {
        "name": "Polygon", "kind": "evm", "block_time": 2, "confirmations": 5,
        "rpc": POLYGON_PUBLIC_RPC_URL,
        "explorer": "https://polygonscan.com/tx/",
        "tokens": {
            "USDT": ("0xc2132d05d31c914a87c6611c10748aeb04b58e8f", 6),
            "USDC": ("0x3c499c542cef5e3811e1192ce70d8cc03d5c3359", 6),
        },
        "native": ("POL", 18, "polygon-ecosystem-token"),
    },
    "ethereum": {
        "name": "Ethereum", "kind": "evm", "block_time": 12, "confirmations": 3,
        "rpc": os.getenv("ETHEREUM_RPC_URL", "").strip() or "https://ethereum-rpc.publicnode.com",
        "explorer": "https://etherscan.io/tx/",
        "tokens": {
            "USDT": ("0xdac17f958d2ee523a2206206994597c13d831ec7", 6),
            "USDC": ("0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48", 6),
        },
        "native": ("ETH", 18, "ethereum"),
        "note": "Ethereum network fees are usually $1–5.",
    },
    "bsc": {
        "name": "BSC", "kind": "evm", "block_time": 0.75, "confirmations": 5,
        "rpc": os.getenv("BSC_RPC_URL", "").strip() or "https://bsc-rpc.publicnode.com",
        "explorer": "https://bscscan.com/tx/",
        "tokens": {
            "USDT": ("0x55d398326f99059ff775485246999027b3197955", 18),
            "USDC": ("0x8ac76a51cc950d9822d68b83fe1ad97b32cd580d", 18),
        },
        "native": ("BNB", 18, "binancecoin"),
    },
    "solana": {
        "name": "Solana", "kind": "solana",
        "rpc": os.getenv("SOLANA_RPC_URL", "").strip() or "https://api.mainnet-beta.solana.com",
        "explorer": "https://solscan.io/tx/",
        "tokens": {
            "USDT": ("Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB", 6),
            "USDC": ("EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", 6),
        },
        "native": ("SOL", 9, "solana"),
    },
}


def _crypto_address_env(network: str, coin: str) -> str:
    value = os.getenv(f"CRYPTO_{network.upper()}_{coin}_ADDRESS", "").strip()
    if not value and network == "polygon" and coin in ("USDT", "USDC"):
        value = os.getenv(f"CRYPTO_{coin}_ADDRESS", "").strip()
    return value


CRYPTO_ADDRESSES: dict[tuple[str, str], str] = {
    (net, coin): addr
    for net, cfg in CRYPTO_NETWORKS.items()
    for coin in [*cfg["tokens"], cfg["native"][0]]
    if (addr := _crypto_address_env(net, coin))
}
ERC20_TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
CRYPTO_MAX_BLOCK_SPAN = 500
SUBS_FILE = os.path.join(DATA_DIR, "subs.json")


def _matching_wallet(wallets: list[str], wallet_lower: str) -> str | None:
    return next((w for w in wallets if w.lower() == wallet_lower), None)


def minimum_trade_usd(wallet: str) -> float:

    if PEDRO_WALLET and wallet.lower() == PEDRO_WALLET.lower():
        return 0.0
    return 100.0


def _topic_address(address: str) -> str:
    return "0x" + address.lower().removeprefix("0x").rjust(64, "0")



def convert_to_decimal(odds_input: float) -> float:
    if -100 < odds_input < 100:
        return round(odds_input, 2)
    if odds_input >= 100:
        return round((odds_input / 100) + 1, 2)
    if odds_input <= -100:
        return round((100 / abs(odds_input)) + 1, 2)
    return round(odds_input, 2)


def format_odds(odds_input: float) -> str:
    if -100 < odds_input < 100:
        if odds_input <= 1.0:
            return f"{odds_input}"
        if odds_input >= 2.0:
            ame = int((odds_input - 1) * 100)
            return f"{odds_input} (+{ame})"
        else:
            ame = int(-100 / (odds_input - 1))
            return f"{odds_input} ({ame})"
    decimal = convert_to_decimal(odds_input)
    sign = "+" if odds_input > 0 else ""
    return f"{decimal} ({sign}{int(odds_input)})"


def get_data() -> dict:
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            try:
                return json.load(f)
            except json.JSONDecodeError:
                return {}
    return {}


def save_data(data: dict) -> None:
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

def get_guild_tz(guild_id: int | str) -> ZoneInfo:
    """Fetches the custom timezone for a guild, defaulting to EST."""
    data = get_data()
    tz_str = data.get("__timezones__", {}).get(str(guild_id), "America/New_York")
    try:
        return ZoneInfo(tz_str)
    except Exception:
        return ZoneInfo("America/New_York")


PRIVATE_BETTOR_ID = 224917767474642946
PRIVATE_ROLE_GUILD_ID = 1432450864974532892
PRIVATE_VIEWER_ROLE_ID = 1533407444062175352
PRIVATE_BET_CHANNEL_ID = 1543350318945800293

SUPERUSER_ID = 213114196060143618

PRIVATE_DENIED = "🔒 That bettor's activity is private."


def is_private_bettor(user_id: int | str) -> bool:
    return str(user_id) == str(PRIVATE_BETTOR_ID)


def is_superuser(user_id: int | str) -> bool:
    return str(user_id) == str(SUPERUSER_ID)


def can_view_private(user) -> bool:
    """Whether `user` may see the private bettor's bets.

    Always true for the bettor themselves and the named exempt user; otherwise
    it takes the viewer role, held in the one guild that grants it.
    """
    try:
        uid = int(user.id)
    except (TypeError, ValueError, AttributeError):
        return False
    if uid in (PRIVATE_BETTOR_ID, SUPERUSER_ID):
        return True

    guild = getattr(user, "guild", None)
    if guild is None or guild.id != PRIVATE_ROLE_GUILD_ID:
        return False
    return any(r.id == PRIVATE_VIEWER_ROLE_ID for r in getattr(user, "roles", []))


def admin_or_superuser():
    """Admin-gated, but the superuser is never restricted."""
    async def predicate(interaction: discord.Interaction) -> bool:
        if is_superuser(interaction.user.id):
            return True
        if getattr(interaction.user, "guild_permissions", None) and interaction.user.guild_permissions.administrator:
            return True
        raise app_commands.MissingPermissions(["administrator"])

    return app_commands.check(predicate)


async def may_tail_private(guild: discord.Guild | None, user_id: int | str) -> bool:
    """Same rule as can_view_private, for an id with no Member object to hand.

    Used when fanning out tail DMs, so someone who tailed before the rule (or
    who has since lost the role) stops receiving them.
    """
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return False
    if uid in (PRIVATE_BETTOR_ID, SUPERUSER_ID):
        return True
    if guild is None or guild.id != PRIVATE_ROLE_GUILD_ID:
        return False

    member = guild.get_member(uid)
    if member is None:
        try:
            member = await guild.fetch_member(uid)
        except (discord.HTTPException, discord.NotFound):
            return False
    return any(r.id == PRIVATE_VIEWER_ROLE_ID for r in member.roles)


SETTLE_EMOJI = {
    "Win": "✅",
    "Loss": "❌",
    "Void": "⏹️",
    "Cashed Out": "💰",
}

TAIL_DM_MEMORY = 1000


def tail_entry_id(entry) -> str:
    """A tail entry is either a bare user id (every sport) or {"id", "sports"}."""
    if isinstance(entry, dict):
        return str(entry.get("id", ""))
    return str(entry)


def tail_entry_sports(entry) -> list[str]:
    """Sports this tailer asked for. An empty list means every sport."""
    if isinstance(entry, dict):
        return [str(sport) for sport in entry.get("sports", []) if sport]
    return []


def remember_tail_dms(bet_id: str, refs: list[list[int]]) -> None:
    """Record the DM slips sent to tailers so the result can be marked on them later."""
    if not refs:
        return
    data = get_data()
    store = data.setdefault("__tail_dms__", {})
    store[bet_id] = {"refs": refs}
    while len(store) > TAIL_DM_MEMORY:
        store.pop(next(iter(store)))
    save_data(data)


def forget_tail_dms(data: dict, bet_id: str) -> None:
    """Drop remembered DM slips for a bet that no longer exists. Caller saves."""
    data.get("__tail_dms__", {}).pop(bet_id, None)


async def mirror_settle_reaction(bet_id: str, status: str | None) -> None:
    """Mark the DM slips tailers received with how the bet was graded.

    Quieter than a second DM: the tailer just sees the slip they already have
    pick up a ✅/❌/⏹️/💰. Pass status=None to clear it when a bet reverts to
    Pending.
    """
    entry = get_data().get("__tail_dms__", {}).get(bet_id)
    if not entry:
        return

    previous = entry.get("emoji")
    emoji = SETTLE_EMOJI.get(status) if status else None
    if emoji == previous:
        return

    for ref in entry.get("refs", []):
        try:
            channel_id, message_id = int(ref[0]), int(ref[1])
        except (TypeError, ValueError, IndexError):
            continue

        dm = bot.get_partial_messageable(channel_id, type=discord.ChannelType.private)
        message = dm.get_partial_message(message_id)

        if previous:
            try:
                await message.remove_reaction(previous, bot.user)
            except Exception:
                pass
        if emoji:
            try:
                await message.add_reaction(emoji)
            except Exception:
                pass

    data = get_data()
    stored = data.get("__tail_dms__", {}).get(bet_id)
    if stored is not None:
        if emoji:
            stored["emoji"] = emoji
        else:
            stored.pop("emoji", None)
        save_data(data)


def remember_slip(user_key: str, bet_id: str, message) -> None:
    """Record where a bet's slip was posted so /pending can mark it when settled."""
    data = get_data()
    for b in data.get(user_key, []):
        if b["bet_id"] == bet_id:
            b["slip"] = [message.channel.id, message.id]
            save_data(data)
            return


async def mark_slip_reaction(user_key: str, bet_id: str, status: str | None) -> None:
    """React on the original slip with how the bet was graded, as the bot.

    Used when a bet is settled away from the slip (e.g. /pending), so the slip
    still shows the result. Pass status=None to clear it when a bet reverts to
    Pending. Bets posted before slips were remembered are skipped.
    """
    data = get_data()
    bet = next((b for b in data.get(user_key, []) if b["bet_id"] == bet_id), None)
    if not bet or not bet.get("slip"):
        return

    previous = bet.get("slip_emoji")
    emoji = SETTLE_EMOJI.get(status) if status else None
    if emoji == previous:
        return

    try:
        channel_id, message_id = int(bet["slip"][0]), int(bet["slip"][1])
    except (TypeError, ValueError, IndexError):
        return
    message = bot.get_partial_messageable(channel_id).get_partial_message(message_id)

    if previous:
        try:
            await message.remove_reaction(previous, bot.user)
        except Exception:
            pass
    if emoji:
        try:
            await message.add_reaction(emoji)
        except Exception:
            pass

    data = get_data()
    for b in data.get(user_key, []):
        if b["bet_id"] == bet_id:
            if emoji:
                b["slip_emoji"] = emoji
            else:
                b.pop("slip_emoji", None)
            save_data(data)
            break


def stamp_settled(bet: dict, guild_id: int | str) -> None:
    """Record when a bet was graded, so /serverpnl can plot P/L at the moment it
    was realised rather than at the moment the bet was placed."""
    bet["settled_at"] = datetime.datetime.now(get_guild_tz(guild_id)).isoformat()




def get_proxies() -> dict[str, str] | None:
    proxy_url = os.getenv("PROXY_URL", "").strip()
    if not proxy_url:
        log.warning("No PROXY_URL set — sending requests directly (may be geo-blocked).")
        return None
    return {"http": proxy_url, "https": proxy_url}


def rpc_endpoint_available() -> bool:
    """Return False for hard RPC provider failures so the WS loop does not spam retries."""
    if not POLYGON_RPC_HTTP_URL:
        return False

    try:
        resp = requests.post(
            POLYGON_RPC_HTTP_URL,
            json={"jsonrpc": "2.0", "id": 1, "method": "eth_blockNumber", "params": []},
            timeout=8,
        )
    except requests.exceptions.RequestException as exc:
        log.warning("Could not preflight Polygon RPC endpoint: %s", exc)
        return True

    if resp.status_code in (403, 429):
        log.error("Polygon RPC endpoint unavailable (%s): %s", resp.status_code, resp.text[:200])
        return False
    if resp.status_code >= 400:
        log.warning("Polygon RPC preflight returned HTTP %s: %s", resp.status_code, resp.text[:200])
    return True


def _decode_order_filled_v1_legacy(data_hex: str) -> dict | None:
    """
    Decode `data` for CTF Exchange v1 OrderFilled — 5 × uint256:
      makerAssetId, takerAssetId, making, taking, fee
    - makerAssetId == 0 → maker is BUYING (paying USDC, receiving outcome tokens)
    - makerAssetId != 0 → maker is SELLING (paying tokens, receiving USDC)
    All amounts are in 1e6 (USDC / CTF on Polygon).
    """
    try:
        from eth_abi import decode as _eth_decode
        data = bytes.fromhex(data_hex.removeprefix("0x"))
        maker_asset_id, taker_asset_id, making, taking, _fee = _eth_decode(
            ["uint256", "uint256", "uint256", "uint256", "uint256"], data
        )
        is_buy = maker_asset_id == 0
        token_id = taker_asset_id if is_buy else maker_asset_id
        usdc_raw = making if is_buy else taking
        share_raw = taking if is_buy else making
        if share_raw == 0 or token_id == 0:
            return None
        return {
            "token_id": str(token_id),
            "side": "BUY" if is_buy else "SELL",
            "price": round(usdc_raw / share_raw, 6),
            "size_shares": round(share_raw / 1e6, 4),
            "usd_value": round(usdc_raw / 1e6, 2),
        }
    except Exception:
        return None


def _decode_order_filled_v2(data_hex: str) -> dict | None:
    """
    Decode non-indexed `data` for CTF Exchange v2 OrderFilled (see ITrading.sol):
      Side side, tokenId, makerAmountFilled, takerAmountFilled, fee, builder, metadata
    V1 decoding must not be mixed with v2: first word is Side enum (BUY=0, SELL=1), second is tokenId —
    wrongly reading v2 as v1 made every SELL use token id 1 and show 'Unknown Market'.
    """
    try:
        from eth_abi import decode as _eth_decode
        data = bytes.fromhex(data_hex.removeprefix("0x"))
        side_word, token_id, maker_amt, taker_amt, _fee, _b, _m = _eth_decode(
            ["uint256", "uint256", "uint256", "uint256", "uint256", "bytes32", "bytes32"],
            data,
        )
        
        is_buy = int(side_word) == 0
        if maker_amt == 0:
            return None
        if is_buy:
            usdc_raw, share_raw = maker_amt, taker_amt
        else:
            share_raw, usdc_raw = maker_amt, taker_amt
        if share_raw == 0 or token_id == 0:
            return None
        return {
            "token_id": str(int(token_id)),
            "side": "BUY" if is_buy else "SELL",
            "price": round(usdc_raw / share_raw, 6),
            "size_shares": round(share_raw / 1e6, 4),
            "usd_value": round(usdc_raw / 1e6, 2),
        }
    except Exception:
        return None


def decode_order_filled_data(data_hex: str, event_topic0: str | None = None) -> dict | None:
    """
    Decode OrderFilled `data` for v1 legacy or v2 exchange (branch on event signature topic).

    Passing `event_topic0` is required when listening to POLYMARKET_CTF_EXCHANGE_V2 —
    omitting defaults to legacy v1 layout.
    """
    t_norm = (event_topic0 or "").strip().lower()
    if not t_norm:
        return _decode_order_filled_v1_legacy(data_hex)
    if t_norm == ORDER_FILLED_V2_TOPIC.lower():
        return _decode_order_filled_v2(data_hex)
    return _decode_order_filled_v1_legacy(data_hex)


def _requests_get_maybe_direct(url: str, *, params: dict | None = None, timeout: int = 10) -> requests.Response:
    """Direct GET without proxy."""
    try:
        resp = requests.get(url, params=params or {}, timeout=timeout)
        resp.raise_for_status()
        return resp
    except requests.exceptions.RequestException as exc:
        log.warning("Polymarket HTTP error (%s): %s", url.split("/")[2], exc)
        raise exc


def _fetch_market_clob_by_token_id(token_id: str) -> dict | None:
    """
    Resolve market title/slug via CLOB HTTP when Gamma returns nothing
    (e.g. degraded market discovery). RPC only supplies the token id; this
    does not replace the chain listener.
    """
    try:
        book_r = _requests_get_maybe_direct(
            "https://clob.polymarket.com/book",
            params={"token_id": str(token_id)},
            timeout=10,
        )
        book_r.raise_for_status()
        condition = (book_r.json() or {}).get("market")
        if not condition:
            return None
        m_r = _requests_get_maybe_direct(
            f"https://clob.polymarket.com/markets/{condition}",
            timeout=10,
        )
        m_r.raise_for_status()
        rm = m_r.json() or {}
        outcome_name = ""
        for tok in rm.get("tokens") or []:
            if str(tok.get("token_id")) == str(token_id):
                outcome_name = str(tok.get("outcome", ""))
                break
        slug = rm.get("market_slug") or ""
        return {
            "title": rm.get("question") or rm.get("groupItemTitle", "") or "Unknown",
            "slug": slug,
            "event_slug": rm.get("eventSlug") or "",
            "outcome": outcome_name,
        }
    except Exception as exc:
        log.debug("CLOB fallback failed for token %s…: %s", token_id[:12], exc)
        return None


def fetch_market_by_token_id(token_id: str) -> dict | None:
    """
    Return market metadata for a CTF token ID. Results are cached forever
    (market titles and slugs never change after creation).
    Tries Gamma first, then CLOB if Gamma returns no rows (Polymarket outages).
    """
    if token_id in _token_id_cache:
        return _token_id_cache[token_id]
    info: dict | None = None
    try:
        resp = _requests_get_maybe_direct(
            GAMMA_API,
            params={"clob_token_ids": token_id},
            timeout=8,
        )
        resp.raise_for_status()
        markets = resp.json()
        if isinstance(markets, list) and markets:
            market = markets[0]
            token_ids_raw = market.get("clobTokenIds", "[]")
            token_ids = json.loads(token_ids_raw) if isinstance(token_ids_raw, str) else token_ids_raw
            outcomes_raw = market.get("outcomes", "[]")
            outcomes = json.loads(outcomes_raw) if isinstance(outcomes_raw, str) else outcomes_raw
            outcome_name = ""
            for i, tid in enumerate(token_ids):
                if str(tid) == token_id:
                    outcome_name = outcomes[i] if i < len(outcomes) else ""
                    break
            info = {
                "title": market.get("question") or market.get("groupItemTitle", "Unknown"),
                "slug": market.get("slug", ""),
                "event_slug": market.get("eventSlug", ""),
                "outcome": outcome_name,
            }
    except Exception as exc:
        log.warning("Gamma lookup failed for token %s…: %s", token_id[:12], exc)

    if info is None:
        info = _fetch_market_clob_by_token_id(token_id)
        if info:
            log.info("Resolved token %s… via CLOB (Gamma empty or failed)", token_id[:12])

    if info:
        _token_id_cache[token_id] = info
    else:
        log.warning("No market metadata for token %s… (Gamma + CLOB)", token_id[:12])
    return info


def _extract_makers_from_calldata(input_hex: str, all_wallets_lower: set[str]) -> list[str]:
    """
    Decode NegRisk/CTF exchange calldata and return any tracked wallet addresses
    found as order makers. Handles matchOrders, fillOrder, and fillOrders.
    Returns empty list on any decode failure.
    """
    try:
        from eth_abi import decode as _eth_decode  
        if not input_hex or len(input_hex) < 10:
            return []
        data = bytes.fromhex(input_hex.removeprefix("0x"))
        selector = data[:4].hex()
        calldata = data[4:]

        
        _ORDER_T = f"(uint256,address,address,address,uint256,uint256,uint256,uint256,uint256,uint256,uint8,uint8,bytes)"
        found: list[str] = []

        if selector == _MATCH_ORDERS_SEL:
            decoded = _eth_decode([f"{_ORDER_T}", f"{_ORDER_T}[]", "uint256", "uint256[]"], calldata)
            candidates = [decoded[0]] + list(decoded[1])  
        elif selector == _FILL_ORDER_SEL:
            decoded = _eth_decode([f"{_ORDER_T}", "uint256"], calldata)
            candidates = [decoded[0]]
        elif selector == _FILL_ORDERS_SEL:
            decoded = _eth_decode([f"{_ORDER_T}[]", "uint256[]"], calldata)
            candidates = list(decoded[0])
        else:
            return []

        for order_tuple in candidates:
            addr = order_tuple[1].lower()  
            if addr in all_wallets_lower:
                found.append(addr)
        return found
    except Exception:
        return []


async def _fetch_tx_input(tx_hash: str) -> str:
    """Fetch raw transaction calldata via Polygon RPC HTTP (eth_getTransactionByHash)."""
    if not POLYGON_RPC_HTTP_URL:
        return ""
    try:
        payload = {
            "jsonrpc": "2.0", "id": 1,
            "method": "eth_getTransactionByHash",
            "params": [tx_hash],
        }
        resp = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: requests.post(POLYGON_RPC_HTTP_URL, json=payload, timeout=5),
        )
        result = resp.json().get("result") or {}
        return result.get("input", "")
    except Exception as exc:
        log.debug("Failed to fetch tx %s: %s", tx_hash[:18], exc)
        return ""


def _decode_negrisk_orders_with_info(
    input_hex: str,
    all_wallets_lower: set[str],
) -> list[tuple[str, dict]]:
    """
    Decode NegRisk/CTF exchange calldata and return [(wallet_lower, trade_info), ...]
    for any tracked wallet found as an order maker.
    trade_info contains {token_id, side, price, size_shares, usd_value}.
    """
    try:
        from eth_abi import decode as _eth_decode
        if not input_hex or len(input_hex) < 10:
            return []
        data = bytes.fromhex(input_hex.removeprefix("0x"))
        selector = data[:4].hex()
        calldata = data[4:]
        _OT = "(uint256,address,address,address,uint256,uint256,uint256,uint256,uint256,uint256,uint8,uint8,bytes)"

        results: list[tuple[str, dict]] = []

        def _order_trade_info(order_tuple: tuple, fill_amount: int | None = None) -> dict | None:
           
            token_id     = order_tuple[4]
            maker_amount = order_tuple[5]  
            taker_amount = order_tuple[6] 
            side_int     = order_tuple[10]  
            if maker_amount == 0 or taker_amount == 0:
                return None
            is_buy = side_int == 0
            
            price = (maker_amount / taker_amount) if is_buy else (taker_amount / maker_amount)
            
            actual_fill = fill_amount if fill_amount is not None else maker_amount
            size_shares = (actual_fill / price / 1e6) if is_buy else (actual_fill / 1e6)
            usd_value   = (actual_fill / 1e6) if is_buy else (actual_fill * price / 1e6)
            return {
                "token_id": str(token_id),
                "side": "BUY" if is_buy else "SELL",
                "price": round(price, 6),
                "size_shares": round(size_shares, 4),
                "usd_value": round(usd_value, 2),
            }

        if selector == _MATCH_ORDERS_SEL:
            decoded = _eth_decode([f"{_OT}", f"{_OT}[]", "uint256", "uint256[]"], calldata)
            taker_order, maker_orders, taker_fill, maker_fills = decoded
            candidates = [(taker_order, taker_fill)] + [
                (mo, mf) for mo, mf in zip(maker_orders, maker_fills)
            ]
        elif selector == _FILL_ORDER_SEL:
            decoded = _eth_decode([f"{_OT}", "uint256"], calldata)
            candidates = [(decoded[0], decoded[1])]
        elif selector == _FILL_ORDERS_SEL:
            decoded = _eth_decode([f"{_OT}[]", "uint256[]"], calldata)
            candidates = list(zip(decoded[0], decoded[1]))
        else:
            return []

        for order_tuple, fill in candidates:
            addr = order_tuple[1].lower()  
            if addr in all_wallets_lower:
                info = _order_trade_info(order_tuple, fill)
                if info:
                    results.append((addr, info))
        return results
    except Exception:
        return []


async def _check_negrisk_calldata(
    tx_hash: str,
    all_wallets_lower: set[str],
    godmode_lowers: set[str],
    hades_lower: str,
) -> None:
    """
    For a NegRisk OrderFilled event, fetch the tx calldata and decode it to find
    any tracked wallet address used as an order maker.
    """
    input_hex = await _fetch_tx_input(tx_hash)
    if not input_hex:
        return
    found = _decode_negrisk_orders_with_info(input_hex, all_wallets_lower)
    if not found:
        return

    rpc_ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
    for wallet_lower, trade_info in found:
        rpc_detections.setdefault(wallet_lower, []).append(rpc_ts)
        log.info("RPC [NegRisk calldata] detected %s… (tx: %s…)", wallet_lower[:10], tx_hash[:18])
        wallet = next((w for w in TRACKED_WALLETS if w.lower() == wallet_lower), None)
        subs = secret_subscribers
        if wallet is None and wallet_lower in godmode_lowers:
            wallet = _matching_wallet(GODMODE_WALLETS, wallet_lower)
        if wallet is None and hades_lower == wallet_lower:
            wallet = HADES_WALLET
        if wallet is None and PEDRO_WALLET and PEDRO_WALLET.lower() == wallet_lower:
            wallet = PEDRO_WALLET
            subs = pedro_subscribers
        if wallet:
            if tx_hash not in rpc_alerted_txs:
                market_info = await asyncio.get_event_loop().run_in_executor(
                    None, fetch_market_by_token_id, trade_info["token_id"]
                )
                await rpc_notify(wallet, subs, tx_hash, trade_info, market_info)
            asyncio.create_task(check_and_alert(wallet, subs))


def _v1_trade_shape(row: dict) -> dict:
    """Data API v2 rows use snake_case; the alert code was written for v1's names."""
    return {**row, "transactionHash": row.get("transaction_hash", ""), "asset": row.get("token_id", "")}


def fetch_recent_trades(wallet: str) -> list[dict]:
    params = {"user": wallet, "type": "TRADE", "limit": 5}
    try:
        resp = requests.get(POLYMARKET_API, params=params, timeout=15)
        if resp.status_code == 403:
            log.error("403 Forbidden for wallet %s — IP may be geo-blocked.", wallet)
            return []
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, dict) and "data" in data:
            return [_v1_trade_shape(row) for row in data["data"]]
        log.warning("Unexpected API response shape for %s: %s", wallet, type(data))
        return []
    except requests.exceptions.RequestException as exc:
        log.error("API request failed for wallet %s: %s", wallet, exc)
    return []


def fetch_trades_since(wallet: str, start_ts: int, max_pages: int = 5) -> list[dict]:
    """Every trade the wallet made since start_ts (epoch seconds), newest first."""
    rows: list[dict] = []
    cursor = None
    for _ in range(max_pages):
        params = {"user": wallet, "type": "TRADE", "start": start_ts, "limit": 500}
        if cursor:
            params["cursor"] = cursor
        resp = requests.get(POLYMARKET_API, params=params, timeout=15)
        resp.raise_for_status()
        body = resp.json()
        rows.extend(_v1_trade_shape(row) for row in body.get("data", []))
        cursor = (body.get("pagination") or {}).get("next_cursor")
        if not cursor:
            break
    return rows


def fetch_current_price(slug: str, outcome: str) -> float | None:
    """Fetch the live market price for a specific outcome from the Gamma API."""
    if not slug:
        return None
    try:
        resp = requests.get(GAMMA_API, params={"slug": slug}, timeout=10)
        resp.raise_for_status()
        markets = resp.json()
        if not markets:
            return None
        market = markets[0]
        outcomes_raw = market.get("outcomes", "[]")
        prices_raw = market.get("outcomePrices", "[]")
        outcomes_list = json.loads(outcomes_raw) if isinstance(outcomes_raw, str) else outcomes_raw
        prices_list = json.loads(prices_raw) if isinstance(prices_raw, str) else prices_raw
        outcome_lower = outcome.lower()
        for o, p in zip(outcomes_list, prices_list):
            if str(o).lower() == outcome_lower:
                return round(float(p), 4)
        return None
    except Exception as exc:
        log.warning("Could not fetch current price for slug '%s': %s", slug, exc)
        return None


def save_whale_track(entry: dict) -> None:
    """Append a whale trade entry to whale-track.json."""
    if os.path.exists(WHALE_TRACK_FILE):
        try:
            with open(WHALE_TRACK_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except json.JSONDecodeError:
            data = []
    else:
        data = []
    if not isinstance(data, list):
        data = []
    data.append(entry)
    with open(WHALE_TRACK_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def build_poly_embed(wallet: str, trade: dict) -> discord.Embed:
    trader_name = WALLET_NAMES.get(wallet.lower()) or WALLET_NAMES.get(wallet) or f"{wallet[:6]}…{wallet[-4:]}"
    side_raw: str = str(trade.get("side", "unknown")).upper()

    colour_map = {"BUY": discord.Colour.green(), "SELL": discord.Colour.red()}
    colour = colour_map.get(side_raw, discord.Colour.greyple())

    title: str = trade.get("title") or trade.get("market", "Unknown Market")
    slug: str = trade.get("slug", "")
    size: float = float(trade.get("size") or trade.get("amount") or 0)
    price: float = float(trade.get("price") or 0)
    outcome: str = trade.get("outcome") or trade.get("outcomeName") or "—"
    ts_raw = trade.get("timestamp") or trade.get("createdAt") or ""

    try:
        if isinstance(ts_raw, (int, float)) or str(ts_raw).isdigit():
            dt = datetime.datetime.fromtimestamp(int(ts_raw), datetime.timezone.utc)
        else:
            dt = datetime.datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
        ts_display = dt.strftime("%Y-%m-%d %H:%M:%S UTC")
    except (ValueError, AttributeError, OSError):
        ts_display = str(ts_raw) or "Unknown"

    decimal_odds = round(1 / price, 2) if price > 0 else 0
    price_display = f"${price:.2f} ({decimal_odds})"

    market_url = POLYMARKET_MARKET_URL.format(slug=slug) if slug else "https://polymarket.com"

    embed = discord.Embed(
        title=f"🟢 BUY — {title}",
        url=market_url,
        colour=colour,
        timestamp=datetime.datetime.now(tz=datetime.timezone.utc),
    )
    embed.add_field(name="Trader", value=f"`{trader_name}`", inline=True)
    embed.add_field(name="Side", value=side_raw, inline=True)
    embed.add_field(name="Outcome", value=outcome, inline=True)
    embed.add_field(name="Size (shares)", value=f"{size:,.4f}", inline=True)
    embed.add_field(name="Price", value=price_display, inline=True)
    embed.add_field(name="Value (USD)", value=f"${size * price:,.2f}", inline=True)
    embed.add_field(name="Time", value=ts_display, inline=False)
    if slug:
        embed.add_field(name="Market Link", value=f"[View on Polymarket]({market_url})", inline=False)
    embed.set_footer(text=f"Full wallet: {wallet}")
    return embed


async def rpc_notify(
    wallet: str,
    subscribers: set[int],
    tx_hash: str,
    trade_info: dict,
    market_info: dict | None,
) -> None:
    """
    Send an instant Discord DM using RPC-decoded trade data (~2s after on-chain).
    Does NOT wait for REST — all data comes from the blockchain event itself.
    """
    if trade_info.get("usd_value", 0) < minimum_trade_usd(wallet):
        sunshine_on_fill(wallet, token_id=trade_info.get("token_id", ""), side=trade_info.get("side", ""), tx_hash=tx_hash)
        return

    whale_name = WALLET_NAMES.get(wallet.lower()) or WALLET_NAMES.get(wallet) or f"{wallet[:6]}…{wallet[-4:]}"
    side      = trade_info.get("side", "?")
    price     = trade_info.get("price", 0)
    size_sh   = trade_info.get("size_shares", 0)
    usd_value = trade_info.get("usd_value", 0)

    title   = (market_info or {}).get("title", "Unknown Market")
    outcome = (market_info or {}).get("outcome", "")
    slug    = (market_info or {}).get("event_slug") or (market_info or {}).get("slug", "")

    decimal_odds = round(1 / price, 2) if price and price > 0 else 0.0

    color = 0x00FF88 if side == "BUY" else 0xFF4444
    embed = discord.Embed(title=f"⚡ Instant Trade — {whale_name}", color=color)
    embed.add_field(name="Market",   value=title, inline=False)
    if outcome:
        embed.add_field(name="Outcome", value=outcome, inline=True)
    embed.add_field(name="Side",  value="🟢 BUY" if side == "BUY" else "🔴 SELL", inline=True)
    embed.add_field(name="Price", value=f"`${price:.4f} ({decimal_odds})`", inline=True)
    embed.add_field(name="Size",  value=f"{size_sh:,.2f} shares", inline=True)
    embed.add_field(name="Value", value=f"${usd_value:,.2f}", inline=True)

    rpc_alerted_txs.add(tx_hash)
    log.info("⚡ RPC instant alert — %s | %s %s @ %.4f ($%.2f)", whale_name, side, outcome or title[:30], price, usd_value)
    sunshine_on_fill(wallet, token_id=trade_info.get("token_id", ""), side=side, tx_hash=tx_hash, alert_embed=embed)

   
    for user_id in list(subscribers):
        try:
            user = await bot.fetch_user(user_id)
            await user.send(embed=embed)
        except discord.Forbidden:
            log.warning("Failed instant DM user %d: DMs closed or blocked.", user_id)
        except Exception as exc:
            log.error("Failed instant DM user %d: %s", user_id, exc)

    if POLY_CHANNEL_ID and wallet in TRACKED_WALLETS:
        channel = bot.get_channel(POLY_CHANNEL_ID)
        if channel:
            try:
                await channel.send(embed=embed)
            except discord.HTTPException as exc:
                log.error("Failed instant channel send: %s", exc)

    await broadcast_pedro_to_channels(embed, wallet)


async def _rpc_instant_notify(
    wallet: str,
    subscribers: set[int],
    tx_hash: str,
    event_data_hex: str,
    event_topic0: str | None = None,
) -> None:
    """
    Spawned as a task from the RPC listener on a direct wallet match.
    Decodes the event data, fetches market info (cached), and sends the DM.
    """
    trade_info = decode_order_filled_data(event_data_hex, event_topic0)
    if not trade_info:
        return
    market_info = await asyncio.get_event_loop().run_in_executor(
        None, fetch_market_by_token_id, trade_info["token_id"]
    )
    await rpc_notify(wallet, subscribers, tx_hash, trade_info, market_info)


async def _handle_rpc_log_event(
    log_event: dict,
    all_wallets_lower: set[str],
    godmode_lowers: set[str],
    hades_lower: str,
) -> bool:
    topics = log_event.get("topics", [])
    if len(topics) < 4:
        return False

    maker = ("0x" + topics[2][-40:]).lower()
    taker = ("0x" + topics[3][-40:]).lower()
    tx_hash = log_event.get("transactionHash", "?")
    contract = log_event.get("address", "?").lower()
    rpc_ts = datetime.datetime.now(datetime.timezone.utc).isoformat()

    matched = False
    for wallet_lower in all_wallets_lower:
        if contract in POLYMARKET_V2_EXCHANGES_LOWER and wallet_lower != maker:
            continue
        if wallet_lower not in (maker, taker):
            continue

        matched = True
        alert_key = f"{tx_hash}:{wallet_lower}"
        if alert_key in rpc_scheduled_alerts or alert_key in alerted_wallet_txs:
            continue
        rpc_scheduled_alerts.add(alert_key)
        alerted_wallet_txs.add(alert_key)
        rpc_detections.setdefault(wallet_lower, []).append(rpc_ts)
        log.info("RPC detected trade for %s… (tx: %s…)", wallet_lower[:10], tx_hash[:18])

        wallet = next((w for w in TRACKED_WALLETS if w.lower() == wallet_lower), None)
        subs = secret_subscribers
        if wallet is None and wallet_lower in godmode_lowers:
            wallet = _matching_wallet(GODMODE_WALLETS, wallet_lower)
        if wallet is None and hades_lower == wallet_lower:
            wallet = HADES_WALLET
        if wallet is None and PEDRO_WALLET and PEDRO_WALLET.lower() == wallet_lower:
            wallet = PEDRO_WALLET
            subs = pedro_subscribers

        if wallet:
            if tx_hash not in rpc_alerted_txs:
                asyncio.create_task(_rpc_instant_notify(
                    wallet, subs, tx_hash,
                    log_event.get("data", ""),
                    topics[0] if topics else "",
                ))
            asyncio.create_task(check_and_alert(wallet, subs))

    if not matched and "c5d5" in contract and tx_hash not in _decoded_negrisk_txs:
        _decoded_negrisk_txs.add(tx_hash)
        asyncio.create_task(
            _check_negrisk_calldata(tx_hash, all_wallets_lower, godmode_lowers, hades_lower)
        )

    return matched


def _rpc_post(payload: dict, timeout: int = 8) -> dict:
    """Wide eth_getLogs searches for the backfill. Uses the public RPC: Alchemy's free
    plan rejects log searches over more than 10 blocks."""
    try:
        resp = requests.post(POLYGON_PUBLIC_RPC_URL, json=payload, timeout=timeout)
        return resp.json()
    except Exception as exc:
        log.debug("Polygon RPC HTTP request failed: %s", exc)
        return {}


async def rpc_backfill_loop(
    log_filters: list[dict],
    all_wallets_lower: set[str],
    godmode_lowers: set[str],
    hades_lower: str,
) -> None:
    """
    Low-volume safety net for occasional WebSocket misses.
    Checks only wallet-filtered exchange logs over the last few blocks.
    """
    start_block: int | None = None
    while True:
        await asyncio.sleep(RPC_BACKFILL_INTERVAL)
        try:
            block_resp = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: _rpc_post({
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "eth_blockNumber",
                    "params": [],
                }),
            )
            latest_hex = block_resp.get("result")
            if not latest_hex:
                continue
            latest_block = int(latest_hex, 16)
            if start_block is None:
                start_block = latest_block
            from_block = max(0, latest_block - RPC_BACKFILL_BLOCKS)
            from_block = max(from_block, start_block)

            for idx, base_filter in enumerate(log_filters, start=1):
                log_filter = {
                    **base_filter,
                    "fromBlock": hex(from_block),
                    "toBlock": "latest",
                }
                logs_resp = await asyncio.get_event_loop().run_in_executor(
                    None,
                    lambda f=log_filter, i=idx: _rpc_post({
                        "jsonrpc": "2.0",
                        "id": i,
                        "method": "eth_getLogs",
                        "params": [f],
                    }),
                )
                for log_event in logs_resp.get("result") or []:
                    await _handle_rpc_log_event(
                        log_event,
                        all_wallets_lower,
                        godmode_lowers,
                        hades_lower,
                    )
        except Exception as exc:
            log.debug("RPC backfill loop error: %s", exc)


async def check_and_alert(wallet: str, subscribers: set[int]) -> None:
    """Fetch recent trades for a wallet and alert subscribers to any new ones."""
    prev_ts = last_seen.get(wallet, "")
    trades = await asyncio.get_event_loop().run_in_executor(None, fetch_recent_trades, wallet)
    if not trades:
        return

    new_trades = [
        t for t in trades
        if (ts := str(t.get("timestamp") or t.get("createdAt") or "")) and ts > prev_ts
    ]
    if not new_trades:
        return

    latest_ts = str(new_trades[0].get("timestamp") or new_trades[0].get("createdAt") or "")
    if latest_ts:
        last_seen[wallet] = latest_ts
    elif not prev_ts:
        last_seen[wallet] = "__initialised__"
        return

    now_utc = datetime.datetime.now(datetime.timezone.utc)

    for trade in reversed(new_trades):
        if str(trade.get("side", "")).upper() not in ("BUY", "SELL"):
            continue
        try:
            usd_value = float(trade.get("size") or 0) * float(trade.get("price") or 0)
        except (TypeError, ValueError):
            usd_value = 0.0
        if usd_value < minimum_trade_usd(wallet):
            sunshine_on_fill(wallet, token_id=str(trade.get("asset") or ""), side=str(trade.get("side", "")).upper(),
                             tx_hash=trade.get("transactionHash", ""))
            continue


        fingerprint = f"{wallet.lower()}_{trade.get('timestamp') or trade.get('createdAt') or ''}"
        if fingerprint in alerted_trades:
            continue
        alerted_trades.add(fingerprint)

        
        rpc_list = rpc_detections.get(wallet.lower(), [])
        rpc_at_iso: str | None = None
        while rpc_list:
            candidate = rpc_list[0]
            try:
                age_s = (now_utc - datetime.datetime.fromisoformat(candidate)).total_seconds()
                if age_s < 120:
                    rpc_at_iso = rpc_list.pop(0)
                    break
                else:
                    rpc_list.pop(0)  
            except Exception:
                rpc_list.pop(0)
        if not rpc_list:
            rpc_detections.pop(wallet.lower(), None)

        detected_by = "rpc" if rpc_at_iso else "rest_poll"
        rest_confirmed_at = now_utc.isoformat()
        rpc_to_rest_lag_s: float | None = None
        if rpc_at_iso:
            try:
                rpc_dt = datetime.datetime.fromisoformat(rpc_at_iso)
                rpc_to_rest_lag_s = round((now_utc - rpc_dt).total_seconds(), 2)
            except Exception:
                pass

        
        whale_price = float(trade.get("price") or 0)
        slug = trade.get("slug", "")
        outcome = trade.get("outcome") or trade.get("outcomeName") or ""

        current_price = await asyncio.get_event_loop().run_in_executor(
            None, fetch_current_price, slug, outcome
        )

        embed = build_poly_embed(wallet, trade)
        if current_price is not None and whale_price > 0:
            discrepancy = round(current_price - whale_price, 4)
            disc_str = f"+{discrepancy:.4f}" if discrepancy >= 0 else f"{discrepancy:.4f}"
            embed.add_field(
                name="📊 Live Price vs Whale Entry",
                value=(
                    f"Whale paid: `${whale_price:.4f}`\n"
                    f"Current:      `${current_price:.4f}`\n"
                    f"Diff:              `{disc_str}`"
                ),
                inline=False,
            )
            embed.add_field(
                name="⚡ Detection",
                value=f"`{detected_by}`" + (f" (+{rpc_to_rest_lag_s}s lag)" if rpc_to_rest_lag_s is not None else ""),
                inline=True,
            )
        else:
            discrepancy = None

        
        whale_name = WALLET_NAMES.get(wallet.lower()) or WALLET_NAMES.get(wallet) or f"{wallet[:6]}…{wallet[-4:]}"
        save_whale_track({
            "whale": whale_name,
            "market": trade.get("title") or trade.get("market", "Unknown"),
            "slug": slug,
            "side": str(trade.get("side", "")).upper(),
            "outcome": outcome,
            "whale_price": whale_price,
            "current_price": current_price,
            "discrepancy": discrepancy,
            "size_shares": float(trade.get("size") or trade.get("amount") or 0),
            "usd_value": round(usd_value, 2),
            "trade_timestamp": str(trade.get("timestamp") or trade.get("createdAt") or ""),
            "detected_by": detected_by,
            "rpc_detected_at": rpc_at_iso,
            "rest_confirmed_at": rest_confirmed_at,
            "rpc_to_rest_lag_s": rpc_to_rest_lag_s,
        })
        log.info("[%s] Saved trade — %s", detected_by.upper(), trade.get("title", "?"))

        
        tx_hash_rest = trade.get("transactionHash", "")
        rest_alert_key = f"{tx_hash_rest}:{wallet.lower()}" if tx_hash_rest else ""
        if tx_hash_rest and tx_hash_rest in rpc_alerted_txs:
            log.info("DM already sent via RPC instant alert — skipping REST DM")
            continue
        if rest_alert_key and rest_alert_key in alerted_wallet_txs:
            log.info("DM already sent/queued via RPC — skipping REST DM")
            continue
        if rest_alert_key:
            alerted_wallet_txs.add(rest_alert_key)
        sunshine_on_fill(wallet, token_id=str(trade.get("asset") or ""), side=str(trade.get("side", "")).upper(),
                         tx_hash=tx_hash_rest, alert_embed=embed)

       
        for user_id in list(subscribers):
            try:
                user = await bot.fetch_user(user_id)
                await user.send(embed=embed)
                log.info("DM'd user %d — %s", user_id, trade.get("title", "?"))
            except discord.Forbidden:
                log.warning("Failed to DM user %d: Bot was blocked or DMs closed.", user_id)
            except Exception as exc:
                log.error("Failed to DM user %d: %s", user_id, exc)

        if POLY_CHANNEL_ID and wallet in TRACKED_WALLETS:
            channel = bot.get_channel(POLY_CHANNEL_ID)
            if channel:
                try:
                    await channel.send(embed=embed)
                except discord.HTTPException as exc:
                    log.error("Failed to send to channel: %s", exc)


        await broadcast_pedro_to_channels(embed, wallet)


async def rpc_listener() -> None:
    """Subscribe to Polymarket exchange contract logs via Polygon WebSocket RPC."""
    if not POLYGON_RPC_WS_URL:
        log.warning("No POLYGON_RPC_WS_URL in .env — RPC listener disabled. REST polling only.")
        return
    while not await asyncio.get_event_loop().run_in_executor(None, rpc_endpoint_available):
        log.warning("Polygon RPC unavailable, so instant alerts are off for now (REST polling continues). "
                    "Checking again in 10 minutes.")
        await asyncio.sleep(600)

    all_tracked_lower = {w.lower() for w in TRACKED_WALLETS}
    godmode_lowers = {w.lower() for w in GODMODE_WALLETS}
    hades_lower = HADES_WALLET.lower() if HADES_WALLET else ""
    all_wallets_lower = (
        all_tracked_lower
        | godmode_lowers
        | ({hades_lower} if hades_lower else set())
        | ({PEDRO_WALLET.lower()} if PEDRO_WALLET else set())
    )
    wallet_topics = [_topic_address(wallet) for wallet in all_wallets_lower]
    if not wallet_topics:
        log.warning("No wallets configured for RPC listener.")
        return
    subscription_filters = [
        {
            "address": [POLYMARKET_CTF_EXCHANGE, POLYMARKET_NEG_RISK_EXCHANGE],
            "topics": [ORDER_FILLED_TOPIC, None, wallet_topics],
        },
        {
            "address": [POLYMARKET_CTF_EXCHANGE, POLYMARKET_NEG_RISK_EXCHANGE],
            "topics": [ORDER_FILLED_TOPIC, None, None, wallet_topics],
        },
        {
            "address": POLYMARKET_V2_EXCHANGES,
            "topics": [ORDER_FILLED_V2_TOPIC, None, wallet_topics],
        },
    ]
    asyncio.create_task(rpc_backfill_loop(
        subscription_filters,
        all_wallets_lower,
        godmode_lowers,
        hades_lower,
    ))

    backoff = 1
    while True:
        try:
            async with websockets.connect(POLYGON_RPC_WS_URL, ping_interval=20, ping_timeout=10) as ws:
                for sub_id, log_filter in enumerate(subscription_filters, start=1):
                    await ws.send(json.dumps({
                        "jsonrpc": "2.0",
                        "id": sub_id,
                        "method": "eth_subscribe",
                        "params": ["logs", log_filter],
                    }))
                log.info(
                    "RPC listener connected — watching %d wallet-filtered Polymarket streams",
                    len(subscription_filters),
                )
                backoff = 1

                async for raw in ws:
                    data = json.loads(raw)
                    if "error" in data:
                        log.warning("RPC subscription error: %s", data["error"])
                        continue
                    if "result" in data and "id" in data:
                        log.info("RPC subscription %s active: %s", data["id"], data["result"])
                        continue
                    if "params" not in data:
                        continue
                    log_event = data["params"]["result"]
                    await _handle_rpc_log_event(log_event, all_wallets_lower, godmode_lowers, hades_lower)

        except Exception as exc:
            log.warning("RPC listener error: %s — reconnecting in %ds", exc, backoff)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)


class LeaderboardPaginator(ui.View):
    def __init__(self, stats, guild_name):
        super().__init__(timeout=60)
        self.stats = stats
        self.guild_name = guild_name
        self.current_page = 0
        self.per_page = 10
        self.message = None

    def create_embed(self):
        start = self.current_page * self.per_page
        end = start + self.per_page
        page_stats = self.stats[start:end]

        embed = discord.Embed(
            title=f"🏆 {self.guild_name} Betting Leaderboard",
            color=discord.Color.red(),
            description="Ranked by total units won/lost."
        )

        leaderboard_text = ""
        for i, user in enumerate(page_stats, start + 1):
            medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"**#{i}**"
            pnl_display = f"+{user['pnl']}u" if user['pnl'] > 0 else f"{user['pnl']}u"
            stats_line = f"`{user['record']}` | `{user['winrate']}%` | `{user['roi']}% ROI`"
            leaderboard_text += f"{medal} **{user['name']}**: **{pnl_display}**\n╰ {stats_line}\n"

        embed.add_field(name="Rankings", value=leaderboard_text or "No data for this page.", inline=False)
        total_pages = (len(self.stats) - 1) // self.per_page + 1
        embed.set_footer(text=f"Page {self.current_page + 1} of {total_pages}")
        return embed

    @ui.button(label="⬅️ Previous", style=discord.ButtonStyle.gray)
    async def previous(self, interaction: discord.Interaction, button: ui.Button):
        if self.current_page > 0:
            self.current_page -= 1
            await interaction.response.edit_message(embed=self.create_embed(), view=self)

    @ui.button(label="Next ➡️", style=discord.ButtonStyle.gray)
    async def next(self, interaction: discord.Interaction, button: ui.Button):
        if (self.current_page + 1) * self.per_page < len(self.stats):
            self.current_page += 1
            await interaction.response.edit_message(embed=self.create_embed(), view=self)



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

        embed = discord.Embed(title=f"📋 Bet History: {self.user_name}", color=discord.Color.red())

        for i, b in enumerate(page_bets, start + 1):
            status = b['status']
            if status == "Win": emoji = "✅"
            elif status == "Loss": emoji = "❌"
            elif status == "Cashed Out": emoji = "💰"
            elif status == "Void": emoji = "⏹️"
            else: emoji = "⏳"

            profit_val = float(b.get('profit', 0.0))

            if status == "Pending":
                result_str = "---"
            else:
                result_str = f"{'+' if profit_val > 0 else ''}{profit_val}u"

            embed.add_field(
                name=f"Bet #{i} - {emoji} {status}",
                value=(
                    f"**Pick:** `{b.get('pick', 'Unknown')}`\n"
                    f"**Wager:** `{b['units']}u`\n"
                    f"**Odds:** `{b.get('original_odds', b['odds'])}`\n"
                    f"**Result:** `{result_str}`\n"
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

    @ui.button(label="Next ➡️", style=discord.ButtonStyle.gray)
    async def next(self, interaction: discord.Interaction, button: ui.Button):
        if (self.current_page + 1) * self.per_page < len(self.bets):
            self.current_page += 1
            await interaction.response.edit_message(embed=self.create_embed(), view=self)



class EditBetModal(ui.Modal, title="Edit Bet"):
    def __init__(self, view: "PendingBetView", entry: dict):
        super().__init__()
        self.pending_view = view
        self.entry = entry
        bet = entry['bet']

        self.sport_input = ui.TextInput(label="Sport", default=str(bet.get('sport', '')), max_length=50)
        self.pick_input = ui.TextInput(label="Pick / Event", default=str(bet.get('pick', '')), max_length=200)
        self.units_input = ui.TextInput(label="Units", default=str(bet.get('units', '')), max_length=10)
        self.odds_input = ui.TextInput(
            label="Odds (decimal or American, e.g. 1.91 or -110)",
            default=str(bet.get('original_odds', bet.get('odds', ''))),
            max_length=10
        )

        self.add_item(self.sport_input)
        self.add_item(self.pick_input)
        self.add_item(self.units_input)
        self.add_item(self.odds_input)

    async def on_submit(self, interaction: discord.Interaction):
        bet = self.entry['bet']
        user_key = self.entry['user_key']

        try:
            new_units = float(self.units_input.value.strip())
        except ValueError:
            return await interaction.response.send_message("❌ Invalid units value.", ephemeral=True)

        try:
            new_odds_raw = float(self.odds_input.value.strip())
        except ValueError:
            return await interaction.response.send_message("❌ Invalid odds value.", ephemeral=True)

        new_sport = self.sport_input.value.strip()
        new_pick = self.pick_input.value.strip()
        new_decimal_odds = convert_to_decimal(new_odds_raw)

        data = get_data()
        for b in data.get(user_key, []):
            if b['bet_id'] == bet['bet_id']:
                b['sport'] = new_sport
                b['pick'] = new_pick
                b['units'] = new_units
                b['odds'] = new_decimal_odds
                b['original_odds'] = new_odds_raw
                break
        save_data(data)

        bet['sport'] = new_sport
        bet['pick'] = new_pick
        bet['units'] = new_units
        bet['odds'] = new_decimal_odds
        bet['original_odds'] = new_odds_raw

        await interaction.response.edit_message(
            content=f"✏️ Bet `{bet['bet_id']}` updated.",
            embed=self.pending_view.create_embed(),
            view=self.pending_view
        )



class CashoutModal(ui.Modal, title="Cash Out Bet"):
    payout = ui.TextInput(
        label="Profit / Loss (e.g. -0.5 or +1.8)",
        placeholder="e.g. -0.5 — leave blank if using odds",
        required=False,
        max_length=10
    )
    cashout_odds = ui.TextInput(
        label="Cashout Odds (decimal)",
        placeholder="e.g. 1.5 — leave blank if using payout",
        required=False,
        max_length=10
    )

    def __init__(self, view: "PendingBetView", entry: dict):
        super().__init__()
        self.pending_view = view
        self.entry = entry

    async def on_submit(self, interaction: discord.Interaction):
        bet = self.entry['bet']
        user_key = self.entry['user_key']
        original_stake = float(bet['units'])

        payout_val = self.payout.value.strip()
        odds_val = self.cashout_odds.value.strip()

        if payout_val:
            try:
                payout_amount = float(payout_val)
                actual_profit = round(payout_amount, 2)
                display_val = f"{payout_amount:+}u P/L"
            except ValueError:
                return await interaction.response.send_message("❌ Invalid profit/loss amount.", ephemeral=True)
        elif odds_val:
            try:
                co = float(odds_val)
                actual_profit = round((original_stake * co) - original_stake, 2)
                display_val = f"{co} Odds"
            except ValueError:
                return await interaction.response.send_message("❌ Invalid odds value.", ephemeral=True)
        else:
            return await interaction.response.send_message("❌ Provide either a payout amount or odds.", ephemeral=True)

        data = get_data()
        settled = False
        for b in data.get(user_key, []):
            if b['bet_id'] == bet['bet_id']:
                b['status'] = "Cashed Out"
                b['profit'] = actual_profit
                stamp_settled(b, interaction.guild.id)
                settled = True
                break
        save_data(data)

        if settled:
            asyncio.create_task(mirror_settle_reaction(bet['bet_id'], "Cashed Out"))
            asyncio.create_task(mark_slip_reaction(user_key, bet['bet_id'], "Cashed Out"))

        bet_id = bet['bet_id']
        self.pending_view.pending_bets.pop(self.pending_view.current_index)
        if self.pending_view.current_index >= len(self.pending_view.pending_bets):
            self.pending_view.current_index = max(0, len(self.pending_view.pending_bets) - 1)

        pnl_str = f"{'+' if actual_profit > 0 else ''}{actual_profit}u"
        await interaction.response.defer()

        if not self.pending_view.pending_bets:
            await self.pending_view.message.edit(
                content=f"💰 Bet `{bet_id}` cashed out ({pnl_str}). No more pending bets!",
                embed=None, view=None
            )
        else:
            await self.pending_view.message.edit(
                content=f"💰 Bet `{bet_id}` cashed out ({pnl_str}).",
                embed=self.pending_view.create_embed(),
                view=self.pending_view
            )



class PendingBetView(ui.View):
    def __init__(self, pending_bets: list, invoker: discord.Member, admin_only_settle: bool = False):
        super().__init__(timeout=180)
        self.pending_bets = pending_bets
        self.current_index = 0
        self.invoker = invoker
        self.admin_only_settle = admin_only_settle
        self.message = None

    def can_settle(self, member: discord.Member, user_key: str) -> bool:
        is_admin = member.guild_permissions.administrator or is_superuser(member.id)
        staff_roles = ['mod', 'moderator', 'staff', 'admin']
        is_staff = any(r.name.lower() in staff_roles for r in member.roles)
        is_owner = str(member.id) in user_key
        if self.admin_only_settle:
            return is_admin or is_staff
        return is_owner or is_admin or is_staff

    def create_embed(self) -> discord.Embed:
        if not self.pending_bets:
            return discord.Embed(description="No pending bets.", color=discord.Color.green())

        entry = self.pending_bets[self.current_index]
        bet = entry['bet']
        total = len(self.pending_bets)
        display_odds = format_odds(float(bet.get('original_odds', bet['odds'])))

        embed = discord.Embed(color=discord.Color.orange())
        embed.set_author(name=f"⏳ {entry['display_name']}'s Pending Bet")
        embed.description = (
            f"**Pick:** {bet.get('pick', 'Unknown')}\n"
            f"**Sport:** {bet.get('sport', 'Unknown')}\n"
            f"**Odds:** `{display_odds}`\n"
            f"**Wager:** `{bet['units']}u`"
        )

        ts = bet.get('timestamp', '')
        footer_base = f"Bet {self.current_index + 1} of {total}  •  ID: {bet['bet_id']}"
        if ts:
            try:
                dt = datetime.datetime.fromisoformat(ts)
                tz = get_guild_tz(self.invoker.guild.id)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=tz)
                else:
                    dt = dt.astimezone(tz)
                embed.set_footer(text=f"{footer_base}  •  {dt.strftime('%b %d, %I:%M %p')}")
            except Exception:
                embed.set_footer(text=footer_base)
        else:
            embed.set_footer(text=footer_base)

        return embed

    async def _settle(self, interaction: discord.Interaction, status: str, profit: float):
        entry = self.pending_bets[self.current_index]
        user_key = entry['user_key']
        bet = entry['bet']

        if not self.can_settle(interaction.user, user_key):
            return await interaction.response.send_message(
                "❌ You don't have permission to settle this bet.", ephemeral=True
            )

        data = get_data()
        settled = False
        for b in data.get(user_key, []):
            if b['bet_id'] == bet['bet_id']:
                b['status'] = status
                b['profit'] = profit
                stamp_settled(b, interaction.guild.id)
                settled = True
                break
        save_data(data)

        if settled:
            asyncio.create_task(mirror_settle_reaction(bet['bet_id'], status))
            asyncio.create_task(mark_slip_reaction(user_key, bet['bet_id'], status))

        bet_id = bet['bet_id']
        self.pending_bets.pop(self.current_index)
        if self.current_index >= len(self.pending_bets):
            self.current_index = max(0, len(self.pending_bets) - 1)

        pnl_str = f"{'+' if profit > 0 else ''}{profit}u"

        if not self.pending_bets:
            await interaction.response.edit_message(
                content=f"✅ Bet `{bet_id}` settled as **{status}** ({pnl_str}). No more pending bets!",
                embed=None, view=None
            )
            return

        await interaction.response.edit_message(
            content=f"✅ Bet `{bet_id}` settled as **{status}** ({pnl_str}).",
            embed=self.create_embed(),
            view=self
        )

    @ui.button(label="✅ Win", style=discord.ButtonStyle.success, row=0)
    async def win_btn(self, interaction: discord.Interaction, button: ui.Button):
        entry = self.pending_bets[self.current_index]
        bet = entry['bet']
        profit = round((float(bet['units']) * float(bet['odds'])) - float(bet['units']), 2)
        await self._settle(interaction, "Win", profit)

    @ui.button(label="❌ Loss", style=discord.ButtonStyle.danger, row=0)
    async def loss_btn(self, interaction: discord.Interaction, button: ui.Button):
        entry = self.pending_bets[self.current_index]
        profit = -float(entry['bet']['units'])
        await self._settle(interaction, "Loss", profit)

    @ui.button(label="⏹️ Void", style=discord.ButtonStyle.secondary, row=0)
    async def void_btn(self, interaction: discord.Interaction, button: ui.Button):
        await self._settle(interaction, "Void", 0.0)

    @ui.button(label="💰 Cash Out", style=discord.ButtonStyle.primary, row=0)
    async def cashout_btn(self, interaction: discord.Interaction, button: ui.Button):
        entry = self.pending_bets[self.current_index]
        if not self.can_settle(interaction.user, entry['user_key']):
            return await interaction.response.send_message(
                "❌ You don't have permission to settle this bet.", ephemeral=True
            )
        await interaction.response.send_modal(CashoutModal(self, entry))

    @ui.button(label="⬅️ Prev", style=discord.ButtonStyle.gray, row=1)
    async def prev_btn(self, interaction: discord.Interaction, button: ui.Button):
        if self.current_index > 0:
            self.current_index -= 1
        await interaction.response.edit_message(embed=self.create_embed(), view=self)

    @ui.button(label="Next ➡️", style=discord.ButtonStyle.gray, row=1)
    async def next_btn(self, interaction: discord.Interaction, button: ui.Button):
        if self.current_index < len(self.pending_bets) - 1:
            self.current_index += 1
        await interaction.response.edit_message(embed=self.create_embed(), view=self)

    @ui.button(label="✏️ Edit", style=discord.ButtonStyle.primary, row=1)
    async def edit_btn(self, interaction: discord.Interaction, button: ui.Button):
        entry = self.pending_bets[self.current_index]
        if not self.can_settle(interaction.user, entry['user_key']):
            return await interaction.response.send_message(
                "❌ You don't have permission to edit this bet.", ephemeral=True
            )
        await interaction.response.send_modal(EditBetModal(self, entry))



class LeaderboardView(ui.View):
    MAX_WEEKS_BACK = 4  

    def __init__(self, all_data, guild_id, guild_name, timeframe="All-Time", week_offset=0):
        super().__init__(timeout=60)
        self.all_data = all_data
        self.guild_id = guild_id
        self.guild_name = guild_name
        self.current_page = 0
        self.per_page = 10
        self.timeframe = timeframe
        self.sport_filter = "All Sports"
        self.week_offset = week_offset
        
        self.guild_tz = get_guild_tz(guild_id)
        self._refresh_week_options()

    def _week_bounds(self, offset: int = 0):
        """Monday 00:00 → Sunday 23:59:59 in guild time, `offset` weeks back from now."""
        now = datetime.datetime.now(self.guild_tz)
        week_start = (now - datetime.timedelta(days=now.weekday() + 7 * offset)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        return week_start, week_start + datetime.timedelta(days=6, hours=23, minutes=59, seconds=59)

    def _week_span(self, offset: int) -> str:
        start, end = self._week_bounds(offset)
        return f"{start.strftime('%b %d')} – {end.strftime('%b %d')}"

    def _week_label(self, offset: int) -> str:
        if offset == 0:
            return f"This week ({self._week_span(offset)})"
        if offset == 1:
            return f"Last week ({self._week_span(offset)})"
        return f"{offset} weeks ago ({self._week_span(offset)})"

    def _refresh_week_options(self) -> None:
        """Week labels carry real dates, so they have to be built per-view, not at import."""
        self.select_week.options = [
            discord.SelectOption(
                label=self._week_label(i)[:100],
                value=str(i),
                default=(i == self.week_offset),
            )
            for i in range(self.MAX_WEEKS_BACK + 1)
        ]

    def _timeframe_label(self) -> str:
        if self.timeframe == "Weekly":
            return f"weekly · {self._week_span(self.week_offset)}"
        return self.timeframe.lower()

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: ui.Item):
        log.error(f"UI Component Error in {item}: {error}")
        traceback.print_exception(type(error), error, error.__traceback__)
        if not interaction.response.is_done():
            try:
                await interaction.response.send_message("❌ Component error. Check the console.", ephemeral=True)
            except:
                pass

    def get_filtered_stats(self):
        server_stats = []
        
        
        guild_tz = self.guild_tz

        now = datetime.datetime.now(guild_tz)
        week_start, week_end = self._week_bounds(self.week_offset)


        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        for key, user_bets in self.all_data.items():
            if not key.startswith(f"{self.guild_id}_"):
                continue

            filtered_bets = []
            for b in user_bets:
                if self.sport_filter != "All Sports" and b.get("sport") != self.sport_filter:
                    continue

                if self.timeframe == "All-Time":
                    filtered_bets.append(b)
                else:
                    if "timestamp" not in b:
                        continue
                    ts = datetime.datetime.fromisoformat(b["timestamp"])
                    
                   
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=guild_tz)
                    else:
                        ts = ts.astimezone(guild_tz)
                        
                    if self.timeframe == "Weekly" and week_start <= ts <= week_end:
                        filtered_bets.append(b)
                    elif self.timeframe == "Monthly" and ts >= month_start:
                        filtered_bets.append(b)

            if not filtered_bets:
                continue

            total_pnl = round(sum(float(b["profit"]) for b in filtered_bets), 2)
            wins = len([b for b in filtered_bets if b.get("status") == "Win"])
            losses = len([b for b in filtered_bets if b.get("status") == "Loss"])
            total_staked = sum(float(b["units"]) for b in filtered_bets if b.get("status") in ["Win", "Loss", "Cashed Out"])
            total_settled = wins + losses
            winrate = round((wins / total_settled) * 100, 1) if total_settled > 0 else 0
            roi = round((total_pnl / total_staked) * 100, 1) if total_staked > 0 else 0
            avg_units = round(sum(float(b["units"]) for b in filtered_bets) / len(filtered_bets), 2) if filtered_bets else 0

            user_name = user_bets[-1].get("user_name", "Unknown User")
            server_stats.append({
                "name": user_name, "pnl": total_pnl, "record": f"{wins}W-{losses}L",
                "winrate": winrate, "roi": roi, "avg_units": avg_units
            })

        server_stats.sort(key=lambda x: x["pnl"], reverse=True)
        return server_stats

    def create_embed(self):
        stats = self.get_filtered_stats()
        start = self.current_page * self.per_page
        end = start + self.per_page
        page_stats = stats[start:end]

        embed = discord.Embed(
            title=f"🏆 {self.guild_name} Leaderboard",
            color=discord.Color.red(),
            description=f"Showing rankings for **{self._timeframe_label()}** ({self.sport_filter})."
        )

        leaderboard_text = ""
        for i, user in enumerate(page_stats, start + 1):
            medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"**#{i}**"
            pnl_display = f"+{user['pnl']}u" if user['pnl'] > 0 else f"{user['pnl']}u"
            stats_line = f"`{user['record']}` | `{user['winrate']}%` | `{user['roi']}% ROI` | `{user['avg_units']}u avg`"
            leaderboard_text += f"{medal} **{user['name']}**: **{pnl_display}**\n╰ {stats_line}\n"

        embed.add_field(name="Rankings", value=leaderboard_text or "No data for this period.", inline=False)
        total_pages = (len(stats) - 1) // self.per_page + 1
        embed.set_footer(text=f"Page {self.current_page + 1} of {max(1, total_pages)}")
        return embed

    @ui.select(placeholder="Choose Timeframe", options=[
        discord.SelectOption(label="All-Time", emoji="🌎"),
        discord.SelectOption(label="Weekly", description="Mon 12am – Sun 11:59pm (EST)", emoji="📅"),
        discord.SelectOption(label="Monthly", description="1st 12am – end of month", emoji="🌙")
    ], row=0)
    async def select_timeframe(self, interaction: discord.Interaction, select: ui.Select):
        self.timeframe = select.values[0]
        self.current_page = 0
        await interaction.response.edit_message(embed=self.create_embed(), view=self)


    @ui.select(placeholder="Filter by Sport", options=[discord.SelectOption(label="All Sports", emoji="🎮")] + [
        discord.SelectOption(label=s, value=s) for s in SPORTS_LIST[:24]
    ], row=1)
    async def select_sport(self, interaction: discord.Interaction, select: ui.Select):
        self.sport_filter = select.values[0]
        self.current_page = 0
        await interaction.response.edit_message(embed=self.create_embed(), view=self)

   
    @ui.select(placeholder="Jump to a week", options=[
        discord.SelectOption(label="This week", value="0")
    ], row=2)
    async def select_week(self, interaction: discord.Interaction, select: ui.Select):
        self.week_offset = int(select.values[0])
        self.timeframe = "Weekly"  
        self.current_page = 0
        self._refresh_week_options()
        await interaction.response.edit_message(embed=self.create_embed(), view=self)

    @ui.button(label="⬅️", style=discord.ButtonStyle.gray, row=3)
    async def previous(self, interaction: discord.Interaction, button: ui.Button):
        if self.current_page > 0:
            self.current_page -= 1
            await interaction.response.edit_message(embed=self.create_embed(), view=self)

    @ui.button(label="➡️", style=discord.ButtonStyle.gray, row=3)
    async def next(self, interaction: discord.Interaction, button: ui.Button):
        stats = self.get_filtered_stats()
        if (self.current_page + 1) * self.per_page < len(stats):
            self.current_page += 1
            await interaction.response.edit_message(embed=self.create_embed(), view=self)



class ServerSettingsModal(ui.Modal, title="🛠️ Server Threshold Configuration"):
    min_units = ui.TextInput(label="Minimum Units Bettable", placeholder="e.g. 0.1", max_length=6, required=True)
    max_units = ui.TextInput(label="Maximum Units Bettable", placeholder="e.g. 10.0", max_length=6, required=True)
    min_odds = ui.TextInput(label="Minimum Odds Allowed (American or Dec)", placeholder="e.g. -500 or 1.20", max_length=6, required=True)
    max_odds = ui.TextInput(label="Maximum Odds Allowed (American or Dec)", placeholder="e.g. +5000 or 51.0", max_length=6, required=True)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            mn_u = float(self.min_units.value.strip())
            mx_u = float(self.max_units.value.strip())
            mn_o = float(self.min_odds.value.strip())
            mx_o = float(self.max_odds.value.strip())
        except ValueError:
            return await interaction.response.send_message("❌ Please provide strictly valid numbers into threshold values.", ephemeral=True)

        data = get_data()
        settings = data.setdefault("__server_settings__", {})
        settings[str(interaction.guild.id)] = {
            "min_units": mn_u, "max_units": mx_u, "min_odds": mn_o, "max_odds": mx_o
        }
        save_data(data)

        await interaction.response.send_message(
            f"✅ **Server Settings Updated!**\n"
            f"• Wager Units Bound: `{mn_u}u` to `{mx_u}u`\n"
            f"• Wager Odds Bound: `{mn_o}` to `{mx_o}`",
            ephemeral=True
        )


class MyBot(commands.Bot):
    def __init__(self):
        super().__init__(
            command_prefix="/",
            intents=intents,
            chunk_guilds_at_startup=False,
            member_cache_flags=discord.MemberCacheFlags.none(),
            max_messages=None,
        )

    async def setup_hook(self):
        try:
            loop = asyncio.get_running_loop()
            loop.set_default_executor(concurrent.futures.ThreadPoolExecutor(max_workers=50))
            
            data = get_data()
            for uid in data.get("__secret__", []):
                secret_subscribers.add(int(uid))
            for uid in data.get("__pedropoly__", []):
                pedro_subscribers.add(int(uid))
            sunshine_state["active"] = bool(data.get("__sunshine_active__"))
            self.add_view(ModMailTicketView())
            self.add_view(VerifyPanelView())
            self.add_view(RaidAlertView())
            
            self.tree.on_error = self.on_app_command_error
            translator_guild = setup_translator(self, SUPERUSER_ID, TRANSLATOR_GUILD_ID)

            await self.tree.sync()
            log.info("Synced slash commands.")
            try:
                await self.tree.sync(guild=discord.Object(VERITAS_GUILD_ID))
            except Exception as e:
                log.error(f"Veritas command sync failed (is the bot in that server?): {e}")
            if translator_guild is not None and translator_guild.id != VERITAS_GUILD_ID:
                try:
                    await self.tree.sync(guild=translator_guild)
                except Exception as e:
                    log.error(f"Translator command sync failed (is the bot in server {translator_guild.id}?): {e}")
            try:
                await self.tree.sync(guild=discord.Object(NBA_FLOW_GUILD_ID))
            except Exception as e:
                log.error(f"NBA flow command sync failed (is the bot in server {NBA_FLOW_GUILD_ID}?): {e}")
        except Exception as e:
            log.error(f"Setup Hook Error: {e}")

    
    async def on_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        cmd_name = interaction.command.name if interaction.command else 'Unknown'
        log.error(f"Command Error in /{cmd_name}: {error}")
        traceback.print_exception(type(error), error, error.__traceback__)
        
        if not interaction.response.is_done():
            try:
                await interaction.response.send_message("❌ An error occurred in the code. Check the console.", ephemeral=True)
            except:
                pass
        else:
            try:
                await interaction.followup.send("❌ An error occurred while processing this command.", ephemeral=True)
            except:
                pass

    async def on_ready(self):

        log.info("Logged in as %s", self.user)

        target_guild_id = 1432450864974532892
        guild = self.get_guild(target_guild_id)
        if guild:
            avatar_url = "https://preview.redd.it/article-about-kakeguri-and-gambling-in-japan-eng-version-v0-uln00ahp9lb21.jpg?width=1440&format=pjpg&auto=webp&s=0dda9a6580b7bca7676d2e57578f57b704058750"
            banner_url = "https://gifdb.com/images/high/animated-money-raining-dollars-mzdmqpce2kvb0b5d.gif"

            async with aiohttp.ClientSession() as session:
                async with session.get(avatar_url) as resp:
                    if resp.status == 200:
                        avatar_data = await resp.read()
                        try:
                            await guild.me.edit(avatar=avatar_data)
                            print(f"Successfully updated avatar in {guild.name}")
                        except Exception as e: print(f"Failed avatar: {e}")

                async with session.get(banner_url) as resp:
                    if resp.status == 200:
                        banner_data = await resp.read()
                        try:
                            await guild.me.edit(banner=banner_data)
                            print(f"Successfully updated banner in {guild.name}")
                        except Exception as e: print(f"Failed banner: {e}")

        target_guild_id_2 = 1348189032831647774
        guild2 = self.get_guild(target_guild_id_2)
        if guild2:
            avatar_url = "https://media.npr.org/assets/img/2012/11/09/01_posters_slide-f0f2ec5dd1b8ebd6728c4b47bce3054b673211b0.jpg"
            banner_url = "https://encrypted-tbn0.gstatic.com/images?q=tbn:ANd9GcRiiZrGxjFnPuOD0KIMtvNRojyPKV6wejYqfckz7IEGnQ&s=10"

            async with aiohttp.ClientSession() as session:
                async with session.get(avatar_url) as resp:
                    if resp.status == 200:
                        avatar_data = await resp.read()
                        try:
                            await guild2.me.edit(avatar=avatar_data)
                            print(f"Successfully updated avatar in {guild2.name}")
                        except Exception as e: print(f"Failed avatar: {e}")

                async with session.get(banner_url) as resp:
                    if resp.status == 200:
                        banner_data = await resp.read()
                        try:
                            await guild2.me.edit(banner=banner_data)
                            print(f"Successfully updated banner in {guild2.name}")
                        except Exception as e: print(f"Failed banner: {e}")

        await apply_veritas_branding(self)
        if not crypto_payment_loop.is_running(): crypto_payment_loop.start()
        if not sub_expiry_loop.is_running(): sub_expiry_loop.start()
        if not sunshine_result_loop.is_running(): sunshine_result_loop.start()
        if not join_role_expiry_loop.is_running(): join_role_expiry_loop.start()
        if not raid_calm_loop.is_running(): raid_calm_loop.start()
        if not nba_daily_injury_loop.is_running(): nba_daily_injury_loop.start()
        if not nba_pregame_injury_loop.is_running(): nba_pregame_injury_loop.start()
        if not nba_injury_update_loop.is_running(): nba_injury_update_loop.start()
        if not nba_flow_loop.is_running(): nba_flow_loop.start()
        if not nba_top20_loop.is_running(): nba_top20_loop.start()

        seed_wallets = list(TRACKED_WALLETS) + GODMODE_WALLETS + [HADES_WALLET, PEDRO_WALLET]
        for wallet in seed_wallets:
            if not wallet: continue
            try:
                trades = await asyncio.get_event_loop().run_in_executor(None, fetch_recent_trades, wallet)
                last_seen[wallet] = str(trades[0].get("timestamp", "")) if trades else "__initialised__"
            except Exception as e:
                log.error(f"Seeding error for {wallet}: {e}")

        if not poll_wallets.is_running(): poll_wallets.start()
        if GODMODE_WALLETS and not poll_godmode_wallet.is_running(): poll_godmode_wallet.start()
        if HADES_WALLET and not poll_hades_wallet.is_running(): poll_hades_wallet.start()
        if PEDRO_WALLET and not poll_pedro_wallet.is_running(): poll_pedro_wallet.start()

        asyncio.create_task(rpc_listener())
        log.info("RPC listener started.")

bot = MyBot()



@tasks.loop(seconds=POLL_INTERVAL)
async def poll_wallets() -> None:
    """30s heartbeat — catches any trades missed if WS was briefly disconnected."""
    for wallet in TRACKED_WALLETS:
        await check_and_alert(wallet, secret_subscribers)


@tasks.loop(seconds=POLL_INTERVAL)
async def poll_godmode_wallet() -> None:
    """30s heartbeat for godmode wallets."""
    if not GODMODE_WALLETS:
        return
    for wallet in GODMODE_WALLETS:
        await check_and_alert(wallet, secret_subscribers)


@tasks.loop(seconds=POLL_INTERVAL)
async def poll_hades_wallet() -> None:
    """30s heartbeat for hades wallet."""
    if not HADES_WALLET:
        return
    await check_and_alert(HADES_WALLET, secret_subscribers)


@tasks.loop(seconds=POLL_INTERVAL)
async def poll_pedro_wallet() -> None:
    """30s heartbeat for the pedro wallet."""
    if not PEDRO_WALLET:
        return
    await check_and_alert(PEDRO_WALLET, pedro_subscribers)


@bot.tree.command(name="bet", description="Track a new bet")
@app_commands.describe(
    sport="The sport/league this bet belongs to",
    ping="Optional: a role to ping alongside the slip (@everyone is not allowed)"
)
@app_commands.choices(sport=[Choice(name=s, value=s) for s in SPORTS_LIST])
async def bet(interaction: discord.Interaction, sport: Choice[str], pick: str, units: float, odds: float, ping: discord.Role = None):

   
    if ping is not None and ping.is_default():
        return await interaction.response.send_message(
            "❌ You can't ping `@everyone` with this command. Pick an actual role.", ephemeral=True
        )

    data = get_data()
    server_settings = data.get("__server_settings__", {}).get(str(interaction.guild.id))

    if server_settings:
        if not (server_settings["min_units"] <= units <= server_settings["max_units"]):
            return await interaction.response.send_message(
                f"❌ Wager units out of bounds for server config (`{server_settings['min_units']}u` - `{server_settings['max_units']}u`)", ephemeral=True
            )
        if not (server_settings["min_odds"] <= odds <= server_settings["max_odds"]):
            return await interaction.response.send_message(
                f"❌ Wager odds outside bounds for server config (`{server_settings['min_odds']}` - `{server_settings['max_odds']}`)", ephemeral=True
            )

    private = is_private_bettor(interaction.user.id)
    relocate = private and interaction.channel_id != PRIVATE_BET_CHANNEL_ID
    await interaction.response.defer(ephemeral=relocate)
    user_id, guild_id = str(interaction.user.id), str(interaction.guild.id)
    user_key = f"{guild_id}_{user_id}"
    bet_id = str(uuid.uuid4())[:8]
    decimal_odds = convert_to_decimal(odds)
    display_odds = format_odds(odds)

    if user_key not in data:
        data[user_key] = []

    data[user_key].append({
        "bet_id": bet_id, "sport": sport.value, "pick": pick, "units": units,
        "odds": decimal_odds, "original_odds": odds, "status": "Pending",
        "profit": 0.0, "user_name": interaction.user.display_name,
        "timestamp": datetime.datetime.now(get_guild_tz(interaction.guild.id)).isoformat()
    })
    save_data(data)

    embed = discord.Embed(
        color=discord.Color.red(),
        description=f"**{pick}** •  `{units}u`  •  `{display_odds}`"
    )
    embed.set_author(
        name=f"{interaction.user.display_name}'s {sport.value} Bet",
        icon_url=interaction.user.display_avatar.url
    )
    local_time = interaction.created_at.astimezone(get_guild_tz(interaction.guild.id))
    embed.set_footer(text=f"ID: {bet_id} • {local_time.strftime('%I:%M %p')}")

    if relocate:
        try:
            private_channel = bot.get_channel(PRIVATE_BET_CHANNEL_ID) or await bot.fetch_channel(PRIVATE_BET_CHANNEL_ID)
            slip = await private_channel.send(embed=embed)
            remember_slip(user_key, bet_id, slip)
            await interaction.followup.send(
                f"🔒 Posted your slip in {private_channel.mention} to keep it private.", ephemeral=True
            )
        except Exception as exc:
            log.error("Could not post private slip to channel %s: %s", PRIVATE_BET_CHANNEL_ID, exc)
            await interaction.followup.send(
                f"⚠️ Bet `{bet_id}` was saved, but the slip could not be posted to the private channel.",
                ephemeral=True,
            )
    else:
        slip = await interaction.followup.send(embed=embed, wait=True)
        remember_slip(user_key, bet_id, slip)

    if ping is not None and not private:
        try:
            await interaction.channel.send(
                ping.mention,
                delete_after=30,
                allowed_mentions=discord.AllowedMentions(everyone=False, users=False, roles=[ping])
            )
        except discord.Forbidden:
            log.warning("No permission to send ping message in channel %s", interaction.channel_id)
        except Exception as exc:
            log.error("Failed to send ping message: %s", exc)

    if interaction.guild_id == TARGET_GUILD_ID and not private:
        tg_msg = (
            f"📣 <b>New Bet Placed!</b>\n\n"
            f"👤 <b>Bettor:</b> {interaction.user.display_name}\n"
            f"🏅 <b>Sport:</b> {sport.value}\n"
            f"🎯 <b>Pick:</b> {pick}\n"
            f"💰 <b>Wager:</b> {units}u\n"
            f"📈 <b>Odds:</b> {display_odds}\n\n"
            f"🆔 <code>{bet_id}</code>"
        )
        asyncio.create_task(send_to_telegram(tg_msg))
    

    

    await notify_tailers(
        interaction.guild, user_key, interaction.user, sport.value, pick, units, display_odds, bet_id, private
    )


async def notify_tailers(
    guild: discord.Guild, user_key: str, bettor, sport: str, pick: str,
    units: float, display_odds: str, bet_id: str, private: bool = False,
) -> None:
    """DM everyone tailing this bettor a copy of the new slip."""
    tailers = get_data().get("__tails__", {}).get(user_key, [])
    dm_refs: list[list[int]] = []
    for entry in tailers:
        tailer_id = tail_entry_id(entry)
        wanted_sports = tail_entry_sports(entry)
        if wanted_sports and sport not in wanted_sports:
            continue
        if private and not await may_tail_private(guild, tailer_id):
            continue
        try:
            tailer = await bot.fetch_user(int(tailer_id))
            dm_embed = discord.Embed(
                color=discord.Color.red(),
                description=f"**{pick}** • `{units}u` • `{display_odds}`"
            )
            dm_embed.set_author(
                name=f"📣 {bettor.display_name} just posted a {sport} bet!",
                icon_url=bettor.display_avatar.url
            )
            dm_embed.set_footer(text=f"ID: {bet_id}")
            sent = await tailer.send(
                content=f"📣 **{bettor.display_name}** just posted a **{sport}** bet!",
                embed=dm_embed
            )
            dm_refs.append([sent.channel.id, sent.id])
        except Exception:
            pass

    remember_tail_dms(bet_id, dm_refs)


BET_BOT_IDS = {
    1548406554603036793,
}

_MENTION_RE = re.compile(r"<@!?\d+>")


def parse_bot_bet(content: str) -> tuple[str, str, float, float] | str:
    """Parse a bot's bet message. Returns (sport, pick, units, odds) or an error."""
    text = _MENTION_RE.sub("", content).strip()
    if not text.lower().startswith("bet"):
        return "Message must start with `bet`."
    parts = [p.strip() for p in text[3:].split("|")]
    if len(parts) != 4 or not all(parts):
        return "Format: `bet <sport> | <pick> | <units>u | <odds>`"

    sport_raw, pick, units_raw, odds_raw = parts
    sport = next((s for s in SPORTS_LIST if s.lower() == sport_raw.lower()), None)
    if sport is None:
        return f"Unknown sport `{sport_raw}`. Use one of: {', '.join(SPORTS_LIST)}"
    try:
        units = float(units_raw.lower().removesuffix("u").strip())
    except ValueError:
        return f"Invalid units `{units_raw}`."
    try:
        odds = float(odds_raw)
    except ValueError:
        return f"Invalid odds `{odds_raw}`."
    if units <= 0:
        return "Units must be positive."
    return sport, pick, units, odds


@bot.listen("on_message")
async def bot_bet_listener(message: discord.Message):
    if message.author.id not in BET_BOT_IDS or message.guild is None:
        return
    if bot.user is None or bot.user not in message.mentions:
        return

    parsed = parse_bot_bet(message.content)
    if isinstance(parsed, str):
        await message.reply(f"❌ {parsed}", mention_author=False)
        return
    sport, pick, units, odds = parsed

    data = get_data()
    server_settings = data.get("__server_settings__", {}).get(str(message.guild.id))
    if server_settings:
        if not (server_settings["min_units"] <= units <= server_settings["max_units"]):
            await message.reply(
                f"❌ Wager units out of bounds for server config (`{server_settings['min_units']}u` - `{server_settings['max_units']}u`)",
                mention_author=False,
            )
            return
        if not (server_settings["min_odds"] <= odds <= server_settings["max_odds"]):
            await message.reply(
                f"❌ Wager odds outside bounds for server config (`{server_settings['min_odds']}` - `{server_settings['max_odds']}`)",
                mention_author=False,
            )
            return

    author = message.author
    tz = get_guild_tz(message.guild.id)
    user_key = f"{message.guild.id}_{author.id}"
    bet_id = str(uuid.uuid4())[:8]
    display_odds = format_odds(odds)

    data.setdefault(user_key, []).append({
        "bet_id": bet_id, "sport": sport, "pick": pick, "units": units,
        "odds": convert_to_decimal(odds), "original_odds": odds, "status": "Pending",
        "profit": 0.0, "user_name": author.display_name,
        "timestamp": datetime.datetime.now(tz).isoformat()
    })
    save_data(data)

    embed = discord.Embed(
        color=discord.Color.red(),
        description=f"**{pick}** •  `{units}u`  •  `{display_odds}`"
    )
    embed.set_author(name=f"{author.display_name}'s {sport} Bet", icon_url=author.display_avatar.url)
    embed.set_footer(text=f"ID: {bet_id} • {message.created_at.astimezone(tz).strftime('%I:%M %p')}")

    try:
        slip = await message.reply(embed=embed, mention_author=False)
        remember_slip(user_key, bet_id, slip)
    except Exception as exc:
        log.error("Could not post slip for bot bet %s: %s", bet_id, exc)

    if message.guild.id == TARGET_GUILD_ID:
        tg_msg = (
            f"📣 <b>New Bet Placed!</b>\n\n"
            f"👤 <b>Bettor:</b> {author.display_name}\n"
            f"🏅 <b>Sport:</b> {sport}\n"
            f"🎯 <b>Pick:</b> {pick}\n"
            f"💰 <b>Wager:</b> {units}u\n"
            f"📈 <b>Odds:</b> {display_odds}\n\n"
            f"🆔 <code>{bet_id}</code>"
        )
        asyncio.create_task(send_to_telegram(tg_msg))

    await notify_tailers(message.guild, user_key, author, sport, pick, units, display_odds, bet_id)


@bot.event
async def on_raw_reaction_add(payload):
    if payload.user_id == bot.user.id:
        return

    emoji = str(payload.emoji)
    if emoji not in ["✅", "❌", "⏹️", "💩"]:
        return

    channel = bot.get_channel(payload.channel_id) or await bot.fetch_channel(payload.channel_id)
    message = await channel.fetch_message(payload.message_id)

    if message.embeds and message.embeds[0].footer.text:
        footer = message.embeds[0].footer.text
        if "ID: " in footer:
            bet_id = footer.split("ID: ")[1][:8].strip()

            data = get_data()
            target_user_key = None
            found_bet = None

            guild_prefix = f"{payload.guild_id}_"
            for key in data:
                if key.startswith(guild_prefix):
                    for b in data[key]:
                        if b["bet_id"] == bet_id:
                            target_user_key = key
                            found_bet = b
                            break

            if not found_bet:
                return

            is_owner = str(payload.user_id) in target_user_key
            is_admin = payload.member.guild_permissions.administrator or is_superuser(payload.user_id)
            staff_roles = ['mod', 'moderator', 'staff', 'admin']
            has_mod_role = any(role.name.lower() in staff_roles for role in payload.member.roles)

            if not (is_owner or is_admin or has_mod_role):
                return

            if emoji == "💩":
                forget_tail_dms(data, bet_id)
                data[target_user_key] = [b for b in data[target_user_key] if b["bet_id"] != bet_id]
                if not data[target_user_key]:
                    del data[target_user_key]
                save_data(data)
                await message.delete()
                return

            if emoji == "✅":
                found_bet["status"], found_bet["profit"] = "Win", round((float(found_bet["units"]) * float(found_bet["odds"])) - float(found_bet["units"]), 2)
            elif emoji == "❌":
                found_bet["status"], found_bet["profit"] = "Loss", -float(found_bet["units"])
            elif emoji == "⏹️":
                found_bet["status"], found_bet["profit"] = "Void", 0.0

            stamp_settled(found_bet, payload.guild_id)
            save_data(data)

            asyncio.create_task(mirror_settle_reaction(bet_id, found_bet["status"]))
            await channel.send(f"📊 Bet `{bet_id}` settled as **{found_bet['status']}** by {payload.member.display_name}!", delete_after=5)


@bot.event
async def on_raw_reaction_remove(payload):
    if payload.user_id == bot.user.id:
        return
    channel = bot.get_channel(payload.channel_id) or await bot.fetch_channel(payload.channel_id)
    message = await channel.fetch_message(payload.message_id)

    if message.embeds and message.embeds[0].footer.text:
        footer_text = message.embeds[0].footer.text
        if "ID: " in footer_text:
            bet_id = footer_text.split("ID: ")[1][:8].strip()
            user_key = f"{payload.guild_id}_{payload.user_id}"
            data = get_data()

            if user_key in data:
                for b in data[user_key]:
                    if b["bet_id"] == bet_id:
                        b["status"] = "Pending"
                        b["profit"] = 0.0
                        b.pop("settled_at", None)
                        save_data(data)
                        asyncio.create_task(mirror_settle_reaction(bet_id, None))
                        asyncio.create_task(mark_slip_reaction(user_key, bet_id, None))
                        await channel.send(f"🔄 Bet `{bet_id}` set back to **Pending**.", delete_after=5)
                        break


@bot.tree.command(name="pnl", description="Show your total Profit/Loss")
async def pnl(interaction: discord.Interaction):
    await interaction.response.defer() 
    data = get_data()
    user_key = f"{interaction.guild.id}_{interaction.user.id}"
    user_bets = data.get(user_key, [])

    total_pnl = round(sum(float(b["profit"]) for b in user_bets), 2)
    wins = len([b for b in user_bets if b.get("status") == "Win"])
    losses = len([b for b in user_bets if b.get("status") == "Loss"])
    cov = len([b for b in user_bets if b.get("status") in ["Cashed Out", "Void"]])

    embed = discord.Embed(title=f"💰 PnL Report: {interaction.user.display_name}", color=discord.Color.red())
    embed.add_field(name="Total Profit/Loss", value=f"**{total_pnl} units**", inline=False)
    embed.add_field(name="Record", value=f"`{wins}W - {losses}L - {cov}CO/V`", inline=True)
    
    await interaction.followup.send(embed=embed)


@bot.tree.command(name="history", description="Show a user's bet history. Sorts by most recent.")
@app_commands.describe(user="The user to view", sport="Filter by sport", status="Filter by result")
@app_commands.choices(
    sport=[Choice(name=s, value=s) for s in SPORTS_LIST],
    status=[
        Choice(name="Win", value="Win"),
        Choice(name="Loss", value="Loss"),
        Choice(name="Void", value="Void"),
        Choice(name="Cashed Out", value="Cashed Out"),
        Choice(name="Pending", value="Pending")
    ]
)
async def history(interaction: discord.Interaction, user: discord.Member = None, sport: Choice[str] = None, status: Choice[str] = None):
    await interaction.response.defer()

    target_user = user or interaction.user

    if is_private_bettor(target_user.id) and not can_view_private(interaction.user):
        return await interaction.followup.send(PRIVATE_DENIED, ephemeral=True)

    data = get_data()
    user_key = f"{interaction.guild.id}_{target_user.id}"
    user_bets = data.get(user_key, [])

    if not user_bets:
        return await interaction.followup.send(f"No bets recorded for {target_user.display_name}.", ephemeral=True)

    display_bets = sorted(user_bets, key=lambda x: x.get('timestamp', ''), reverse=True)

    filter_parts = []
    if sport:
        display_bets = [b for b in display_bets if b.get('sport') == sport.value]
        filter_parts.append(sport.value)
    if status:
        display_bets = [b for b in display_bets if b.get('status') == status.value]
        filter_parts.append(status.value)

    filter_text = f" ({', '.join(filter_parts)})" if filter_parts else ""

    if not display_bets:
        return await interaction.followup.send(f"No bets matching those filters found for {target_user.display_name}.", ephemeral=True)

    view = HistoryPaginator(display_bets, f"{target_user.display_name}{filter_text}")
    msg = await interaction.followup.send(embed=view.create_embed(), view=view)
    view.message = msg


@bot.tree.command(name="removebet", description="Delete a bet. Admins/Staff or the original bettor can delete.")
async def removebet(interaction: discord.Interaction, bet_id: str):
    data = get_data()
    target_user_key = None
    found_bet = None

    is_admin = interaction.user.guild_permissions.administrator or is_superuser(interaction.user.id)
    staff_roles = ['mod', 'moderator', 'staff', 'admin']
    is_staff = any(role.name.lower() in staff_roles for role in interaction.user.roles)

    guild_prefix = f"{interaction.guild.id}_"
    for key, bets in data.items():
        if key.startswith(guild_prefix):
            found_bet = next((b for b in bets if b['bet_id'] == bet_id), None)
            if found_bet:
                target_user_key = key
                break

    if not found_bet:
        return await interaction.response.send_message(f"❌ Could not find bet ID `{bet_id}`.", ephemeral=True)

    bet_owner_id = target_user_key.split("_")[1]
    if not (str(interaction.user.id) == bet_owner_id or is_admin or is_staff):
        return await interaction.response.send_message("❌ No permission.", ephemeral=True)

    forget_tail_dms(data, bet_id)
    data[target_user_key] = [b for b in data[target_user_key] if b['bet_id'] != bet_id]
    if not data[target_user_key]:
        del data[target_user_key]
    save_data(data)
    await interaction.response.send_message(f"✅ Bet `{bet_id}` removed.", ephemeral=True)


@bot.tree.command(name="editbet", description="Edit a bet. Deletes old slip and creates a new one.")
@app_commands.describe(bet_id="The ID of the bet to change", sport="Corrected sport", user="Staff only: Tag the user")
@app_commands.choices(sport=[Choice(name=s, value=s) for s in SPORTS_LIST])
async def editbet(interaction: discord.Interaction, bet_id: str, sport: Choice[str], new_pick: str, new_units: float, new_odds: float, user: discord.Member = None):
    await interaction.response.defer(ephemeral=True)

    data = get_data()
    guild_prefix = f"{interaction.guild.id}_"
    target_user_key = None
    old_bet_data = None

    for key, bets in data.items():
        if key.startswith(guild_prefix) and isinstance(bets, list):
            found = next((b for b in bets if b.get('bet_id') == bet_id), None)
            if found:
                target_user_key = key
                old_bet_data = found
                break

    if not old_bet_data:
        return await interaction.followup.send(f"❌ Bet ID `{bet_id}` not found.", ephemeral=True)


    key_suffix = target_user_key[len(guild_prefix):]
    owner_id = int(key_suffix) if key_suffix.isdigit() else None

    is_admin = interaction.user.guild_permissions.administrator or is_superuser(interaction.user.id)
    is_staff = any(r.name.lower() in ['mod', 'staff', 'admin'] for r in interaction.user.roles)
    is_owner = owner_id is not None and owner_id == interaction.user.id

    if not (is_owner or is_admin or is_staff):
        return await interaction.followup.send("❌ You don't have permission to edit this bet.", ephemeral=True)

    owner_member = None
    if owner_id is not None:
        owner_member = interaction.guild.get_member(owner_id)
        if owner_member is None:
            try:
                owner_member = await interaction.guild.fetch_member(owner_id)
            except discord.HTTPException:
                owner_member = None

    owner_name = owner_member.display_name if owner_member else old_bet_data.get("user_name", "Unknown")

    forget_tail_dms(data, bet_id)
    data[target_user_key] = [b for b in data[target_user_key] if b.get('bet_id') != bet_id]

    new_bet_id = str(uuid.uuid4())[:8]
    decimal_odds = convert_to_decimal(new_odds)
    display_odds = format_odds(new_odds)


    old_status = old_bet_data.get("status", "Pending")
    if old_status == "Win":
        new_profit = round((new_units * decimal_odds) - new_units, 2)
    elif old_status == "Loss":
        new_profit = -float(new_units)
    elif old_status in ("Pending", "Void", "Push"):
        new_profit = 0.0
    else:
        new_profit = old_bet_data.get("profit", 0.0)

    new_bet = {
        "bet_id": new_bet_id, "sport": sport.value, "pick": new_pick,
        "units": new_units, "odds": decimal_odds, "original_odds": new_odds,
        "status": old_status, "profit": new_profit, "user_name": owner_name,
        "timestamp": old_bet_data.get(
            "timestamp",
            datetime.datetime.now(get_guild_tz(interaction.guild.id)).isoformat()
        )
    }

    
    if old_bet_data.get("settled_at"):
        new_bet["settled_at"] = old_bet_data["settled_at"]

    data[target_user_key].append(new_bet)
    save_data(data)

    try:
        async for message in interaction.channel.history(limit=50):
            if message.author == bot.user and message.embeds:
                footer = message.embeds[0].footer.text
                if footer and bet_id in footer:
                    await message.delete()
                    break
    except Exception:
        pass

    embed = discord.Embed(
        color=discord.Color.blue(),
        description=f"**{new_pick}** • `{new_units}u` • `{display_odds}`"
    )
    embed.set_author(
        name=f"{owner_name}'s {sport.value} Bet (Edited)",
        icon_url=owner_member.display_avatar.url if owner_member else None
    )
    local_time = interaction.created_at.astimezone(get_guild_tz(interaction.guild.id))
    embed.set_footer(text=f"ID: {new_bet_id} • {local_time.strftime('%I:%M %p')}")

    try:
        await interaction.channel.send(embed=embed)
    except discord.HTTPException as exc:
        log.error("Failed to post edited bet slip: %s", exc)

    await interaction.followup.send(f"✅ Bet `{bet_id}` replaced with `{new_bet_id}`.", ephemeral=True)


@bot.tree.command(name="cashout", description="Settle a bet early via profit/loss amount or specific odds")
@app_commands.describe(
    bet_id="The ID of the bet to cash out",
    payout_amount="Net profit/loss in units (e.g. -0.5 or +1.8)",
    cashout_odds="Cashout odds in decimal (e.g. 1.5)"
)
async def cashout(interaction: discord.Interaction, bet_id: str, payout_amount: float = None, cashout_odds: float = None):
    user_key = f"{interaction.guild.id}_{interaction.user.id}"
    data = get_data()

    if user_key not in data:
        return await interaction.response.send_message("No history found.", ephemeral=True)

    bet_to_pull = next((b for b in data[user_key] if b['bet_id'] == bet_id), None)
    if not bet_to_pull:
        return await interaction.response.send_message(f"Bet ID `{bet_id}` not found.", ephemeral=True)

    original_stake = float(bet_to_pull["units"])

    if payout_amount is not None:
        actual_profit = round(payout_amount, 2)
        display_val = f"{payout_amount:+}u P/L"
    elif cashout_odds is not None:
        actual_profit = round((original_stake * cashout_odds) - original_stake, 2)
        display_val = f"{cashout_odds} Odds"
    else:
        return await interaction.response.send_message("Please provide either `payout_amount` or `cashout_odds__`.", ephemeral=True)

    bet_to_pull["status"] = "Cashed Out"
    bet_to_pull["profit"] = actual_profit
    stamp_settled(bet_to_pull, interaction.guild.id)
    save_data(data)

    asyncio.create_task(mirror_settle_reaction(bet_id, "Cashed Out"))

    color = discord.Color.blue() if actual_profit >= 0 else discord.Color.orange()
    embed = discord.Embed(title="💰 BET CASHED OUT", color=color)
    embed.add_field(name="Event", value=f"`{bet_to_pull['pick']}`", inline=False)
    embed.add_field(name="Method", value=f"`{display_val}`", inline=True)
    embed.add_field(name="Resulting P/L", value=f"**{'+' if actual_profit > 0 else ''}{actual_profit}u**", inline=True)
    embed.set_footer(text=f"ID: {bet_id}")

    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="leaderboard", description="Show top bettors by timeframe")
async def leaderboard(interaction: discord.Interaction):
    await interaction.response.defer() 
    
    data = get_data()
    view = LeaderboardView(data, interaction.guild.id, interaction.guild.name)

    if not view.get_filtered_stats():
        return await interaction.followup.send("No bets recorded for this server yet.", ephemeral=True)

    await interaction.followup.send(embed=view.create_embed(), view=view)

@bot.tree.command(name="weekly", description="Show the weekly leaderboard (Mon–Sun), current or a past week")
@app_commands.describe(weeks_ago="0 = this week, 1 = last week, up to 4 weeks back")
async def weekly(interaction: discord.Interaction, weeks_ago: app_commands.Range[int, 0, LeaderboardView.MAX_WEEKS_BACK] = 0):
    await interaction.response.defer()

    data = get_data()
    guild_prefix = f"{interaction.guild.id}_"
    has_bets = any(
        key.startswith(guild_prefix) and isinstance(bets, list) and bets
        for key, bets in data.items()
    )
    if not has_bets:
        return await interaction.followup.send("No bets recorded for this server yet.", ephemeral=True)

    view = LeaderboardView(
        data, interaction.guild.id, interaction.guild.name,
        timeframe="Weekly", week_offset=weeks_ago,
    )
    await interaction.followup.send(embed=view.create_embed(), view=view)


@bot.tree.command(name="serverstats", description="View overall betting statistics for the entire server")
async def serverstats(interaction: discord.Interaction):
    await interaction.response.defer() 
    data = get_data()
    guild_prefix = f"{interaction.guild.id}_"

    total_wins = 0
    total_losses = 0
    total_staked = 0.0
    total_pnl = 0.0
    user_pnls = {}

    for key, bets in data.items():
        if not key.startswith(guild_prefix):
            continue

        user_pnl = 0.0
        user_name = "Unknown"

        for b in bets:
            user_name = b.get("user_name", "Unknown")
            status = b.get("status")
            
            if status in ["Win", "Loss", "Cashed Out"]:
                total_staked += float(b["units"])
            
            if status == "Win":
                total_wins += 1
            elif status == "Loss":
                total_losses += 1

            profit = float(b.get("profit", 0.0))
            total_pnl += profit
            user_pnl += profit

        if bets:
            user_pnls[user_name] = user_pnls.get(user_name, 0.0) + user_pnl

    total_settled = total_wins + total_losses
    winrate = round((total_wins / total_settled) * 100, 1) if total_settled > 0 else 0
    roi = round((total_pnl / total_staked) * 100, 1) if total_staked > 0 else 0
    
    if user_pnls:
        leader = max(user_pnls, key=user_pnls.get)
        leader_pnl = round(user_pnls[leader], 2)
        leader_str = f"**{leader}** (+{leader_pnl}u)" if leader_pnl > 0 else f"**{leader}** ({leader_pnl}u)"
    else:
        leader_str = "N/A"

    embed = discord.Embed(title=f"📊 {interaction.guild.name} Server Stats", color=discord.Color.gold())
    embed.add_field(name="Total Record", value=f"`{total_wins}W - {total_losses}L`", inline=True)
    embed.add_field(name="Win Rate", value=f"`{winrate}%`", inline=True)
    embed.add_field(name="Global ROI", value=f"`{roi}%`", inline=True)
    embed.add_field(name="Total Units Wagered", value=f"`{round(total_staked, 2)}u`", inline=True)
    embed.add_field(name="Server Net P/L", value=f"`{round(total_pnl, 2)}u`", inline=True)
    embed.add_field(name="Server Leader 👑", value=leader_str, inline=True)

    await interaction.followup.send(embed=embed)



PNL_RANGES: dict[str, datetime.timedelta | None] = {
    "1D": datetime.timedelta(days=1),
    "7D": datetime.timedelta(days=7),
    "1M": datetime.timedelta(days=30),
    "6M": datetime.timedelta(days=182),
    "1Y": datetime.timedelta(days=365),
    "ALL": None,
}

SETTLED_STATUSES = ("Win", "Loss", "Cashed Out", "Void")


CHART_BG = "#1a1a19"
CHART_INK = "#ffffff"
CHART_MUTED = "#898781"
CHART_GRID = "#2c2c2a"
CHART_UP = "#0ca30c"
CHART_DOWN = "#d03b3b"


def bet_settle_time(bet: dict, tz: ZoneInfo) -> datetime.datetime | None:
    """When a bet's profit hit the books.

    Falls back to the placement timestamp for bets graded before `settled_at`
    was recorded, so the curve still covers the full history.
    """
    raw = bet.get("settled_at") or bet.get("timestamp")
    if not raw:
        return None
    try:
        dt = datetime.datetime.fromisoformat(str(raw))
    except (TypeError, ValueError):
        return None
    return dt.replace(tzinfo=tz) if dt.tzinfo is None else dt.astimezone(tz)


def collect_settled_bets(
    data: dict, guild_id: int | str, tz: ZoneInfo, user_id: int | str | None = None
) -> list[tuple[datetime.datetime, dict]]:
    """Every graded bet in the guild, oldest first, paired with its settle time.

    Pass `user_id` to narrow the curve to a single bettor.
    """
    prefix = f"{guild_id}_"
    only_key = f"{guild_id}_{user_id}" if user_id is not None else None
    events: list[tuple[datetime.datetime, dict]] = []

    for key, bets in data.items():
        if only_key is not None:
            if key != only_key:
                continue
        elif not key.startswith(prefix):
            continue
        if not isinstance(bets, list):
            continue
        for b in bets:
            if b.get("status") not in SETTLED_STATUSES:
                continue
            when = bet_settle_time(b, tz)
            if when is not None:
                events.append((when, b))

    events.sort(key=lambda e: e[0])
    return events


def build_pnl_window(
    events: list[tuple[datetime.datetime, dict]], range_key: str, tz: ZoneInfo
) -> tuple[list[tuple[datetime.datetime, float]], dict]:
    """Cumulative P/L curve plus summary stats for one time range.

    Points run from the window's left edge to now, so the line always spans the
    full plot even when nothing settled recently. Stats cover the window only,
    except `total`, which stays all-time.
    """
    now = datetime.datetime.now(tz)
    span = PNL_RANGES[range_key]
    cutoff = now - span if span else None

    points: list[tuple[datetime.datetime, float]] = []
    window_bets: list[dict] = []
    running = 0.0

    for when, bet in events:
        profit = float(bet.get("profit", 0.0) or 0.0)

       
        if cutoff is not None and when < cutoff:
            running += profit
            continue

        if not points:
            points.append((cutoff if cutoff is not None else when, running))

        running += profit
        points.append((when, running))
        window_bets.append(bet)

    if not points:
        
        left = cutoff if cutoff is not None else now - datetime.timedelta(days=1)
        points.append((left, running))
    points.append((now, running))

    wins = sum(1 for b in window_bets if b.get("status") == "Win")
    losses = sum(1 for b in window_bets if b.get("status") == "Loss")
    staked = sum(
        float(b.get("units", 0.0) or 0.0) for b in window_bets if b.get("status") != "Void"
    )
    change = points[-1][1] - points[0][1]
    settled = wins + losses

    stats = {
        "total": running,
        "change": change,
        "wins": wins,
        "losses": losses,
        "staked": staked,
        "count": len(window_bets),
        "winrate": (wins / settled * 100) if settled else 0.0,
        "roi": (change / staked * 100) if staked > 0 else 0.0,
    }
    return points, stats


def render_pnl_chart(
    points: list[tuple[datetime.datetime, float]], stats: dict, range_key: str, chart_title: str
) -> bytes:
    """Rasterise the equity curve to a PNG.

    Pure CPU and pyplot-free (so it is thread-safe) — call it in an executor.
    """
    xs = [p[0].replace(tzinfo=None) for p in points]
    ys = [p[1] for p in points]
    color = CHART_UP if stats["change"] >= 0 else CHART_DOWN

    fig = Figure(figsize=(9, 3.6), dpi=160, facecolor=CHART_BG)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    ax.set_facecolor(CHART_BG)

    
    ax.step(xs, ys, where="post", color=color, linewidth=1.8, solid_joinstyle="round", zorder=3)

    low, high = min(ys), max(ys)
    pad = (high - low) * 0.15 or 1.0
    floor, ceiling = low - pad, high + pad
    ax.set_ylim(floor, ceiling)

    left, right = xs[0], xs[-1]
    if left == right:
        right = left + datetime.timedelta(hours=1)
    ax.set_xlim(left, right)

    ax.fill_between(xs, ys, floor, step="post", color=color, alpha=0.16, linewidth=0, zorder=2)

   
    ax.axhline(ys[0], color=CHART_MUTED, linewidth=0.9, linestyle=(0, (4, 4)), alpha=0.7, zorder=1)

    ax.grid(True, axis="y", color=CHART_GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(CHART_GRID)

    ax.tick_params(colors=CHART_MUTED, labelsize=8, length=0, pad=6)

    ax.yaxis.set_major_locator(MaxNLocator(nbins=6, steps=[1, 2, 5, 10]))

    def unit_tick(value, _pos):

        ticks = ax.get_yticks()
        step = min((abs(b - a) for a, b in zip(ticks, ticks[1:])), default=1.0)
        decimals = 0 if step >= 1 else 1 if step >= 0.1 else 2
        if abs(value) < step / 100:
            return "0u"
        return f"{value:+,.{decimals}f}u"

    ax.yaxis.set_major_formatter(FuncFormatter(unit_tick))

    locator = mdates.AutoDateLocator(minticks=3, maxticks=7)
    ax.xaxis.set_major_locator(locator)
    ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))
    ax.xaxis.get_offset_text().set_color(CHART_MUTED)
    ax.xaxis.get_offset_text().set_fontsize(8)

    ax.annotate(
        f"{ys[-1]:+,.2f}u",
        xy=(xs[-1], ys[-1]),
        xytext=(-6, 8),
        textcoords="offset points",
        ha="right",
        color=color,
        fontsize=10,
        fontweight="bold",
        zorder=4,
    )
    ax.set_title(
        f"{chart_title} · {'All-Time' if range_key == 'ALL' else f'Past {range_key}'}",
        color=CHART_INK,
        fontsize=11,
        loc="left",
        pad=12,
    )

    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor=CHART_BG, bbox_inches="tight", pad_inches=0.3)
    return buf.getvalue()


class PnLRangeButton(ui.Button):
    def __init__(self, range_key: str, selected: bool, row: int):
        super().__init__(
            label=range_key,
            style=discord.ButtonStyle.primary if selected else discord.ButtonStyle.secondary,
            row=row,
        )
        self.range_key = range_key

    async def callback(self, interaction: discord.Interaction):
        await self.view.set_range(interaction, self.range_key)


def chart_safe_name(name: str) -> str:
    """matplotlib's default font has no emoji glyphs, which would draw as tofu."""
    cleaned = "".join(c for c in name if ord(c) <= 0xFFFF).strip()
    return cleaned or "Bettor"


class PnLView(ui.View):
    """Range-switchable P/L curve, shared by /serverpnl and /personalpnl."""

    def __init__(
        self,
        *,
        title: str,
        chart_title: str,
        file_prefix: str,
        events: list,
        tz: ZoneInfo,
        thumbnail: str | None = None,
        range_key: str = "ALL",
    ):
        super().__init__(timeout=180)
        self.title = title
        self.chart_title = chart_title
        self.file_prefix = file_prefix
        self.events = events
        self.tz = tz
        self.thumbnail = thumbnail
        self.range_key = range_key
        self.message = None
        self._render = 0
        self._sync_buttons()

    def _sync_buttons(self) -> None:
        self.clear_items()
        for i, key in enumerate(PNL_RANGES):
            self.add_item(PnLRangeButton(key, key == self.range_key, row=0 if i < 5 else 1))

    def _build_embed(self, stats: dict) -> discord.Embed:
        color = CHART_UP if stats["change"] >= 0 else CHART_DOWN
        label = "All-Time" if self.range_key == "ALL" else f"Past {self.range_key}"

        embed = discord.Embed(title=self.title, color=discord.Color.from_str(color))
        if self.thumbnail:
            embed.set_thumbnail(url=self.thumbnail)
        embed.add_field(name="Net P/L (All-Time)", value=f"`{stats['total']:+,.2f}u`", inline=True)
        embed.add_field(name=f"Change ({label})", value=f"`{stats['change']:+,.2f}u`", inline=True)
        embed.add_field(name="ROI", value=f"`{stats['roi']:+.1f}%`", inline=True)
        embed.add_field(name="Record", value=f"`{stats['wins']}W-{stats['losses']}L`", inline=True)
        embed.add_field(name="Win Rate", value=f"`{stats['winrate']:.1f}%`", inline=True)
        embed.add_field(name="Units Wagered", value=f"`{stats['staked']:,.2f}u`", inline=True)
        embed.set_footer(
            text=f"{stats['count']} bets graded in range • times in {self.tz.key}"
        )
        return embed

    async def build(self) -> tuple[discord.Embed, discord.File]:
        points, stats = build_pnl_window(self.events, self.range_key, self.tz)
        png = await asyncio.get_event_loop().run_in_executor(
            None, render_pnl_chart, points, stats, self.range_key, self.chart_title
        )

       
        self._render += 1
        filename = f"{self.file_prefix}_{self.range_key.lower()}_{self._render}.png"

        embed = self._build_embed(stats)
        embed.set_image(url=f"attachment://{filename}")
        return embed, discord.File(io.BytesIO(png), filename=filename)

    async def set_range(self, interaction: discord.Interaction, range_key: str) -> None:
        if range_key == self.range_key:
            return await interaction.response.defer()

        self.range_key = range_key
        self._sync_buttons()
        await interaction.response.defer()

        embed, file = await self.build()
        await interaction.edit_original_response(embed=embed, attachments=[file], view=self)

    async def on_timeout(self) -> None:
        for item in self.children:
            item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: ui.Item):
        log.error("P/L view error in %s: %s", item, error)
        traceback.print_exception(type(error), error, error.__traceback__)


@bot.tree.command(name="serverpnl", description="Graph the server's cumulative Profit/Loss over time")
async def serverpnl(interaction: discord.Interaction):
    await interaction.response.defer()

    tz = get_guild_tz(interaction.guild.id)
    events = collect_settled_bets(get_data(), interaction.guild.id, tz)

    if not events:
        return await interaction.followup.send(
            "📉 No settled bets in this server yet — nothing to graph.", ephemeral=True
        )

    view = PnLView(
        title=f"📈 {interaction.guild.name} — Server P/L",
        chart_title="Cumulative Server P/L",
        file_prefix="serverpnl",
        events=events,
        tz=tz,
    )
    embed, file = await view.build()
    view.message = await interaction.followup.send(embed=embed, file=file, view=view)


@bot.tree.command(name="personalpnl", description="Graph a bettor's cumulative Profit/Loss over time")
@app_commands.describe(user="The bettor to graph (defaults to you)")
async def personalpnl(interaction: discord.Interaction, user: discord.Member = None):
    await interaction.response.defer()

    target = user or interaction.user

    if is_private_bettor(target.id) and not can_view_private(interaction.user):
        return await interaction.followup.send(PRIVATE_DENIED, ephemeral=True)

    tz = get_guild_tz(interaction.guild.id)
    events = collect_settled_bets(get_data(), interaction.guild.id, tz, user_id=target.id)

    if not events:
        who = "You have" if target.id == interaction.user.id else f"**{target.display_name}** has"
        return await interaction.followup.send(
            f"📉 {who} no settled bets in this server yet — nothing to graph.", ephemeral=True
        )

    name = chart_safe_name(target.display_name)
    view = PnLView(
        title=f"📈 {target.display_name} — P/L",
        chart_title=f"{name}'s Cumulative P/L",
        file_prefix="personalpnl",
        events=events,
        tz=tz,
        thumbnail=target.display_avatar.url,
    )
    embed, file = await view.build()
    view.message = await interaction.followup.send(embed=embed, file=file, view=view)


@bot.tree.command(name="profile", description="View a bettor's full profile and sport stats")
async def profile(interaction: discord.Interaction, user: discord.Member = None):
    await interaction.response.defer() 
    target_user = user or interaction.user

    if is_private_bettor(target_user.id) and not can_view_private(interaction.user):
        return await interaction.followup.send(PRIVATE_DENIED, ephemeral=True)

    data = get_data()
    user_key = f"{interaction.guild.id}_{target_user.id}"
    user_bets = data.get(user_key, [])

    if not user_bets:
        return await interaction.followup.send(f"No data found for {target_user.display_name}.", ephemeral=True)

    settled_bets = [b for b in user_bets if b['status'] in ["Win", "Loss"]]
    wins = len([b for b in settled_bets if b['status'] == "Win"])
    losses = len([b for b in settled_bets if b['status'] == "Loss"])
    total_pnl = round(sum(float(b['profit']) for b in user_bets), 2)
    pending_count = len([b for b in user_bets if b.get('status') == 'Pending'])

    total_staked = sum(float(b['units']) for b in user_bets if b['status'] in ["Win", "Loss", "Cashed Out"])
    wr = round((wins / len(settled_bets) * 100), 1) if settled_bets else 0
    roi = round((total_pnl / total_staked * 100), 1) if total_staked > 0 else 0
    avg_odds = round(sum(float(b['odds']) for b in user_bets) / len(user_bets), 2) if user_bets else 0
    avg_units = round(sum(float(b['units']) for b in user_bets) / len(user_bets), 2) if user_bets else 0

    embed = discord.Embed(title=f"👤 {target_user.display_name.upper()}'S BETTING PROFILE", color=discord.Color.red())
    embed.set_thumbnail(url=target_user.display_avatar.url)

    if pending_count > 0:
        embed.description = f"⏳ **{pending_count} pending bet{'s' if pending_count != 1 else ''}**"

    embed.add_field(name="📊 RECORD", value=f"`{wins}W-{losses}L`", inline=True)
    embed.add_field(name="🎯 WINRATE", value=f"`{wr}%`", inline=True)
    embed.add_field(name="💰 P/L", value=f"`{total_pnl}u`", inline=True)
    embed.add_field(name="📈 ROI", value=f"`{roi}%`", inline=True)
    embed.add_field(name="🎲 AVG ODDS", value=f"`{avg_odds}`", inline=True)
    embed.add_field(name="📦 AVG UNITS", value=f"`{avg_units}u`", inline=True)

    sport_stats = ""
    for sport in SPORTS_LIST:
        s_bets = [b for b in user_bets if b.get('sport') == sport]
        if not s_bets:
            continue
        s_settled = [b for b in s_bets if b['status'] in ["Win", "Loss"]]
        s_wins = len([b for b in s_settled if b['status'] == "Win"])
        s_losses = len([b for b in s_settled if b['status'] == "Loss"])
        s_pnl = round(sum(float(b['profit']) for b in s_bets), 2)
        pnl_str = f"+{s_pnl}u" if s_pnl > 0 else f"{s_pnl}u"
        sport_stats += f"**{sport}**: `{s_wins}W-{s_losses}L` | `{pnl_str}`\n"

    embed.add_field(name="🏟️ SPORT BREAKDOWN", value=sport_stats or "No sports tracked yet.", inline=False)

    await interaction.followup.send(embed=embed)


@bot.tree.command(name="edithistory", description="ADMIN ONLY: Manually override a bet's details and exact profit.")
@app_commands.describe(
    bet_id="The ID of the bet to modify",
    new_pick="The updated event/pick name",
    new_units="The updated wager amount",
    new_odds="The updated odds",
    status="The final status (Win, Loss, Void, etc.)",
    result_units="The exact profit/loss in units (e.g., 0.8 or -1.5)"
)
@app_commands.choices(status=[
    Choice(name="Win", value="Win"),
    Choice(name="Loss", value="Loss"),
    Choice(name="Void", value="Void"),
    Choice(name="Pending", value="Pending"),
    Choice(name="Cashed Out", value="Cashed Out")
])
@admin_or_superuser()
async def edithistory(interaction: discord.Interaction, bet_id: str, new_pick: str, new_units: float, new_odds: float, status: Choice[str], result_units: float):
    await interaction.response.defer(ephemeral=True)

    data = get_data()
    guild_prefix = f"{interaction.guild.id}_"
    target_user_key = None
    bet_to_fix = None

    for key, bets in data.items():
        if key.startswith(guild_prefix):
            bet_to_fix = next((b for b in bets if b['bet_id'] == bet_id), None)
            if bet_to_fix:
                target_user_key = key
                break

    if not bet_to_fix:
        return await interaction.followup.send(f"❌ Could not find bet `{bet_id}`.", ephemeral=True)

    decimal_odds = convert_to_decimal(new_odds)
    bet_to_fix.update({
        "pick": new_pick, "units": new_units, "original_odds": new_odds,
        "odds": decimal_odds, "status": status.value, "profit": round(result_units, 2)
    })
    if status.value == "Pending":
        bet_to_fix.pop("settled_at", None)
    else:
        stamp_settled(bet_to_fix, interaction.guild.id)
    save_data(data)

    owner_name = bet_to_fix.get('user_name', 'Unknown')
    pnl_str = f"{'+' if result_units > 0 else ''}{result_units}u"

    embed = discord.Embed(title="✅ History Overwritten", color=discord.Color.green())
    embed.add_field(name="User", value=owner_name, inline=True)
    embed.add_field(name="Result", value=f"**{status.value}** ({pnl_str})", inline=True)
    embed.set_footer(text=f"ID: {bet_id} • Manual Override")

    await interaction.followup.send(embed=embed, ephemeral=True)


async def apply_veritas_branding(client: commands.Bot) -> None:
    """Per-server names and avatars: Veritas, and the translator server."""
    await apply_guild_branding(client, VERITAS_GUILD_ID, VERITAS_NAME, VERITAS_AVATAR_PATHS)
    await apply_guild_branding(client, TRANSLATOR_BRAND_GUILD_ID, TRANSLATOR_BRAND_NAME, TRANSLATOR_AVATAR_PATHS)


async def apply_guild_branding(client: commands.Bot, guild_id: int, name: str, avatar_paths: tuple[str, ...]) -> None:
    """Rename the bot and swap its avatar in one server only. Other servers keep the defaults."""
    guild = client.get_guild(guild_id)
    if guild is None or guild.me is None:
        return

    if guild.me.nick != name:
        try:
            await guild.me.edit(nick=name)
            log.info("Set nickname to %s in %s", name, guild.name)
        except Exception as exc:
            log.error("Failed to set nickname in %s: %s", guild.name, exc)

    avatar_path = next((p for p in avatar_paths if os.path.isfile(p)), None)
    if avatar_path is None:
        log.warning("Avatar for %s not found at %s; skipping avatar.", guild.name, " or ".join(avatar_paths))
        return
    with open(avatar_path, "rb") as f:
        avatar_data = f.read()

    digest = hashlib.sha256(avatar_data).hexdigest()
    data = get_data()
    branding = data.setdefault("__branding__", {})
    if branding.get(str(guild_id)) == digest:
        return
    try:
        await guild.me.edit(avatar=avatar_data)
        branding[str(guild_id)] = digest
        save_data(data)
        log.info("Updated avatar in %s", guild.name)
    except Exception as exc:
        log.error("Failed to set avatar in %s: %s", guild.name, exc)



def _discord_date(iso: str | None) -> str:
    """Render an ISO timestamp as a Discord date, or '?' if missing."""
    if not iso:
        return "?"
    try:
        dt = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return f"<t:{int(dt.timestamp())}:D>"
    except ValueError:
        return iso[:10]


def get_subs() -> dict:
    """Crypto/manual subscription state. Kept out of bets.json so the 30s payment
    poll doesn't re-read the whole bet history."""
    if os.path.exists(SUBS_FILE):
        with open(SUBS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_subs(subs: dict) -> None:
    tmp = SUBS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(subs, f, indent=2, ensure_ascii=False)
    os.replace(tmp, SUBS_FILE)


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _parse_utc(iso: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _format_units(units: int, decimals: int) -> str:
    """Base units as a plain amount, at least 2 places: (40370000, 6) -> 40.37."""
    whole, frac = divmod(units, 10 ** decimals)
    frac_s = str(frac).rjust(decimals, "0").rstrip("0") if decimals else ""
    return f"{whole}.{frac_s.ljust(2, '0')}"


def _coin_decimals(network: str, coin: str) -> int:
    cfg = CRYPTO_NETWORKS[network]
    return cfg["tokens"][coin][1] if coin in cfg["tokens"] else cfg["native"][1]


def _is_native(network: str, coin: str) -> bool:
    return coin == CRYPTO_NETWORKS[network]["native"][0]


def _explorer_url(network: str, tx: str) -> str:
    return CRYPTO_NETWORKS[network]["explorer"] + tx


def _tx_key(network: str, tx: str) -> str:
    return f"{network}:{tx if network == 'solana' else tx.lower()}"


def _inv_network(inv: dict) -> str:
    return inv.get("network", "polygon")


def crypto_ready() -> bool:
    return bool(CRYPTO_ADDRESSES)


def crypto_coins(network: str) -> list[str]:
    cfg = CRYPTO_NETWORKS[network]
    return [c for c in [*cfg["tokens"], cfg["native"][0]] if (network, c) in CRYPTO_ADDRESSES]


def crypto_networks() -> list[str]:
    return [net for net in CRYPTO_NETWORKS if crypto_coins(net)]


def active_crypto_sub(user_id: int | str) -> dict | None:
    m = get_subs().get("members", {}).get(str(user_id))
    if m and m.get("active") and _parse_utc(m["expires_at"]) > _utcnow():
        return m
    return None


def _prune_invoices(subs: dict) -> bool:
    """Drop requests too old to ever match, and old paid ones. True if any went."""
    invoices = subs.get("invoices", {})
    now = _utcnow()
    grace_cutoff = now - datetime.timedelta(hours=CRYPTO_LATE_GRACE_HOURS)
    paid_cutoff = now - datetime.timedelta(days=90)
    stale = [
        iid for iid, inv in invoices.items()
        if (inv["status"] == "open" and _parse_utc(inv["created_at"]) < grace_cutoff)
        or (inv["status"] == "paid" and _parse_utc(inv["created_at"]) < paid_cutoff)
    ]
    for iid in stale:
        del invoices[iid]
    return bool(stale)


def _cents(units: int, decimals: int) -> int:
    """Base units to whole cents (for a $1 stablecoin), ignoring dust below a cent."""
    return units * 100 // 10 ** decimals


_price_cache: dict = {"at": 0.0, "prices": {}}


async def fetch_usd_prices() -> dict[str, float]:
    """CoinGecko USD prices for every network's native coin, cached for a minute."""
    now = asyncio.get_running_loop().time()
    if _price_cache["prices"] and now - _price_cache["at"] < 60:
        return _price_cache["prices"]
    ids = ",".join(cfg["native"][2] for cfg in CRYPTO_NETWORKS.values())
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
        async with session.get(
            "https://api.coingecko.com/api/v3/simple/price", params={"ids": ids, "vs_currencies": "usd"}
        ) as resp:
            resp.raise_for_status()
            body = await resp.json()
    prices = {cg_id: float(v["usd"]) for cg_id, v in body.items() if v.get("usd")}
    _price_cache.update(at=now, prices=prices)
    return prices


async def get_or_create_crypto_invoice(user_id: int, network: str, coin: str) -> dict | None:
    """The user's current request for this network and coin, or a new one.

    Stablecoins get a whole-cent amount no other open request on the same network
    and coin is using. Native coins get SUB_PRICE_USD converted at the current
    price, locked until the request expires. Returns None when every stablecoin
    amount is taken; raises if a native price can't be fetched.
    """
    subs = get_subs()
    invoices = subs.setdefault("invoices", {})
    now = _utcnow()
    _prune_invoices(subs)

    for inv in invoices.values():
        if (inv["user_id"] == str(user_id) and inv["status"] == "open" and _inv_network(inv) == network
                and inv.get("token") == coin and _parse_utc(inv["expires_at"]) > now):
            return inv

    decimals = _coin_decimals(network, coin)
    invoice = {
        "id": str(uuid.uuid4())[:8],
        "user_id": str(user_id),
        "network": network,
        "token": coin,
        "decimals": decimals,
        "created_at": now.isoformat(),
        "expires_at": (now + datetime.timedelta(minutes=CRYPTO_INVOICE_MINUTES)).isoformat(),
        "status": "open",
    }

    if _is_native(network, coin):
        price = (await fetch_usd_prices())[CRYPTO_NETWORKS[network]["native"][2]]
        places = min(decimals, max(2, math.ceil(math.log10(price * 100))))
        shown = math.ceil(SUB_PRICE_USD / price * 10 ** places)
        invoice.update(native=True, price_usd=price, amount_units=shown * 10 ** (decimals - places))
    else:
        taken = {
            _cents(inv["amount_units"], inv.get("decimals", 6)) for inv in invoices.values()
            if inv["status"] == "open" and _inv_network(inv) == network and inv.get("token") == coin
        }
        free = [c for c in range(CRYPTO_AMOUNT_MIN_CENTS, CRYPTO_AMOUNT_MAX_CENTS + 1) if c not in taken]
        if not free:
            return None
        invoice["amount_units"] = random.choice(free) * 10 ** decimals // 100

    subs = get_subs()
    subs.setdefault("invoices", {})[invoice["id"]] = invoice
    save_subs(subs)
    return invoice


async def _dm_user(user_id: int | str, content: str) -> None:
    try:
        user = await bot.fetch_user(int(user_id))
        await user.send(content)
    except Exception:
        pass


async def grant_sub(user_id: int | str, days: int, method: str, tx: str | None = None) -> datetime.datetime:
    """Record a sub (extending any active one) and give the sub role."""
    uid = str(user_id)
    try:
        username = (await bot.fetch_user(int(uid))).name
    except Exception:
        username = None

    subs = get_subs()
    members = subs.setdefault("members", {})
    now = _utcnow()
    current = members.get(uid)
    if current and current.get("active") and _parse_utc(current["expires_at"]) > now:
        expires = _parse_utc(current["expires_at"]) + datetime.timedelta(days=days)
        since = current["since"]
    else:
        expires = now + datetime.timedelta(days=days)
        since = now.isoformat()
    members[uid] = {
        "method": method,
        "since": since,
        "expires_at": expires.isoformat(),
        "active": True,
        "reminded": False,
        "username": username or (current or {}).get("username"),
        "last_tx": tx or (current or {}).get("last_tx"),
    }
    save_subs(subs)

    try:
        await bot.http.add_role(VERITAS_GUILD_ID, int(uid), SUB_ROLE_ID, reason=f"{method} subscription")
    except Exception as exc:
        log.error("Could not add sub role to %s: %s", uid, exc)
    return expires


async def revoke_sub(user_id: int | str, reason: str) -> bool:
    """End a crypto/manual sub now and take the role. False if there was none."""
    uid = str(user_id)
    subs = get_subs()
    m = subs.get("members", {}).get(uid)
    if not m or not m.get("active"):
        return False
    m["active"] = False
    m["expires_at"] = _utcnow().isoformat()
    save_subs(subs)
    try:
        await bot.http.remove_role(VERITAS_GUILD_ID, int(uid), SUB_ROLE_ID, reason=reason)
    except Exception as exc:
        log.error("Could not remove sub role from %s: %s", uid, exc)
    return True


def _tx_used(subs: dict, network: str, tx: str) -> bool:
    key = _tx_key(network, tx)
    return any(
        inv.get("tx") and _tx_key(_inv_network(inv), inv["tx"]) == key
        for inv in subs.get("invoices", {}).values()
    )


async def _apply_crypto_deposit(network: str, coin: str, amount: int, tx: str, right_address: bool) -> None:
    """Match one incoming stablecoin transfer to an open request by its cent amount."""
    subs = get_subs()
    seen = subs.setdefault("seen_tx", [])
    seen_key = f"{_tx_key(network, tx)}:{coin}"
    if seen_key in seen or _tx_used(subs, network, tx):
        return
    seen.append(seen_key)
    del seen[:-500]

    decimals = _coin_decimals(network, coin)
    invoice = next(
        (inv for inv in subs.get("invoices", {}).values()
         if inv["status"] == "open" and not inv.get("native") and _inv_network(inv) == network
         and inv.get("token") == coin and _cents(inv["amount_units"], inv.get("decimals", 6)) == _cents(amount, decimals)),
        None,
    ) if right_address else None

    if invoice is None:
        unmatched = subs.setdefault("unmatched", [])
        unmatched.append({
            "network": network, "tx": tx, "token": coin, "amount_units": amount,
            "decimals": decimals, "seen_at": _utcnow().isoformat(),
        })
        del unmatched[:-25]
        save_subs(subs)
        log.warning("Unmatched crypto deposit on %s: %s %s in %s", network, _format_units(amount, decimals), coin, tx)
        return

    invoice.update(status="paid", tx=tx, paid_units=amount, paid_at=_utcnow().isoformat())
    save_subs(subs)
    await _finish_crypto_payment(invoice, amount, tx)


_payment_cards: dict[str, discord.Interaction] = {}


async def _finish_crypto_payment(invoice: dict, amount: int, tx: str) -> None:
    network, coin = _inv_network(invoice), invoice["token"]
    shown = f"{_format_units(amount, invoice.get('decimals', 6))} {coin}"
    link = _explorer_url(network, tx)
    expires = await grant_sub(invoice["user_id"], SUB_PERIOD_DAYS, "Crypto", tx=tx)
    log.info("Crypto sub paid by %s (%s on %s, %s)", invoice["user_id"], shown, network, tx)
    await _dm_user(
        invoice["user_id"],
        f"✅ Payment received ({shown} on {CRYPTO_NETWORKS[network]['name']}). You're subscribed to "
        f"**Veritas Sports** until <t:{int(expires.timestamp())}:F>.\n{link}",
    )

    card = _payment_cards.pop(invoice["id"], None)
    if card is not None:
        embed = discord.Embed(
            title="Payment Received",
            description=(
                f"**{shown}** received on {CRYPTO_NETWORKS[network]['name']}.\n\n"
                f"You're subscribed until <t:{int(expires.timestamp())}:F>.\n"
                f"[View transaction]({link})"
            ),
            color=discord.Color(0x010101),
        )
        embed.set_footer(text=f"Payment ID: {invoice['id']}")
        try:
            await card.edit_original_response(embed=embed, view=None)
        except Exception:
            pass


async def _json_rpc(url: str, method: str, params: list) -> dict:
    """One JSON-RPC call. Returns the response body, or {} if the request failed."""
    def call() -> dict:
        try:
            return requests.post(
                url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, timeout=10
            ).json()
        except Exception as exc:
            log.debug("RPC %s to %s failed: %s", method, url, exc)
            return {}
    return await asyncio.get_running_loop().run_in_executor(None, call)


async def _verify_evm_payment(network: str, coin: str, tx_hash: str) -> tuple[int, datetime.datetime] | str:
    """(amount received, time sent) for a payment of this coin to its address, or why not."""
    cfg = CRYPTO_NETWORKS[network]
    name, rpc, address = cfg["name"], cfg["rpc"], CRYPTO_ADDRESSES[(network, coin)].lower()

    receipt = (await _json_rpc(rpc, "eth_getTransactionReceipt", [tx_hash])).get("result")
    if not receipt:
        return f"⏳ That transaction isn't on {name} yet. Wait a minute, and check it was sent on **{name}**."
    if receipt.get("status") != "0x1":
        return "❌ That transaction failed on-chain, so no payment went through."
    latest_hex = (await _json_rpc(rpc, "eth_blockNumber", [])).get("result")
    if not latest_hex or int(latest_hex, 16) - int(receipt["blockNumber"], 16) < cfg["confirmations"]:
        return "⏳ That payment is still confirming. Try again in a minute."

    if _is_native(network, coin):
        tx = (await _json_rpc(rpc, "eth_getTransactionByHash", [tx_hash])).get("result") or {}
        amount = int(tx.get("value") or "0x0", 16) if (tx.get("to") or "").lower() == address else 0
    else:
        contract = cfg["tokens"][coin][0]
        amount = sum(
            int(entry["data"], 16) for entry in receipt.get("logs", [])
            if (entry.get("address") or "").lower() == contract
            and len(entry.get("topics") or []) >= 3
            and entry["topics"][0].lower() == ERC20_TRANSFER_TOPIC
            and "0x" + entry["topics"][2][-40:].lower() == address
        )
    if amount <= 0:
        return f"❌ That transaction didn't send {coin} to the Veritas {coin} address on {name}."

    block = (await _json_rpc(rpc, "eth_getBlockByNumber", [receipt["blockNumber"], False])).get("result")
    if not block:
        return "⏳ Couldn't check that payment right now. Try again in a minute."
    return amount, datetime.datetime.fromtimestamp(int(block["timestamp"], 16), datetime.timezone.utc)


def _solana_token_delta(meta: dict, owner: str, mint: str) -> int:
    """How much of a token the owner's accounts gained in a transaction."""
    def balances(key: str) -> dict[int, int]:
        return {
            b["accountIndex"]: int(b["uiTokenAmount"]["amount"])
            for b in meta.get(key) or []
            if b.get("owner") == owner and b.get("mint") == mint
        }
    pre, post = balances("preTokenBalances"), balances("postTokenBalances")
    return sum(post.get(i, 0) - pre.get(i, 0) for i in set(pre) | set(post))


async def _solana_tx(signature: str) -> dict | None:
    return (await _json_rpc(CRYPTO_NETWORKS["solana"]["rpc"], "getTransaction", [
        signature, {"encoding": "jsonParsed", "commitment": "finalized", "maxSupportedTransactionVersion": 1},
    ])).get("result")


async def _verify_solana_payment(coin: str, signature: str) -> tuple[int, datetime.datetime] | str:
    """(amount received, time sent) for a payment of this coin to its address, or why not."""
    tx = await _solana_tx(signature)
    if not tx:
        return "⏳ That transaction isn't finalized on Solana yet (it takes about 30 seconds). Try again shortly."
    meta = tx.get("meta") or {}
    if meta.get("err"):
        return "❌ That transaction failed on-chain, so no payment went through."
    address = CRYPTO_ADDRESSES[("solana", coin)]

    if _is_native("solana", coin):
        keys = [k["pubkey"] if isinstance(k, dict) else k for k in tx["transaction"]["message"]["accountKeys"]]
        amount = 0
        if address in keys:
            i = keys.index(address)
            amount = meta["postBalances"][i] - meta["preBalances"][i]
    else:
        amount = _solana_token_delta(meta, address, CRYPTO_NETWORKS["solana"]["tokens"][coin][0])
    if amount <= 0:
        return f"❌ That transaction didn't send {coin} to the Veritas {coin} address on Solana."
    if not tx.get("blockTime"):
        return "⏳ Couldn't check that payment right now. Try again in a minute."
    return amount, datetime.datetime.fromtimestamp(tx["blockTime"], datetime.timezone.utc)


_TX_HASH_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
_SOLANA_SIG_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{80,90}$")


async def claim_crypto_tx(user_id: int, invoice_id: str, tx_ref: str) -> str:
    """Credit a payment by its transaction ID: always for native coins, and for
    stablecoins when the amount didn't match exactly. Returns a message for the user.

    The transfer must be this request's coin sent to that coin's address on this
    network, confirmed, big enough, sent after the request was opened, and not
    already used.
    """
    tx_ref = tx_ref.strip()
    subs = get_subs()
    invoice = subs.get("invoices", {}).get(invoice_id)
    if not invoice or invoice["user_id"] != str(user_id):
        return "❌ This payment request isn't active anymore. Run `/subscribe` to start a new one."
    if invoice["status"] == "paid":
        return "✅ This payment is already confirmed."
    network, coin = _inv_network(invoice), invoice["token"]

    if network == "solana":
        if not _SOLANA_SIG_RE.match(tx_ref):
            return "❌ That doesn't look like a Solana transaction signature (a long string of letters and numbers)."
    elif not _TX_HASH_RE.match(tx_ref):
        return "❌ That doesn't look like a transaction ID. It starts with `0x` and is 66 characters long."
    if _tx_used(subs, network, tx_ref):
        return "❌ That transaction has already been used for a subscription."

    result = (await _verify_solana_payment(coin, tx_ref) if network == "solana"
              else await _verify_evm_payment(network, coin, tx_ref))
    if isinstance(result, str):
        return result
    amount, sent_at = result

    decimals = invoice.get("decimals", 6)
    if invoice.get("native"):
        if amount < invoice["amount_units"] * CRYPTO_NATIVE_MIN_RATIO:
            return (
                f"❌ That payment was {_format_units(amount, decimals)} {coin}, short of the "
                f"{_format_units(invoice['amount_units'], decimals)} {coin} quoted. An admin can help with the difference."
            )
    elif _cents(amount, decimals) < CRYPTO_MIN_CLAIM_CENTS:
        return (
            f"❌ That payment was {_format_units(amount, decimals)} {coin}, below the "
            f"{CRYPTO_MIN_CLAIM_CENTS / 100:.2f} minimum. An admin can help with the difference."
        )
    if sent_at < _parse_utc(invoice["created_at"]) - datetime.timedelta(minutes=5):
        return "❌ That payment was sent before you started this payment request, so it can't be claimed here."

    subs = get_subs()
    invoice = subs.get("invoices", {}).get(invoice_id)
    if _tx_used(subs, network, tx_ref):
        return "❌ That transaction has already been used for a subscription."
    if not invoice or invoice["status"] != "open":
        return "✅ This payment is already confirmed."
    invoice.update(status="paid", tx=tx_ref, paid_units=amount, paid_at=_utcnow().isoformat(), claimed=True)
    key = _tx_key(network, tx_ref)
    subs["unmatched"] = [u for u in subs.get("unmatched", [])
                         if _tx_key(u.get("network", "polygon"), u["tx"]) != key]
    save_subs(subs)

    await _finish_crypto_payment(invoice, amount, tx_ref)
    return f"✅ Payment of {_format_units(amount, decimals)} {coin} confirmed. Check your DMs."


@tasks.loop(seconds=30)
async def crypto_payment_loop() -> None:
    try:
        await _scan_crypto_payments()
    except Exception as exc:
        log.error("Crypto payment scan failed: %s", exc)


async def _scan_crypto_payments() -> None:
    """Watch for stablecoin deposits on each network that has an open request.
    Native coins are confirmed by transaction ID instead."""
    if not crypto_ready():
        return
    subs = get_subs()
    changed = _prune_invoices(subs)
    if subs.pop("last_block", None) is not None:
        changed = True
    open_invoices = [inv for inv in subs.get("invoices", {}).values()
                     if inv["status"] == "open" and not inv.get("native")]
    active = {_inv_network(inv) for inv in open_invoices}
    scan = subs.setdefault("scan", {})
    for net in [n for n in scan if n not in active]:
        del scan[net]
        changed = True
    if changed:
        save_subs(subs)

    for net in active:
        oldest = min(_parse_utc(inv["created_at"]) for inv in open_invoices if _inv_network(inv) == net)
        try:
            if CRYPTO_NETWORKS[net]["kind"] == "solana":
                await _scan_solana(oldest)
            else:
                await _scan_evm(net)
        except Exception as exc:
            log.error("Crypto scan failed on %s: %s", net, exc)


async def _scan_evm(network: str) -> None:
    cfg = CRYPTO_NETWORKS[network]
    contracts = {cfg["tokens"][c][0]: c for c in cfg["tokens"] if (network, c) in CRYPTO_ADDRESSES}
    if not contracts:
        return
    recipients = list(dict.fromkeys(CRYPTO_ADDRESSES[(network, c)].lower() for c in contracts.values()))

    latest_hex = (await _json_rpc(cfg["rpc"], "eth_blockNumber", [])).get("result")
    if not latest_hex:
        return
    latest = int(latest_hex, 16) - cfg["confirmations"]
    last = get_subs().get("scan", {}).get(network)
    start = latest - int(600 / cfg["block_time"]) if last is None else last + 1
    start = max(start, latest - int(86_400 / cfg["block_time"]))

    for _ in range(10):
        if start > latest:
            break
        end = min(start + CRYPTO_MAX_BLOCK_SPAN - 1, latest)
        body = await _json_rpc(cfg["rpc"], "eth_getLogs", [{
            "fromBlock": hex(start),
            "toBlock": hex(end),
            "address": list(contracts),
            "topics": [ERC20_TRANSFER_TOPIC, None, [_topic_address(a) for a in recipients]],
        }])
        if "result" not in body:
            log.warning("Crypto scan on %s: getLogs failed for %s-%s: %s", network, start, end, body.get("error"))
            return
        for event in body["result"]:
            coin = contracts.get(event["address"].lower())
            if not coin:
                continue
            to_address = "0x" + event["topics"][2][-40:].lower()
            right_address = to_address == CRYPTO_ADDRESSES[(network, coin)].lower()
            try:
                await _apply_crypto_deposit(network, coin, int(event["data"], 16), event["transactionHash"], right_address)
            except Exception as exc:
                log.error("Crypto deposit handling failed for %s: %s", event.get("transactionHash"), exc)

        subs = get_subs()
        subs.setdefault("scan", {})[network] = end
        save_subs(subs)
        start = end + 1


async def _scan_solana(oldest_request: datetime.datetime) -> None:
    """Check each receiving token account for new finalized transfers in."""
    rpc = CRYPTO_NETWORKS["solana"]["rpc"]
    for coin, (mint, _) in CRYPTO_NETWORKS["solana"]["tokens"].items():
        owner = CRYPTO_ADDRESSES.get(("solana", coin))
        if not owner:
            continue
        accounts = (await _json_rpc(rpc, "getTokenAccountsByOwner", [
            owner, {"mint": mint}, {"encoding": "jsonParsed", "commitment": "finalized"},
        ])).get("result")
        if not accounts:
            continue

        for account in (a["pubkey"] for a in accounts.get("value", [])):
            last = get_subs().get("scan", {}).get("solana", {}).get(account)
            options = {"limit": 50, "commitment": "finalized"}
            if last:
                options["until"] = last
            sigs = (await _json_rpc(rpc, "getSignaturesForAddress", [account, options])).get("result")
            if sigs is None:
                continue

            newest_done = last
            cutoff = (oldest_request - datetime.timedelta(minutes=5)).timestamp()
            for sig in reversed(sigs):
                if not last and (sig.get("blockTime") or 0) < cutoff:
                    newest_done = sig["signature"]
                    continue
                if not sig.get("err"):
                    tx = await _solana_tx(sig["signature"])
                    if tx is None:
                        break
                    delta = _solana_token_delta(tx.get("meta") or {}, owner, mint)
                    if delta > 0:
                        try:
                            await _apply_crypto_deposit("solana", coin, delta, sig["signature"], True)
                        except Exception as exc:
                            log.error("Crypto deposit handling failed for %s: %s", sig["signature"], exc)
                newest_done = sig["signature"]

            if newest_done and newest_done != last:
                subs = get_subs()
                subs.setdefault("scan", {}).setdefault("solana", {})[account] = newest_done
                save_subs(subs)


@tasks.loop(minutes=10)
async def sub_expiry_loop() -> None:
    try:
        await _expire_subs()
    except Exception as exc:
        log.error("Sub expiry check failed: %s", exc)


async def _expire_subs() -> None:
    """Remind people a few days before a crypto/manual sub ends, then take the role."""
    subs = get_subs()
    now = _utcnow()
    to_remind, to_expire = [], []
    for uid, m in subs.get("members", {}).items():
        if not m.get("active"):
            continue
        expires = _parse_utc(m["expires_at"])
        if expires <= now:
            m["active"] = False
            to_expire.append(uid)
        elif not m.get("reminded") and expires - now <= datetime.timedelta(days=SUB_REMIND_DAYS):
            m["reminded"] = True
            to_remind.append((uid, expires))
    if not (to_remind or to_expire):
        return
    save_subs(subs)

    for uid, expires in to_remind:
        await _dm_user(
            uid,
            f"⏰ Your **Veritas Sports** subscription ends <t:{int(expires.timestamp())}:R>. "
            "Run `/subscribe` in the server to renew. Paying early adds 30 days on top.",
        )
    for uid in to_expire:
        try:
            await bot.http.remove_role(VERITAS_GUILD_ID, int(uid), SUB_ROLE_ID, reason="Subscription expired")
        except Exception as exc:
            log.error("Could not remove sub role from %s: %s", uid, exc)
        await _dm_user(uid, "Your **Veritas Sports** subscription has ended. Run `/subscribe` in the server to renew.")


def crypto_subscribers() -> list[dict]:
    """Active crypto/manual subs: discord_id, username, method, since, status, expires."""
    now = _utcnow()
    return [
        {
            "discord_id": uid,
            "username": m.get("username"),
            "method": m["method"],
            "since": m["since"],
            "status": "active",
            "expires": m["expires_at"],
        }
        for uid, m in get_subs().get("members", {}).items()
        if m.get("active") and _parse_utc(m["expires_at"]) > now
    ]


async def load_all_subs() -> tuple[list[dict], str | None]:
    """Crypto/manual subs, oldest first. The second value is kept for callers that show a note."""
    subs = crypto_subscribers()
    subs.sort(key=lambda s: _parse_utc(s["since"]) if s["since"] else _utcnow())
    return subs, None


VERITAS_BLACK = discord.Color(0x010101)


def build_subscribe_embed(user_id: int) -> discord.Embed:
    description = f"**${SUB_PRICE_USD} for {SUB_PERIOD_DAYS} days.**\n\n"
    networks = crypto_networks()
    if networks:
        names = ", ".join(CRYPTO_NETWORKS[n]["name"] for n in networks)
        description += f"Pay with crypto: USDT, USDC or the network's own coin on {names}."
    else:
        description += "Payments aren't set up yet."
    current = active_crypto_sub(user_id)
    if current:
        description += (
            f"\n\n✅ You're subscribed until <t:{int(_parse_utc(current['expires_at']).timestamp())}:D>. "
            f"Paying with crypto again adds {SUB_PERIOD_DAYS} days."
        )
    return discord.Embed(title="Subscribe to Veritas Sports", description=description, color=VERITAS_BLACK)


class SubscribeView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        if crypto_ready():
            crypto_btn = ui.Button(label="Pay with Crypto", style=discord.ButtonStyle.secondary)
            crypto_btn.callback = self.pay_crypto
            self.add_item(crypto_btn)

    async def pay_crypto(self, interaction: discord.Interaction):
        await interaction.response.edit_message(embed=build_network_embed(), view=NetworkPickerView())


def _back_button(callback) -> ui.Button:
    btn = ui.Button(label="Back", style=discord.ButtonStyle.secondary, row=1)
    btn.callback = callback
    return btn


def build_network_embed() -> discord.Embed:
    lines = []
    for net in crypto_networks():
        cfg = CRYPTO_NETWORKS[net]
        line = f"**{cfg['name']}** · {', '.join(crypto_coins(net))}"
        if cfg.get("note"):
            line += f"\n-# {cfg['note']}"
        lines.append(line)
    return discord.Embed(
        title="Pay with Crypto",
        description="Choose a network.\n\n" + "\n".join(lines),
        color=VERITAS_BLACK,
    )


class NetworkPickerView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        for net in crypto_networks():
            btn = ui.Button(label=CRYPTO_NETWORKS[net]["name"], style=discord.ButtonStyle.primary)
            btn.callback = lambda interaction, n=net: self.pick(interaction, n)
            self.add_item(btn)
        self.add_item(_back_button(self.back))

    async def pick(self, interaction: discord.Interaction, network: str):
        await interaction.response.edit_message(embed=build_coin_embed(network), view=CoinPickerView(network))

    async def back(self, interaction: discord.Interaction):
        await interaction.response.edit_message(embed=build_subscribe_embed(interaction.user.id), view=SubscribeView())


def build_coin_embed(network: str) -> discord.Embed:
    cfg = CRYPTO_NETWORKS[network]
    coins = crypto_coins(network)
    stables = [c for c in coins if not _is_native(network, c)]
    lines = []
    if stables:
        lines.append(f"**{' / '.join(stables)}:** confirmed automatically once it lands.")
    if cfg["native"][0] in coins:
        lines.append(
            f"**{cfg['native'][0]}:** price locked for {CRYPTO_INVOICE_MINUTES} minutes. "
            "After sending, you'll paste your transaction ID."
        )
    if cfg.get("note"):
        lines.append(f"-# {cfg['note']}")
    return discord.Embed(
        title=f"Pay on {cfg['name']}",
        description="Choose a coin.\n\n" + "\n".join(lines),
        color=VERITAS_BLACK,
    )


class CoinPickerView(ui.View):
    def __init__(self, network: str):
        super().__init__(timeout=None)
        self.network = network
        for coin in crypto_coins(network):
            btn = ui.Button(label=coin, style=discord.ButtonStyle.primary)
            btn.callback = lambda interaction, c=coin: self.pick(interaction, c)
            self.add_item(btn)
        self.add_item(_back_button(self.back))

    async def pick(self, interaction: discord.Interaction, coin: str):
        try:
            invoice = await get_or_create_crypto_invoice(interaction.user.id, self.network, coin)
        except Exception as exc:
            log.error("Could not create %s %s payment: %s", self.network, coin, exc)
            return await interaction.response.send_message(
                f"❌ Couldn't get the {coin} price right now. Try again in a minute, or pick a stablecoin.",
                ephemeral=True,
            )
        if invoice is None:
            return await interaction.response.send_message(
                "❌ Too many crypto payments are in progress right now. Try again in a few minutes.", ephemeral=True
            )
        await interaction.response.edit_message(embed=build_payment_card(invoice), view=PaymentCardView(invoice))
        _payment_cards[invoice["id"]] = interaction

    async def back(self, interaction: discord.Interaction):
        await interaction.response.edit_message(embed=build_network_embed(), view=NetworkPickerView())


def build_payment_card(invoice: dict) -> discord.Embed:
    """The payment screen: amount, network and address."""
    network, coin = _inv_network(invoice), invoice["token"]
    name = CRYPTO_NETWORKS[network]["name"]
    address = CRYPTO_ADDRESSES[(network, coin)]
    amount = _format_units(invoice["amount_units"], invoice.get("decimals", 6))
    deadline = int(_parse_utc(invoice["expires_at"]).timestamp())

    if invoice.get("native"):
        heading = "SEND"
        value_line = (
            f"≈ ${SUB_PRICE_USD} USD at ${invoice['price_usd']:,.2f} per {coin} · Network: **{name}**"
        )
        how = (
            f"Only send **{coin}** on **{name}**. Other coins or networks won't count and may be lost.\n"
            f"**After sending, tap I've sent it** and paste your transaction ID. "
            f"{coin} payments are confirmed by transaction ID, not detected automatically."
        )
        footer = f"Payment ID: {invoice['id']} • Price locked until the invoice expires"
    else:
        heading = "SEND EXACTLY"
        value_line = f"≈ ${amount} USD · Network: **{name}**"
        how = (
            f"Only send **{coin}** on **{name}**. Other coins or networks won't count and may be lost.\n"
            "Sent a different amount, or an exchange took its fee out? Tap **I sent a different amount**."
        )
        footer = f"Payment ID: {invoice['id']} • Waiting for payment confirmation…"

    embed = discord.Embed(
        title="Complete Payment",
        description=(
            f"Invoice expires <t:{deadline}:R>\n\n"
            f"**{heading}**\n"
            f"# {amount} {coin}\n"
            f"{value_line}\n\n"
            f"**TO ADDRESS**\n"
            f"```{address}```"
        ),
        color=VERITAS_BLACK,
    )
    embed.add_field(name="Before you send", value=how, inline=False)
    embed.set_footer(text=footer)
    return embed


class TxClaimModal(ui.Modal, title="Confirm your payment"):
    def __init__(self, invoice_id: str, network: str):
        super().__init__()
        self.invoice_id = invoice_id
        solana = network == "solana"
        self.tx_ref = ui.TextInput(
            label="Transaction signature" if solana else "Transaction ID (tx hash)",
            placeholder=(
                "Copy it from your wallet or exchange's withdrawal details"
                if solana else "0x… from your wallet or exchange's withdrawal details"
            ),
            min_length=60,
            max_length=100,
        )
        self.add_item(self.tx_ref)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            message = await claim_crypto_tx(interaction.user.id, self.invoice_id, self.tx_ref.value)
        except Exception as exc:
            log.error("Tx claim failed for %s: %s", interaction.user.id, exc)
            message = "❌ Couldn't check that payment right now. Try again in a minute."
        await interaction.followup.send(message, ephemeral=True)


class PaymentCardView(ui.View):
    def __init__(self, invoice: dict):
        super().__init__(timeout=None)
        self.invoice_id = invoice["id"]
        self.network = _inv_network(invoice)
        self.coin = invoice["token"]

        copy_btn = ui.Button(label="Copy address", style=discord.ButtonStyle.secondary)
        copy_btn.callback = self.copy_address
        self.add_item(copy_btn)
        claim_btn = ui.Button(
            label="I've sent it" if invoice.get("native") else "I sent a different amount",
            style=discord.ButtonStyle.primary if invoice.get("native") else discord.ButtonStyle.secondary,
        )
        claim_btn.callback = self.claim
        self.add_item(claim_btn)
        self.add_item(_back_button(self.back))

    async def copy_address(self, interaction: discord.Interaction):
        await interaction.response.send_message(CRYPTO_ADDRESSES[(self.network, self.coin)], ephemeral=True)

    async def claim(self, interaction: discord.Interaction):
        await interaction.response.send_modal(TxClaimModal(self.invoice_id, self.network))

    async def back(self, interaction: discord.Interaction):
        _payment_cards.pop(self.invoice_id, None)
        await interaction.response.edit_message(embed=build_coin_embed(self.network), view=CoinPickerView(self.network))


@bot.tree.command(name="subscribe", description="Subscribe to Veritas Sports")
@app_commands.guilds(discord.Object(VERITAS_GUILD_ID))
async def subscribe(interaction: discord.Interaction):
    await interaction.response.send_message(
        embed=build_subscribe_embed(interaction.user.id), view=SubscribeView(), ephemeral=True
    )


@bot.tree.command(name="grantsub", description="ADMIN ONLY: Give someone a subscription (e.g. a crypto payment that didn't match)")
@app_commands.guilds(discord.Object(VERITAS_GUILD_ID))
@app_commands.default_permissions(administrator=True)
@app_commands.describe(user="Who to subscribe", days="How many days (default 30)", method="How they paid")
@app_commands.choices(method=[Choice(name="Crypto", value="Crypto"), Choice(name="Manual", value="Manual")])
@admin_or_superuser()
async def grantsub(
    interaction: discord.Interaction, user: discord.Member,
    days: Range[int, 1, 365] = SUB_PERIOD_DAYS, method: Choice[str] = None,
):
    await interaction.response.defer(ephemeral=True)
    expires = await grant_sub(user.id, days, method.value if method else "Manual")
    await interaction.followup.send(
        f"✅ {user.mention} is subscribed until <t:{int(expires.timestamp())}:F>.", ephemeral=True
    )


@bot.tree.command(name="revokesub", description="ADMIN ONLY: End someone's crypto/manual subscription now")
@app_commands.guilds(discord.Object(VERITAS_GUILD_ID))
@app_commands.default_permissions(administrator=True)
@admin_or_superuser()
async def revokesub(interaction: discord.Interaction, user: discord.Member):
    await interaction.response.defer(ephemeral=True)
    if await revoke_sub(user.id, f"Revoked by {interaction.user}"):
        await interaction.followup.send(f"🔕 Ended {user.mention}'s subscription and removed the role.", ephemeral=True)
    else:
        await interaction.followup.send(
            f"{user.mention} has no active subscription.", ephemeral=True
        )


@bot.tree.command(name="substats", description="ADMIN ONLY: How many subscribers there are, by method")
@app_commands.guilds(discord.Object(VERITAS_GUILD_ID))
@app_commands.default_permissions(administrator=True)
@admin_or_superuser()
async def substats(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    subs, note = await load_all_subs()

    by_method: dict[str, int] = {}
    for s in subs:
        by_method[s["method"]] = by_method.get(s["method"], 0) + 1

    embed = discord.Embed(title="📊 Subscriber Stats", description=note, color=discord.Color(0x010101))
    embed.add_field(name="Total Subscribers", value=f"**{len(subs)}**", inline=False)
    embed.add_field(
        name="By Method",
        value="\n".join(f"**{m}:** {n}" for m, n in sorted(by_method.items())) or "None",
        inline=False,
    )

  
    unmatched = get_subs().get("unmatched", [])[-5:]
    if unmatched:
        embed.add_field(
            name="⚠️ Unmatched Crypto Deposits",
            value="\n".join(
                f"[{_format_units(u['amount_units'], u.get('decimals', 6))} {u['token']}]"
                f"({_explorer_url(u.get('network', 'polygon'), u['tx'])}) "
                f"• {CRYPTO_NETWORKS[u.get('network', 'polygon')]['name']} • {_discord_date(u['seen_at'])}"
                for u in reversed(unmatched)
            ),
            inline=False,
        )
    embed.set_footer(text="Live from the bot's payment records")
    await interaction.followup.send(embed=embed, ephemeral=True)


class SubMembersView(ui.View):
    PER_PAGE = 15

    def __init__(self, subs: list[dict]):
        super().__init__(timeout=180)
        self.subs = subs
        self.page = 0
        self.pages = max(1, -(-len(subs) // self.PER_PAGE))

    def create_embed(self) -> discord.Embed:
        start = self.page * self.PER_PAGE
        lines = []
        for i, s in enumerate(self.subs[start:start + self.PER_PAGE], start=start + 1):
            who = f"<@{s['discord_id']}>"
            if s["username"]:
                who += f" ({s['username']})"
            until = f" • until {_discord_date(s['expires'])}" if s.get("expires") else ""
            lines.append(f"`{i}.` {who} • **{s['method']}** • {_discord_date(s['since'])}{until}")
        embed = discord.Embed(
            title=f"👥 Subscribers ({len(self.subs)})",
            description="\n".join(lines) or "No subscribers yet.",
            color=discord.Color(0x010101),
        )
        embed.set_footer(text=f"Page {self.page + 1} of {self.pages} • oldest first")
        return embed

    @ui.button(label="⬅️ Prev", style=discord.ButtonStyle.gray)
    async def prev_btn(self, interaction: discord.Interaction, button: ui.Button):
        if self.page > 0:
            self.page -= 1
        await interaction.response.edit_message(embed=self.create_embed(), view=self)

    @ui.button(label="Next ➡️", style=discord.ButtonStyle.gray)
    async def next_btn(self, interaction: discord.Interaction, button: ui.Button):
        if self.page < self.pages - 1:
            self.page += 1
        await interaction.response.edit_message(embed=self.create_embed(), view=self)


@bot.tree.command(name="submembers", description="ADMIN ONLY: Everyone subscribed, how they subbed, and when")
@app_commands.guilds(discord.Object(VERITAS_GUILD_ID))
@app_commands.default_permissions(administrator=True)
@admin_or_superuser()
async def submembers(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    subs, note = await load_all_subs()
    view = SubMembersView(subs)
    await interaction.followup.send(content=note, embed=view.create_embed(), view=view, ephemeral=True)


@bot.tree.command(name="help", description="View all available commands and how to use the bot")
async def help(interaction: discord.Interaction):
    is_veritas = interaction.guild_id == VERITAS_GUILD_ID
    embed = discord.Embed(
        title=f"🎲 {VERITAS_NAME if is_veritas else 'Bet Tracker'} - Help Menu",
        description="Track your bets, climb the leaderboard, and analyze your ROI by sport.",
        color=discord.Color.red()
    )

    core_cmds = (
        "📝 **/bet [sport] [pick] [units] [odds]**\n"
        "Starts a new bet slip. Select your sport from the dropdown.\n\n"
        "👤 **/profile (@user)**\n"
        "Shows global stats (ROI, WR) and a sport-by-sport breakdown.\n\n"
        "📋 **/history (@user) [sport]**\n"
        "View a list of bets. You can filter by a specific sport.\n\n"
        "🏆 **/leaderboard**\n"
        "View rankings. Toggle between All-Time, Weekly, and Monthly, and jump back up to 4 weeks.\n\n"
        "📅 **/weekly (weeks_ago)**\n"
        "Jump straight to the weekly board. `weeks_ago:1` shows last week, up to 4 weeks back.\n\n"
        "💸 **/cashout [id] [payout/odds]**\n"
        "Settle a bet early before the match officially ends.\n\n"
        "✏️ **/editbet [id] [sport] [pick] [units] [odds] (@user)**\n"
        "Fix errors on a slip. \n\n"
        "🗑️ **/removebet [id]**\n"
        "Delete a specific bet. Can also use poop emoji on the slip.\n\n"
        "💰 **/pnl**\n"
        "Quick check of your total units won/lost and overall record."
    )
    
    util_cmds = (
        "⏳ **/pending (@user)**\n"
        "View and settle a user's pending bets with interactive buttons. Defaults to yourself.\n\n"
        "📋 **/pendingall**\n"
        "View all pending bets across the server. Anyone can browse; only admins/staff can settle.\n\n"
        "🛠️ **/serversettings**\n"
        "Configure limits for units and odds thresholds on this server.\n\n"
        "📊 **/serverstats**\n"
        "View total server record, win %, ROI %, units wagered, and the server leader.\n\n"
        "📈 **/serverpnl**\n"
        "Graph the server's cumulative P/L over time. Switch ranges with the 1D/7D/1M/6M/1Y/ALL buttons.\n\n"
        "📉 **/personalpnl (@user)**\n"
        "Same graph for one bettor. Defaults to you; tag someone to see theirs.\n\n"
        "📣 **/tail @user**\n"
        "Get a private DM whenever that user posts a bet. The DM gets reacted with the result once it settles. Run again on the same user to untail."
    )

   
    embed.add_field(name="🚀 Core Commands", value=core_cmds, inline=False)
    embed.add_field(name="⚙️ Utility & Admin Commands", value=util_cmds, inline=False)
    if is_veritas:
        embed.add_field(
            name="💳 Subscription",
            value=(
                "⭐ **/subscribe**\nSubscribe to Veritas Sports with crypto.\n\n"
                "📊 **/substats** · 👥 **/submembers**\nADMIN ONLY: subscriber count and who's subscribed.\n\n"
                "🎟️ **/grantsub** · 🔕 **/revokesub**\nADMIN ONLY: add or end a crypto/manual sub by hand."
            ),
            inline=False,
        )
        embed.add_field(
            name="📬 Mod Mail",
            value=(
                f"**/ticket**\nSend the mods a private ticket. Use it in <#{MODMAIL_SUPPORT_CHANNEL_ID}>.\n\n"
                "**/modmailhelp**\nStep-by-step instructions for tickets."
            ),
            inline=False,
        )

    settle_guide = (
        "React to your **Bet Slip** to update the status:\n"
        "✅ = **Win** | ❌ = **Loss** | ⏹️ = **Void** | 💩 = **Delete Slip**\n"
        "*Removing your reaction sets the bet back to 'Pending'.*"
    )
    embed.add_field(name="⚖️ How to Settle", value=settle_guide, inline=False)

    embed.set_footer(text="Tip: Use the Bet ID found at the bottom of every slip for edits/removals.")

    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="pending", description="View and settle a user's pending bets")
@app_commands.describe(user="The user to check (defaults to yourself)")
async def pending(interaction: discord.Interaction, user: discord.Member = None):
    await interaction.response.defer()
    target = user or interaction.user

    if is_private_bettor(target.id) and not can_view_private(interaction.user):
        return await interaction.followup.send(PRIVATE_DENIED, ephemeral=True)

    data = get_data()
    user_key = f"{interaction.guild.id}_{target.id}"

    pending_bets = [
        {'user_key': user_key, 'bet': b, 'display_name': target.display_name}
        for b in data.get(user_key, []) if b.get('status') == 'Pending'
    ]

    if not pending_bets:
        return await interaction.followup.send(
            f"No pending bets for {target.display_name}.", ephemeral=True
        )

    view = PendingBetView(pending_bets, interaction.user, admin_only_settle=False)
    msg = await interaction.followup.send(embed=view.create_embed(), view=view)
    view.message = msg


@bot.tree.command(name="pendingall", description="View all pending bets across the server")
async def pendingall(interaction: discord.Interaction):
    await interaction.response.defer()
    data = get_data()
    guild_prefix = f"{interaction.guild.id}_"

    hide_private = not can_view_private(interaction.user)

    pending_bets = []
    for key, bets in data.items():
        if not key.startswith(guild_prefix):
            continue
        if hide_private and is_private_bettor(key[len(guild_prefix):]):
            continue
        for b in bets:
            if b.get('status') == 'Pending':
                pending_bets.append({
                    'user_key': key,
                    'bet': b,
                    'display_name': b.get('user_name', 'Unknown')
                })

    pending_bets.sort(key=lambda x: x['bet'].get('timestamp', ''))

    if not pending_bets:
        return await interaction.followup.send("No pending bets on this server.", ephemeral=True)

    view = PendingBetView(pending_bets, interaction.user, admin_only_settle=True)
    msg = await interaction.followup.send(embed=view.create_embed(), view=view)
    view.message = msg


@bot.tree.command(name="tail", description="Get DMed when a user posts a bet, marked with the result")
@app_commands.describe(
    user="The bettor you want to follow (run again to untail)",
    sport="Optional: only get DMs for this sport (run again with it to drop it)"
)
@app_commands.choices(sport=[Choice(name=s, value=s) for s in SPORTS_LIST])
async def tail(interaction: discord.Interaction, user: discord.Member, sport: Choice[str] = None):
    if user.id == interaction.user.id:
        return await interaction.response.send_message("❌ You can't tail yourself.", ephemeral=True)
    if user.bot and user.id not in BET_BOT_IDS:
        return await interaction.response.send_message("❌ You can't tail a bot.", ephemeral=True)
    if is_private_bettor(user.id) and not can_view_private(interaction.user):
        return await interaction.response.send_message(PRIVATE_DENIED, ephemeral=True)

    data = get_data()
    tails = data.setdefault("__tails__", {})
    tail_key = f"{interaction.guild.id}_{user.id}"
    tailer_id = str(interaction.user.id)
    tailers = tails.setdefault(tail_key, [])

    index = next((i for i, e in enumerate(tailers) if tail_entry_id(e) == tailer_id), None)
    current_sports = tail_entry_sports(tailers[index]) if index is not None else []

    if sport is None:
        if index is not None:
            tailers.pop(index)
            message = f"🔕 You are no longer tailing **{user.display_name}**."
        else:
            tailers.append(tailer_id)
            message = (
                f"🔔 You are now tailing **{user.display_name}**! You'll get a DM when they post a bet, "
                "and it'll be marked with the result once it settles."
            )
    else:
        picked = sport.value
        if index is None:
            tailers.append({"id": tailer_id, "sports": [picked]})
            message = (
                f"🔔 You are now tailing **{user.display_name}**'s **{picked}** bets only! "
                "You'll get a DM for those, and it'll be marked with the result once it settles."
            )
        elif not current_sports:
            tailers[index] = {"id": tailer_id, "sports": [picked]}
            message = f"🔔 You'll now only get **{user.display_name}**'s **{picked}** bets."
        elif picked in current_sports:
            current_sports.remove(picked)
            if current_sports:
                tailers[index] = {"id": tailer_id, "sports": current_sports}
                message = (
                    f"🔕 Dropped **{picked}**. You're still tailing **{user.display_name}**'s "
                    f"**{', '.join(current_sports)}** bets."
                )
            else:
                tailers.pop(index)
                message = f"🔕 You are no longer tailing **{user.display_name}**."
        else:
            current_sports.append(picked)
            tailers[index] = {"id": tailer_id, "sports": current_sports}
            message = (
                f"🔔 Added **{picked}**. You're tailing **{user.display_name}**'s "
                f"**{', '.join(current_sports)}** bets."
            )

    if not tailers:
        del tails[tail_key]
    save_data(data)
    await interaction.response.send_message(message, ephemeral=True)


@bot.tree.command(name="serversettings", description="ADMIN ONLY: Configure limit thresholds for bets inside this server")
@admin_or_superuser()
async def serversettings(interaction: discord.Interaction):
    await interaction.response.send_modal(ServerSettingsModal())


UTC_TIMEZONES = [
    Choice(name="UTC-11:00 (Midway)", value="Pacific/Midway"),
    Choice(name="UTC-10:00 (Hawaii)", value="Pacific/Honolulu"),
    Choice(name="UTC-09:00 (Alaska)", value="America/Anchorage"),
    Choice(name="UTC-08:00 (Pacific Time)", value="America/Los_Angeles"),
    Choice(name="UTC-07:00 (Mountain Time)", value="America/Denver"),
    Choice(name="UTC-06:00 (Central Time)", value="America/Chicago"),
    Choice(name="UTC-05:00 (Eastern Time)", value="America/New_York"),
    Choice(name="UTC-04:00 (Atlantic Time)", value="America/Halifax"),
    Choice(name="UTC-03:00 (Buenos Aires)", value="America/Argentina/Buenos_Aires"),
    Choice(name="UTC+00:00 (London / UTC)", value="UTC"),
    Choice(name="UTC+01:00 (Central Europe)", value="Europe/Paris"),
    Choice(name="UTC+02:00 (Eastern Europe)", value="Europe/Helsinki"),
    Choice(name="UTC+03:00 (Moscow)", value="Europe/Moscow"),
    Choice(name="UTC+04:00 (Dubai)", value="Asia/Dubai"),
    Choice(name="UTC+05:30 (India)", value="Asia/Kolkata"),
    Choice(name="UTC+07:00 (Bangkok)", value="Asia/Bangkok"),
    Choice(name="UTC+08:00 (Beijing / Singapore)", value="Asia/Shanghai"),
    Choice(name="UTC+09:00 (Tokyo / Seoul)", value="Asia/Tokyo"),
    Choice(name="UTC+10:00 (Sydney / Melbourne)", value="Australia/Sydney"),
    Choice(name="UTC+12:00 (Auckland)", value="Pacific/Auckland")
]

@bot.tree.command(name="settimezone", description="ADMIN ONLY: Set the default timezone for bet slips in this server")
@app_commands.choices(timezone=UTC_TIMEZONES)
@admin_or_superuser()
async def settimezone(interaction: discord.Interaction, timezone: Choice[str]):
    data = get_data()
    tz_config = data.setdefault("__timezones__", {})
    tz_config[str(interaction.guild.id)] = timezone.value
    save_data(data)
    await interaction.response.send_message(f"✅ Server timezone updated to **{timezone.name}**.", ephemeral=True)

@bot.tree.command(name="resethistory", description="ADMIN ONLY: Clear a user's entire bet history in this server")
@app_commands.describe(user="The user whose history will be wiped")
@admin_or_superuser()
async def resethistory(interaction: discord.Interaction, user: discord.Member):
    data = get_data()
    user_key = f"{interaction.guild.id}_{user.id}"

    if user_key in data:
        del data[user_key]
        save_data(data)
        await interaction.response.send_message(f"✅ Completely wiped bet history for **{user.display_name}**.", ephemeral=True)
    else:
        await interaction.response.send_message(f"❌ No history found for **{user.display_name}**.", ephemeral=True)

class PedroModal(ui.Modal, title="🔐 Access Required"):
    passcode = ui.TextInput(label="Enter Passcode", placeholder="••••••", max_length=20, min_length=1)

    async def on_submit(self, interaction: discord.Interaction):
        if self.passcode.value.strip() != PEDRO_PASSCODE:
            return await interaction.response.send_message("❌ Incorrect passcode.", ephemeral=True)

        channel_id = interaction.channel_id
        data = get_data()
        subs: list = data.setdefault("__pedro_channels__", [])

        if channel_id in subs:
            subs.remove(channel_id)
            save_data(data)
            await interaction.response.send_message(f"🔕 Deactivated. Pedro trades will no longer post in <#{channel_id}>.", ephemeral=True)
        else:
            subs.append(channel_id)
            save_data(data)
            await interaction.response.send_message(f"🔔 Activated! Pedro trades will now be posted directly into <#{channel_id}>.", ephemeral=True)


@bot.tree.command(name="pedro", description="⚙️ Advanced settings")
async def pedro(interaction: discord.Interaction):
    if interaction.guild_id != PEDRO_GUILD_ID or interaction.channel_id != PEDRO_CHANNEL_ID:
        return await interaction.response.send_message("❌ This command cannot be used here.", ephemeral=True)
    await interaction.response.send_modal(PedroModal())


class PedroPolyModal(ui.Modal, title="🔐 Access Required"):
    passcode = ui.TextInput(label="Enter Passcode", placeholder="••••••", max_length=20, min_length=1)

    async def on_submit(self, interaction: discord.Interaction):
        if self.passcode.value.strip() != PEDRO_PASSCODE:
            return await interaction.response.send_message("❌ Incorrect passcode.", ephemeral=True)

        user_id = interaction.user.id
        data = get_data()
        subs: list = data.setdefault("__pedropoly__", [])

        if user_id in pedro_subscribers:
            pedro_subscribers.discard(user_id)
            if user_id in subs:
                subs.remove(user_id)
            save_data(data)
            await interaction.response.send_message("🔕 Deactivated. You will no longer receive Pedro trade DMs.", ephemeral=True)
        else:
            pedro_subscribers.add(user_id)
            if user_id not in subs:
                subs.append(user_id)
            save_data(data)
            await interaction.response.send_message("🔔 Activated! You'll receive a private DM for every new Polymarket trade from Pedro.", ephemeral=True)


@bot.tree.command(name="pedropoly", description="⚙️ Advanced settings")
async def pedropoly(interaction: discord.Interaction):
    await interaction.response.send_modal(PedroPolyModal())


class SecretModal(ui.Modal, title="🔐 Access Required"):
    passcode = ui.TextInput(label="Enter Passcode", placeholder="••••••", max_length=20, min_length=1)

    async def on_submit(self, interaction: discord.Interaction):
        if self.passcode.value.strip() != SECRET_PASSCODE:
            return await interaction.response.send_message("❌ Incorrect passcode.", ephemeral=True)

        user_id = interaction.user.id
        data = get_data()
        subs: list = data.setdefault("__secret__", [])

        if user_id in secret_subscribers:
            secret_subscribers.discard(user_id)
            if user_id in subs:
                subs.remove(user_id)
            save_data(data)
            await interaction.response.send_message("🔕 Deactivated. You will no longer receive trade DMs.", ephemeral=True)
        else:
            secret_subscribers.add(user_id)
            if user_id not in subs:
                subs.append(user_id)
            save_data(data)
            await interaction.response.send_message("🔔 Activated! You'll receive a private DM for every new trade from the tracked wallets.", ephemeral=True)


@bot.tree.command(name="secret", description="⚙️ Advanced settings")
async def secret(interaction: discord.Interaction):
    await interaction.response.send_modal(SecretModal())


async def broadcast_pedro_to_channels(embed: discord.Embed, wallet: str):
    """Sends the alert embed to all channels registered via /pedro if the trade is from the pedro wallet."""
    if not PEDRO_WALLET or wallet.lower() != PEDRO_WALLET.lower():
        return

    data = get_data()
    pedro_channels = data.get("__pedro_channels__", [])

    for channel_id in pedro_channels:
        channel = bot.get_channel(int(channel_id))

        if channel is None:
            try:
                channel = await bot.fetch_channel(int(channel_id))
            except Exception:
                continue

        if channel:
            try:
                await channel.send(embed=embed)
            except discord.HTTPException as exc:
                log.error("Failed to send Pedro alert to channel %s: %s", channel_id, exc)


def is_sunshine_wallet(wallet: str) -> bool:
    return (WALLET_NAMES.get(wallet.lower()) or WALLET_NAMES.get(wallet) or "").lower() == "sunshine"


_sunshine_bets: dict[str, dict] = {}


def sunshine_on_fill(wallet: str, *, token_id: str, side: str, tx_hash: str,
                     alert_embed: discord.Embed | None = None) -> None:
    """Called for each of Sunshine's fills. The first alert-sized fill of a bet is
    posted straight away; later fills only keep the bet open until he stops.
    Fills too small to alert on don't start a bet, but still count in its total."""
    if not sunshine_state["active"] or not token_id or not is_sunshine_wallet(wallet):
        return
    key = f"{token_id}:{side.upper()}"
    now = asyncio.get_running_loop().time()
    bet = _sunshine_bets.get(key)
    if bet is not None:
        bet["last_fill"] = now
        if tx_hash:
            bet["txs"].add(tx_hash.lower())
        return
    if alert_embed is None:
        return
    bet = {
        "wallet": wallet, "token_id": token_id, "side": side.upper(), "last_fill": now,
        "txs": {tx_hash.lower()} if tx_hash else set(), "message": None,
    }
    _sunshine_bets[key] = bet
    asyncio.create_task(_sunshine_post_first(bet, alert_embed))
    asyncio.create_task(_sunshine_post_total(key, bet))


async def _sunshine_channel() -> discord.abc.Messageable | None:
    channel = bot.get_channel(SUNSHINE_CHANNEL_ID)
    if channel is None:
        try:
            channel = await bot.fetch_channel(SUNSHINE_CHANNEL_ID)
        except Exception as exc:
            log.error("Sunshine channel %s unavailable: %s", SUNSHINE_CHANNEL_ID, exc)
    return channel


async def _sunshine_post_first(bet: dict, alert_embed: discord.Embed) -> None:
    channel = await _sunshine_channel()
    if channel is None:
        return
    embed = discord.Embed.from_dict(alert_embed.to_dict())
    embed.set_footer(text="First fill • the full total follows once he's done")
    try:
        bet["message"] = await channel.send(embed=embed)
    except discord.HTTPException as exc:
        log.error("Failed to post Sunshine first fill: %s", exc)


def _sunshine_fills(bet: dict) -> list[dict]:
    """This bet's fills from Polymarket, oldest first: the run of fills on its
    outcome with no gap longer than SUNSHINE_QUIET_SECONDS that contains a fill
    the bot saw live. Includes fills too small to have alerted on."""
    start = int(datetime.datetime.now(datetime.timezone.utc).timestamp()) - 6 * 3600
    rows = [
        r for r in fetch_trades_since(bet["wallet"], start)
        if str(r.get("token_id")) == bet["token_id"] and str(r.get("side", "")).upper() == bet["side"]
    ]
    rows.sort(key=lambda r: int(r["timestamp"]))
    runs: list[list[dict]] = []
    for r in rows:
        if runs and int(r["timestamp"]) - int(runs[-1][-1]["timestamp"]) <= SUNSHINE_QUIET_SECONDS:
            runs[-1].append(r)
        else:
            runs.append([r])
    for run in reversed(runs):
        if any((r.get("transaction_hash") or "").lower() in bet["txs"] for r in run):
            return run
    return []


def build_sunshine_summary(wallet: str, fills: list[dict]) -> discord.Embed:
    first, last = fills[0], fills[-1]
    shares = sum(float(r["size"]) for r in fills)
    usd = sum(float(r.get("usdc_size") or float(r["size"]) * float(r["price"])) for r in fills)
    avg = usd / shares if shares else 0
    buy = str(first.get("side", "")).upper() == "BUY"
    slug = first.get("event_slug") or first.get("slug")
    url = POLYMARKET_MARKET_URL.format(slug=slug) if slug else "https://polymarket.com"
    embed = discord.Embed(
        title="Sunshine Bet Complete",
        description=(
            f"[{first.get('title', 'Unknown market')}]({url})\n"
            f"**{first.get('outcome', '?')}** — {'bought' if buy else 'sold'} "
            f"{shares:,.1f} shares across {len(fills)} fills"
        ),
        color=0x00FF88 if buy else 0xFF4444,
        timestamp=datetime.datetime.fromtimestamp(int(last["timestamp"]), datetime.timezone.utc),
    )
    embed.add_field(name="Odds", value=f"{1 / avg:.2f}x · {avg:.3f}/sh" if avg else "—", inline=True)
    embed.add_field(name="Stake", value=f"${usd:,.2f}", inline=True)
    embed.set_footer(text=f"{wallet[:6]}…{wallet[-4:]}")
    return embed


async def _sunshine_post_total(key: str, bet: dict) -> None:
    loop = asyncio.get_running_loop()
    while loop.time() - bet["last_fill"] < SUNSHINE_QUIET_SECONDS:
        await asyncio.sleep(5)
    _sunshine_bets.pop(key, None)

    fills: list[dict] = []
    for _ in range(4):
        try:
            fills = await loop.run_in_executor(None, _sunshine_fills, bet)
        except Exception as exc:
            log.warning("Sunshine total: Polymarket fetch failed: %s", exc)
            fills = []
        seen = {(r.get("transaction_hash") or "").lower() for r in fills}
        if fills and bet["txs"] <= seen:
            break
        await asyncio.sleep(15)
    if len(fills) < 2:
        return

    channel = await _sunshine_channel()
    if channel is None:
        return
    embed = build_sunshine_summary(bet["wallet"], fills)
    track_result = bet["side"] == "BUY"
    if track_result:
        embed.add_field(name="Result", value="⏳ Pending", inline=False)
    reference = bet["message"].to_reference(fail_if_not_exists=False) if bet["message"] else None
    try:
        message = await channel.send(embed=embed, reference=reference, mention_author=False)
    except discord.HTTPException as exc:
        log.error("Failed to post Sunshine total: %s", exc)
        return

    if track_result:
        pending = _load_sunshine_results()
        pending.append({
            "channel_id": message.channel.id,
            "message_id": message.id,
            "token_id": bet["token_id"],
            "shares": sum(float(r["size"]) for r in fills),
            "stake": sum(float(r.get("usdc_size") or float(r["size"]) * float(r["price"])) for r in fills),
            "embed": embed.to_dict(),
            "posted_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        })
        _save_sunshine_results(pending)


def _load_sunshine_results() -> list[dict]:
    try:
        with open(SUNSHINE_RESULTS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return []


def _save_sunshine_results(pending: list[dict]) -> None:
    tmp = SUNSHINE_RESULTS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(pending, f, indent=2)
    os.replace(tmp, SUNSHINE_RESULTS_FILE)


def fetch_settled_price(token_id: str) -> float | None:
    """The final price of this outcome (1 won, 0 lost, else a split), or None if
    its market hasn't settled yet."""
    resp = requests.get(GAMMA_API, params={"clob_token_ids": token_id, "closed": "true"}, timeout=15)
    resp.raise_for_status()
    markets = resp.json()
    if not markets:
        return None
    market = markets[0]
    if not market.get("closed") or market.get("umaResolutionStatus") != "resolved":
        return None
    tokens = json.loads(market.get("clobTokenIds") or "[]")
    prices = json.loads(market.get("outcomePrices") or "[]")
    if token_id not in tokens or len(prices) != len(tokens):
        return None
    return float(prices[tokens.index(token_id)])


def sunshine_result_text(final_price: float, shares: float, stake: float) -> str:
    pnl = shares * final_price - stake
    if final_price >= 0.999:
        return f"✅ WON +${pnl:,.2f}"
    if final_price <= 0.001:
        return f"❌ LOST -${stake:,.2f}"
    return f"➖ SETTLED at {final_price:.2f} · {'+' if pnl >= 0 else '-'}${abs(pnl):,.2f}"


@tasks.loop(minutes=5)
async def sunshine_result_loop() -> None:
    """Fill in WON/LOST on Sunshine totals once their market settles."""
    try:
        await _check_sunshine_results()
    except Exception as exc:
        log.error("Sunshine result check failed: %s", exc)


async def _check_sunshine_results() -> None:
    pending = _load_sunshine_results()
    if not pending:
        return
    loop = asyncio.get_running_loop()
    stale_before = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=14)
    done: set[int] = set()
    for entry in pending:
        if datetime.datetime.fromisoformat(entry["posted_at"]) < stale_before:
            done.add(entry["message_id"])
            continue
        try:
            price = await loop.run_in_executor(None, fetch_settled_price, entry["token_id"])
        except Exception as exc:
            log.debug("Sunshine result lookup failed for %s: %s", entry["token_id"][:12], exc)
            continue
        if price is None:
            continue

        embed = discord.Embed.from_dict(entry["embed"])
        result = sunshine_result_text(price, entry["shares"], entry["stake"])
        for i, field in enumerate(embed.fields):
            if field.name == "Result":
                embed.set_field_at(i, name="Result", value=result, inline=False)
        try:
            channel = bot.get_channel(entry["channel_id"]) or await bot.fetch_channel(entry["channel_id"])
            await channel.get_partial_message(entry["message_id"]).edit(embed=embed)
            done.add(entry["message_id"])
        except discord.NotFound:
            done.add(entry["message_id"])
        except Exception as exc:
            log.error("Failed to edit Sunshine result: %s", exc)

    if done:
        _save_sunshine_results([e for e in _load_sunshine_results() if e["message_id"] not in done])


class SunshineModal(ui.Modal, title="🔐 Access Required"):
    passcode = ui.TextInput(label="Enter Passcode", placeholder="••••••", max_length=20, min_length=1)

    async def on_submit(self, interaction: discord.Interaction):
        if self.passcode.value.strip() != SUNSHINE_PASSCODE:
            return await interaction.response.send_message("❌ Incorrect passcode.", ephemeral=True)
        data = get_data()
        active = not data.get("__sunshine_active__", False)
        data["__sunshine_active__"] = active
        save_data(data)
        sunshine_state["active"] = active
        if active:
            await interaction.response.send_message(
                f"🔔 Activated! Sunshine's bets will be posted in <#{SUNSHINE_CHANNEL_ID}>.", ephemeral=True
            )
        else:
            await interaction.response.send_message(
                f"🔕 Deactivated. Sunshine's bets will no longer post in <#{SUNSHINE_CHANNEL_ID}>.", ephemeral=True
            )


_modmail_last_ticket: dict[int, float] = {}


def _modmail_status(addressed_by: discord.abc.User | None) -> str:
    if addressed_by is None:
        return "🟡 Open"
    return f"✅ Addressed by {addressed_by.mention} • <t:{int(datetime.datetime.now().timestamp())}:R>"


class ModMailTicketView(ui.View):
    """The buttons on a ticket in #mod-mail. Fixed custom_ids and no timeout so
    the bot can re-register them on startup and old tickets keep working."""

    def __init__(self, addressed: bool | None = None):
        super().__init__(timeout=None)
        if addressed is True:
            self.remove_item(self.mark_addressed)
        elif addressed is False:
            self.remove_item(self.reopen)

    async def _set_status(self, interaction: discord.Interaction, addressed: bool) -> None:
        if not interaction.message or not interaction.message.embeds:
            return await interaction.response.send_message("❌ Couldn't read this ticket.", ephemeral=True)
        embed = interaction.message.embeds[0]
        status = _modmail_status(interaction.user if addressed else None)
        for i, field in enumerate(embed.fields):
            if field.name == "Status":
                embed.set_field_at(i, name="Status", value=status, inline=False)
        embed.colour = discord.Colour.green() if addressed else discord.Colour.gold()
        await interaction.response.edit_message(embed=embed, view=ModMailTicketView(addressed=addressed))

    @ui.button(label="Mark Addressed", style=discord.ButtonStyle.success, custom_id="modmail:addressed")
    async def mark_addressed(self, interaction: discord.Interaction, button: ui.Button):
        await self._set_status(interaction, addressed=True)

    @ui.button(label="Reopen", style=discord.ButtonStyle.secondary, custom_id="modmail:reopen")
    async def reopen(self, interaction: discord.Interaction, button: ui.Button):
        await self._set_status(interaction, addressed=False)


class ModMailTicketModal(ui.Modal, title="Create a Ticket"):
    reason = ui.TextInput(
        label="Why are you creating this Ticket?",
        placeholder="Enter your reason",
        style=discord.TextStyle.paragraph,
        max_length=1000,
    )
    details = ui.TextInput(
        label="Any additional info?",
        placeholder="Additional info",
        style=discord.TextStyle.paragraph,
        max_length=1000,
        required=False,
    )

    async def on_submit(self, interaction: discord.Interaction):
        inbox = bot.get_channel(MODMAIL_INBOX_CHANNEL_ID)
        if inbox is None:
            try:
                inbox = await bot.fetch_channel(MODMAIL_INBOX_CHANNEL_ID)
            except Exception as exc:
                log.error("Mod mail inbox %s unavailable: %s", MODMAIL_INBOX_CHANNEL_ID, exc)
                return await interaction.response.send_message(
                    "❌ Couldn't send your ticket right now. Please try again later.", ephemeral=True
                )

        data = get_data()
        number = int(data.get("__modmail_counter__", 0)) + 1
        data["__modmail_counter__"] = number
        save_data(data)

        user = interaction.user
        embed = discord.Embed(
            title=f"📬 Ticket #{number}",
            colour=discord.Colour.gold(),
            timestamp=datetime.datetime.now(datetime.timezone.utc),
        )
        embed.set_author(name=user.display_name, icon_url=user.display_avatar.url)
        embed.add_field(name="From", value=f"{user.mention} (`{user}` · `{user.id}`)", inline=False)
        embed.add_field(name="Reason", value=self.reason.value, inline=False)
        embed.add_field(name="Additional Info", value=self.details.value or "—", inline=False)
        embed.add_field(name="Status", value=_modmail_status(None), inline=False)
        try:
            await inbox.send(embed=embed, view=ModMailTicketView(addressed=False),
                             allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException as exc:
            log.error("Failed to post ticket #%s: %s", number, exc)
            return await interaction.response.send_message(
                "❌ Couldn't send your ticket right now. Please try again later.", ephemeral=True
            )

        _modmail_last_ticket[user.id] = asyncio.get_running_loop().time()
        await interaction.response.send_message(
            f"✅ Ticket **#{number}** sent to the mods. Only staff can see it, and they'll get back to you.",
            ephemeral=True,
        )


@bot.tree.command(name="ticket", description="Send a private message to the mods")
@app_commands.guilds(discord.Object(VERITAS_GUILD_ID))
async def ticket(interaction: discord.Interaction):
    if interaction.channel_id != MODMAIL_SUPPORT_CHANNEL_ID:
        return await interaction.response.send_message(
            f"❌ Tickets can only be created in <#{MODMAIL_SUPPORT_CHANNEL_ID}>.", ephemeral=True
        )
    last = _modmail_last_ticket.get(interaction.user.id)
    if last is not None:
        wait = MODMAIL_COOLDOWN_SECONDS - (asyncio.get_running_loop().time() - last)
        if wait > 0:
            return await interaction.response.send_message(
                f"⏳ You just sent a ticket. You can send another in {int(wait) + 1} seconds.", ephemeral=True
            )
    await interaction.response.send_modal(ModMailTicketModal())


@bot.tree.command(name="modmailhelp", description="How to contact the mods with a ticket")
@app_commands.guilds(discord.Object(VERITAS_GUILD_ID))
async def modmailhelp(interaction: discord.Interaction):
    embed = discord.Embed(
        title="📬 Mod Mail",
        description="Need help or want to raise a concern? Send the mods a private ticket instead of a DM.",
        colour=discord.Color(0x010101),
    )
    embed.add_field(
        name="How to create a ticket",
        value=(
            f"**1.** Go to <#{MODMAIL_SUPPORT_CHANNEL_ID}>.\n"
            "**2.** Type `/ticket` and press Enter.\n"
            "**3.** Fill in why you're creating the ticket, plus any additional info.\n"
            "**4.** Press **Submit**."
        ),
        inline=False,
    )
    embed.add_field(
        name="What happens next",
        value=(
            "Your ticket goes straight to the mod team. **Only staff can see it**, "
            "not other members. A mod will look into it and get back to you."
        ),
        inline=False,
    )
    embed.set_footer(text="Please don't DM mods directly. Tickets make sure nothing gets missed.")
    perms = getattr(interaction.user, "guild_permissions", None)
    staff = is_superuser(interaction.user.id) or bool(perms and perms.administrator)
    await interaction.response.send_message(embed=embed, ephemeral=not staff)


def _load_join_roles() -> dict:
    try:
        with open(JOIN_ROLE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _save_join_roles(records: dict) -> None:
    tmp = JOIN_ROLE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2)
    os.replace(tmp, JOIN_ROLE_FILE)


def claim_trial_role(user_id: int) -> bool:
    """Whether this member should get the free trial role now, recording it if so.
    It's given at verification, not on join, so an unverified raider never gets
    access. The clock starts at their first verification, so leaving and
    rejoining doesn't reset it."""
    now = datetime.datetime.now(datetime.timezone.utc)
    records = _load_join_roles()
    record = records.get(str(user_id))
    if record is None:
        records[str(user_id)] = {
            "first_joined": now.isoformat(),
            "expires_at": (now + datetime.timedelta(days=JOIN_ROLE_DAYS)).isoformat(),
            "removed": False,
        }
    elif datetime.datetime.fromisoformat(record["expires_at"]) <= now:
        return False
    else:
        record["removed"] = False
    _save_join_roles(records)
    return True



_recent_joins: collections.deque[float] = collections.deque()
raid_state = {"active": False, "manual": False, "last_hot": 0.0}


async def _raid_alert_channel():
    channel = bot.get_channel(RAID_ALERT_CHANNEL_ID)
    if channel is None:
        try:
            channel = await bot.fetch_channel(RAID_ALERT_CHANNEL_ID)
        except Exception as exc:
            log.error("Raid alert channel %s unavailable: %s", RAID_ALERT_CHANNEL_ID, exc)
    return channel


async def start_raid_mode(reason: str, manual: bool = False) -> None:
    raid_state.update(active=True, manual=manual, last_hot=asyncio.get_running_loop().time())
    log.warning("Raid mode ON: %s", reason)
    channel = await _raid_alert_channel()
    if channel is None:
        return
    embed = discord.Embed(
        title="🚨 Raid Mode On",
        description=(
            f"**Why:** {reason}\n\n"
            "Verification is paused, so new joins stay locked out of every channel.\n"
            + ("It stays on until someone ends it." if manual else
               f"It ends by itself after {RAID_CALM_MINUTES} minutes without a join spike.")
        ),
        colour=discord.Colour.red(),
        timestamp=datetime.datetime.now(datetime.timezone.utc),
    )
    try:
        await channel.send(embed=embed, view=RaidAlertView())
    except discord.HTTPException as exc:
        log.error("Failed to post raid alert: %s", exc)


async def end_raid_mode(by: str) -> None:
    if not raid_state["active"]:
        return
    raid_state.update(active=False, manual=False)
    log.warning("Raid mode OFF (%s)", by)
    channel = await _raid_alert_channel()
    if channel is not None:
        try:
            await channel.send(embed=discord.Embed(
                title="✅ Raid Mode Off",
                description=f"Ended {by}. Verification is open again.",
                colour=discord.Colour.green(),
            ))
        except discord.HTTPException:
            pass


class RaidAlertView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label="End Raid Mode", style=discord.ButtonStyle.danger, custom_id="raid:end")
    async def end(self, interaction: discord.Interaction, button: ui.Button):
        if not raid_state["active"]:
            return await interaction.response.send_message("Raid mode is already off.", ephemeral=True)
        await interaction.response.send_message("✅ Ending raid mode.", ephemeral=True)
        await end_raid_mode(f"by {interaction.user.mention}")


@bot.listen("on_member_join")
async def watch_for_raids(member: discord.Member):
    """Turn raid mode on when joins spike."""
    if member.guild.id != VERITAS_GUILD_ID or member.bot:
        return
    now = asyncio.get_running_loop().time()
    _recent_joins.append(now)
    while _recent_joins and now - _recent_joins[0] > RAID_JOIN_WINDOW_SECONDS:
        _recent_joins.popleft()
    if len(_recent_joins) >= RAID_JOIN_THRESHOLD:
        raid_state["last_hot"] = now
        if not raid_state["active"]:
            await start_raid_mode(f"{len(_recent_joins)} joins in {RAID_JOIN_WINDOW_SECONDS} seconds")


@tasks.loop(minutes=1)
async def raid_calm_loop() -> None:
    """End automatic raid mode once joins have been calm for a while."""
    try:
        if raid_state["active"] and not raid_state["manual"]:
            if asyncio.get_running_loop().time() - raid_state["last_hot"] >= RAID_CALM_MINUTES * 60:
                await end_raid_mode(f"automatically after {RAID_CALM_MINUTES} calm minutes")
    except Exception as exc:
        log.error("Raid calm check failed: %s", exc)


@bot.tree.command(name="raidmode", description="ADMIN ONLY: Turn raid mode on or off")
@app_commands.guilds(discord.Object(VERITAS_GUILD_ID))
@app_commands.default_permissions(administrator=True)
@app_commands.choices(state=[Choice(name="On", value="on"), Choice(name="Off", value="off")])
@admin_or_superuser()
async def raidmode(interaction: discord.Interaction, state: Choice[str]):
    if state.value == "on":
        if raid_state["active"]:
            raid_state["manual"] = True
            return await interaction.response.send_message(
                "Raid mode was already on. It now stays on until you turn it off.", ephemeral=True
            )
        await interaction.response.send_message("🚨 Raid mode is on. Verification is paused.", ephemeral=True)
        await start_raid_mode(f"turned on by {interaction.user.mention}", manual=True)
    else:
        if not raid_state["active"]:
            return await interaction.response.send_message("Raid mode is already off.", ephemeral=True)
        await interaction.response.send_message("✅ Raid mode is off. Verification is open.", ephemeral=True)
        await end_raid_mode(f"by {interaction.user.mention}")



_verify_fails: dict[int, list[float]] = {}


def _verify_locked_for(user_id: int) -> int:
    """Seconds left on a member's lockout after too many wrong answers, or 0."""
    now = asyncio.get_running_loop().time()
    fails = [t for t in _verify_fails.get(user_id, []) if now - t < VERIFY_LOCKOUT_SECONDS]
    _verify_fails[user_id] = fails
    if len(fails) >= VERIFY_MAX_FAILS:
        return int(VERIFY_LOCKOUT_SECONDS - (now - fails[0])) + 1
    return 0


def _verify_blocker(member: discord.Member) -> str | None:
    """Why this member can't verify right now, or None."""
    if any(r.id == VERIFY_MEMBER_ROLE_ID for r in getattr(member, "roles", [])):
        return "✅ You're already verified."
    if raid_state["active"]:
        return "⏸️ Verification is paused for a few minutes because of unusual activity. Please try again soon."
    age = datetime.datetime.now(datetime.timezone.utc) - member.created_at
    if age < datetime.timedelta(days=VERIFY_MIN_ACCOUNT_AGE_DAYS):
        ready = member.created_at + datetime.timedelta(days=VERIFY_MIN_ACCOUNT_AGE_DAYS)
        return (
            f"⏳ Your Discord account is too new to verify. Accounts must be at least "
            f"{VERIFY_MIN_ACCOUNT_AGE_DAYS} days old; you can verify <t:{int(ready.timestamp())}:R>."
        )
    locked = _verify_locked_for(member.id)
    if locked:
        return f"⏳ Too many wrong answers. Try again in {math.ceil(locked / 60)} minutes."
    return None


class VerifyModal(ui.Modal, title="Verify"):
    def __init__(self):
        super().__init__()
        self.a, self.b = random.randint(2, 12), random.randint(2, 12)
        self.answer = ui.TextInput(label=f"What is {self.a} + {self.b}?", placeholder="Your answer", max_length=4)
        self.add_item(self.answer)

    async def on_submit(self, interaction: discord.Interaction):
        member = interaction.user
        blocker = _verify_blocker(member)
        if blocker:
            return await interaction.response.send_message(blocker, ephemeral=True)
        if self.answer.value.strip() != str(self.a + self.b):
            _verify_fails.setdefault(member.id, []).append(asyncio.get_running_loop().time())
            left = VERIFY_MAX_FAILS - len(_verify_fails[member.id])
            return await interaction.response.send_message(
                f"❌ That's not right. Press **Verify** to try a new question ({left} tries left)."
                if left > 0 else
                f"❌ That's not right. Too many wrong answers, so try again in {VERIFY_LOCKOUT_SECONDS // 60} minutes.",
                ephemeral=True,
            )

        roles = [discord.Object(VERIFY_MEMBER_ROLE_ID)]
        trial = claim_trial_role(member.id)
        if trial:
            roles.append(discord.Object(JOIN_ROLE_ID))
        try:
            await member.add_roles(*roles, reason="Passed verification")
        except discord.HTTPException as exc:
            log.error("Could not give verified roles to %s: %s", member.id, exc)
            return await interaction.response.send_message(
                "❌ Something went wrong giving you access. Please try again in a minute.", ephemeral=True
            )
        _verify_fails.pop(member.id, None)
        await interaction.response.send_message(
            "✅ You're verified. Welcome to **Veritas Sports**!"
            + (f" You've also got **{JOIN_ROLE_DAYS} days free** of the trial role." if trial else ""),
            ephemeral=True,
        )


class VerifyPanelView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label="Verify", style=discord.ButtonStyle.success, custom_id="verify:start")
    async def verify(self, interaction: discord.Interaction, button: ui.Button):
        blocker = _verify_blocker(interaction.user)
        if blocker:
            return await interaction.response.send_message(blocker, ephemeral=True)
        await interaction.response.send_modal(VerifyModal())


@bot.tree.command(name="verifypanel", description="ADMIN ONLY: Post the verification panel in this channel")
@app_commands.guilds(discord.Object(VERITAS_GUILD_ID))
@app_commands.default_permissions(administrator=True)
@admin_or_superuser()
async def verifypanel(interaction: discord.Interaction):
    embed = discord.Embed(
        title="Welcome to Veritas Sports",
        description=(
            "Verify to unlock the server.\n\n"
            "Press **Verify** below and answer the quick question. It takes a few seconds."
        ),
        colour=VERITAS_BLACK,
    )
    embed.set_footer(text=f"Discord accounts must be at least {VERIFY_MIN_ACCOUNT_AGE_DAYS} days old to verify.")
    await interaction.response.send_message("✅ Panel posted.", ephemeral=True)
    await interaction.channel.send(embed=embed, view=VerifyPanelView())


@tasks.loop(hours=1)
async def join_role_expiry_loop() -> None:
    """Take the join role off members whose free days are up."""
    try:
        now = datetime.datetime.now(datetime.timezone.utc)
        due = [
            uid for uid, r in _load_join_roles().items()
            if not r.get("removed") and datetime.datetime.fromisoformat(r["expires_at"]) <= now
        ]
        finished = []
        for uid in due:
            try:
                await bot.http.remove_role(VERITAS_GUILD_ID, int(uid), JOIN_ROLE_ID,
                                           reason=f"{JOIN_ROLE_DAYS}-day new member role ended")
                finished.append(uid)
            except discord.NotFound:
                finished.append(uid)
            except discord.HTTPException as exc:
                log.error("Could not remove join role from %s: %s", uid, exc)
        if finished:
            records = _load_join_roles()
            for uid in finished:
                if uid in records:
                    records[uid]["removed"] = True
            _save_join_roles(records)
    except Exception as exc:
        log.error("Join role expiry check failed: %s", exc)


def build_serverinfo_embeds(guild: discord.Guild) -> list[discord.Embed]:
    """The Veritas info page, as a few embeds in one message."""
    sub_channel = discord.utils.get(guild.text_channels, name="subscribe")
    subscribe = sub_channel.mention if sub_channel else "#subscribe"
    support = f"<#{MODMAIL_SUPPORT_CHANNEL_ID}>"
    trial_role = f"<@&{JOIN_ROLE_ID}>"

    welcome = discord.Embed(
        title="Veritas Sports",
        description="Model-driven esports and NBA picks, posted before every match.",
        colour=VERITAS_BLACK,
    )
    welcome.add_field(
        name="What subscribers get",
        value="> **Celeste** · Dota 2 model\n> **League ML** · League of Legends model\n> **NBA Daily Picks**",
        inline=False,
    )
    welcome.add_field(
        name=f"🎁 {JOIN_ROLE_DAYS} Days Free",
        value=(
            f"Every new member gets the {trial_role} role **free for {JOIN_ROLE_DAYS} days** from the day they verify. "
            f"After that it's removed automatically, so subscribe in {subscribe} to keep access."
        ),
        inline=False,
    )
    welcome.add_field(
        name="💳 Subscription",
        value=(
            f"Run `/subscribe` in {subscribe}. Pay with crypto (USDT, USDC and more on Polygon, Ethereum, BSC or Solana).\n"
            "*Free for a limited time while we finish setting everything up.*"
        ),
        inline=False,
    )

    picks = discord.Embed(title="How Picks Work", colour=VERITAS_BLACK)
    picks.add_field(
        name="Bankroll & Units",
        value=(
            "Stakes are posted in **units**. Stick to a **100u bankroll**: 1 unit = 1% of your bankroll, "
            "so every stake scales to your size."
        ),
        inline=False,
    )
    picks.add_field(
        name="Odds",
        value=(
            "Odds are what was available **when the pick was posted**. Lines move, "
            "so your price depends on when and where you bet."
        ),
        inline=False,
    )
    picks.add_field(
        name="Where to Bet",
        value="Picks are posted before the match, so use any sportsbook or market and shop around for the best line.",
        inline=False,
    )
    picks.add_field(
        name="Tracking",
        value="Every pick is logged with its units and odds. See the full record with `/celeste-record`.",
        inline=False,
    )

    tools = discord.Embed(title="Celeste Commands", colour=VERITAS_BLACK)
    tools.add_field(
        name="Commands",
        value=(
            "`/tail-celeste` · Get a DM for every new Celeste bet.\n"
            "`/untail-celeste` · Stop those DMs.\n"
            "`/set-unit-size` · Set what 1u is worth in USD. Your DMs then include a suggested bet "
            "(e.g. 1.5u at a $50 unit = $75).\n"
            "`/celeste-stats` · Celeste's stats for a timeframe you choose.\n"
            "`/celeste-record` · Google Sheets link to the full bet record."
        ),
        inline=False,
    )
    tools.add_field(
        name="📅 Dota 2 Match Calendar",
        value="Upcoming Dota 2 matches are in the match calendar under **Apps / Activities** in this server.",
        inline=False,
    )
    tools.add_field(
        name="📬 Need Help?",
        value=f"Use `/ticket` in {support} to message the mods privately. `/modmailhelp` shows how.",
        inline=False,
    )

    disclaimer = discord.Embed(title="⚠️ Disclaimer", colour=VERITAS_BLACK)
    disclaimer.description = (
        "• **No Guarantees:** Models and picks can and will lose. Past results don't guarantee future ones.\n"
        "• **Bet Within Your Means:** Never size up to chase losses, and only bet what you can afford to lose.\n"
        "• **Local Laws:** Make sure sports betting is legal where you live and that you're of legal age."
    )
    return [welcome, picks, tools, disclaimer]


@bot.tree.command(name="serverinfo", description="Post the Veritas server info page")
@app_commands.guilds(discord.Object(VERITAS_GUILD_ID))
@app_commands.default_permissions(administrator=True)
async def serverinfo(interaction: discord.Interaction):
    if not is_superuser(interaction.user.id):
        return await interaction.response.send_message("❌ This command is restricted.", ephemeral=True)
    await interaction.response.send_message(
        embeds=build_serverinfo_embeds(interaction.guild), allowed_mentions=discord.AllowedMentions.none()
    )



_NBA_STATUS_ORDER = {"out": 0, "doubtful": 1, "questionable": 2, "day-to-day": 3, "probable": 4}
_NBA_STATUS_ICON = {"out": "🔴", "doubtful": "🟠", "questionable": "🟡", "day-to-day": "🟡", "probable": "🟢"}


def fetch_nba_games(day: datetime.date) -> list[dict]:
    """That ET date's games: id, start (UTC), and both teams (id, name)."""
    resp = requests.get(ESPN_NBA_SCOREBOARD, params={"dates": day.strftime("%Y%m%d")}, timeout=20)
    resp.raise_for_status()
    games = []
    for event in resp.json().get("events", []):
        comp = event["competitions"][0]
        teams = {c["homeAway"]: c["team"] for c in comp["competitors"]}
        games.append({
            "id": str(event["id"]),
            "start": datetime.datetime.fromisoformat(event["date"].replace("Z", "+00:00")),
            "away": {"id": str(teams["away"]["id"]), "name": teams["away"]["displayName"],
                     "abbr": teams["away"].get("abbreviation", "")},
            "home": {"id": str(teams["home"]["id"]), "name": teams["home"]["displayName"],
                     "abbr": teams["home"].get("abbreviation", "")},
            "state": comp["status"]["type"]["state"],
        })
    return sorted(games, key=lambda g: g["start"])


_nba_games_cache: dict = {"day": None, "at": 0.0, "games": []}


async def _cached_nba_games(day: datetime.date) -> list[dict]:
    """The pre-game check runs every minute; the schedule only needs fetching every few."""
    loop = asyncio.get_running_loop()
    if _nba_games_cache["day"] != day or loop.time() - _nba_games_cache["at"] > 300:
        games = await loop.run_in_executor(None, fetch_nba_games, day)
        _nba_games_cache.update(day=day, at=loop.time(), games=games)
    return _nba_games_cache["games"]


def fetch_nba_injuries() -> dict[str, list[dict]]:
    """Every team's injury list, keyed by ESPN team id."""
    resp = requests.get(ESPN_NBA_INJURIES, timeout=20)
    resp.raise_for_status()
    return {str(team["id"]): team.get("injuries", []) for team in resp.json().get("injuries", [])}


def _nba_injury_what(inj: dict) -> str:
    """The body part, e.g. "Right Knee", or "" if ESPN doesn't say."""
    details = inj.get("details") or {}
    side = details.get("side") if details.get("side") not in (None, "Not Specified") else None
    return " ".join(x for x in (side, details.get("type")) if x)


def _nba_icon(status: str) -> str:
    return _NBA_STATUS_ICON.get(status.lower(), "⚪")


def _nba_team_injuries(injuries: list[dict]) -> str:
    """One line per player ("Chet Holmgren - Out (Right Knee)"), worst status
    first, trimmed to fit an embed field."""
    rows = []
    for inj in injuries:
        status = str(inj.get("status") or "Unknown")
        what = _nba_injury_what(inj)
        line = f"{_nba_icon(status)} **{inj.get('athlete', {}).get('displayName', '?')}** - {status}"
        if what:
            line += f" ({what})"
        rows.append((_NBA_STATUS_ORDER.get(status.lower(), 9), line))
    rows.sort(key=lambda r: r[0])
    if not rows:
        return "No injuries reported."
    text, shown = "", 0
    for _, line in rows:
        if len(text) + len(line) + 40 > 1024:
            break
        text += ("\n" if text else "") + line
        shown += 1
    if shown < len(rows):
        text += f"\n*+{len(rows) - shown} more*"
    return text


def build_nba_game_embed(game: dict, injuries: dict[str, list[dict]]) -> discord.Embed:
    embed = discord.Embed(
        title=f"{game['away']['name']} @ {game['home']['name']}",
        description=f"🏀 Tip-off <t:{int(game['start'].timestamp())}:t> (<t:{int(game['start'].timestamp())}:R>)",
        colour=0xC9082A,
    )
    for side in ("away", "home"):
        embed.add_field(name=game[side]["name"], value=_nba_team_injuries(injuries.get(game[side]["id"], [])), inline=False)
    return embed


async def send_nba_report(header: str, games: list[dict]) -> None:
    """Post a report for these games, splitting across messages to stay inside
    Discord's limits (10 embeds and 6000 characters per message)."""
    if not games:
        return
    loop = asyncio.get_running_loop()
    injuries = await loop.run_in_executor(None, fetch_nba_injuries)
    embeds = [build_nba_game_embed(g, injuries) for g in games]
    embeds[-1].set_footer(text="Source: ESPN injury report · statuses can change up to tip-off")
    await _send_nba_embeds(header, embeds)


async def _send_nba_embeds(header: str, embeds: list[discord.Embed], channel_id: int = NBA_INJURY_CHANNEL_ID) -> None:
    """Send embeds to a channel (the injury channel by default), splitting across messages
    to stay inside Discord's limits (10 embeds and 6000 characters per message)."""
    channel = bot.get_channel(channel_id) or await bot.fetch_channel(channel_id)
    batch, size, first = [], 0, True
    for embed in embeds:
        if batch and (len(batch) == 10 or size + len(embed) > 5500):
            await channel.send(content=header if first else None, embeds=batch)
            batch, size, first = [], 0, False
        batch.append(embed)
        size += len(embed)
    await channel.send(content=header if first else None, embeds=batch)


def _nba_snapshot(injuries: dict[str, list[dict]]) -> dict[str, dict]:
    """Who's on the injury list right now, keyed "team_id:player name"."""
    return {
        f"{team_id}:{inj.get('athlete', {}).get('displayName', '?')}": {
            "team": team_id,
            "name": inj.get("athlete", {}).get("displayName", "?"),
            "status": str(inj.get("status") or "Unknown"),
            "what": _nba_injury_what(inj),
        }
        for team_id, team_injuries in injuries.items()
        for inj in team_injuries
    }


def diff_nba_injuries(old: dict[str, dict], new: dict[str, dict], teams: set[str]) -> dict[str, list[str]]:
    """Changes for the given teams, as display lines grouped by team id: a status
    change, a player added, or a player dropped from the list (now available)."""
    changes: dict[str, list[str]] = {}
    for key, now in new.items():
        if now["team"] not in teams:
            continue
        what = f" ({now['what']})" if now["what"] else ""
        before = old.get(key)
        if before is None:
            changes.setdefault(now["team"], []).append(
                f"{_nba_icon(now['status'])} **{now['name']}** - New: {now['status']}{what}")
        elif before["status"] != now["status"]:
            changes.setdefault(now["team"], []).append(
                f"{_nba_icon(now['status'])} **{now['name']}** - {before['status']} → {now['status']}{what}")
    for key, before in old.items():
        if before["team"] in teams and key not in new:
            changes.setdefault(before["team"], []).append(f"✅ **{before['name']}** - {before['status']} → Available")
    return changes


def _load_nba_posted() -> dict:
    try:
        with open(NBA_POSTED_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _save_nba_posted(posted: dict) -> None:
    cutoff = (datetime.datetime.now(NBA_TZ).date() - datetime.timedelta(days=7)).isoformat()
    posted = {k: v for k, v in posted.items() if v >= cutoff}
    tmp = NBA_POSTED_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(posted, f, indent=2)
    os.replace(tmp, NBA_POSTED_FILE)


@tasks.loop(time=NBA_DAILY_REPORT_TIME)
async def nba_daily_injury_loop() -> None:
    """Noon ET: the injury report for every game on today's slate."""
    try:
        today = datetime.datetime.now(NBA_TZ).date()
        posted = _load_nba_posted()
        if f"daily:{today}" in posted:
            return
        games = await asyncio.get_running_loop().run_in_executor(None, fetch_nba_games, today)
        games = [g for g in games if g["state"] == "pre"]
        if games:
            await send_nba_report(
                f"## 🏥 NBA Injury Report · {today.strftime('%A, %B')} {today.day}\n"
                f"{len(games)} game{'s' if len(games) != 1 else ''} today.",
                games,
            )
        posted[f"daily:{today}"] = today.isoformat()
        _save_nba_posted(posted)
    except Exception as exc:
        log.error("NBA daily injury report failed: %s", exc)


@tasks.loop(minutes=1)
async def nba_pregame_injury_loop() -> None:
    """An hour before tip-off: that game's report. Games tipping off together go
    out in one post."""
    try:
        now = datetime.datetime.now(datetime.timezone.utc)
        today = now.astimezone(NBA_TZ).date()
        posted = _load_nba_posted()
        games = await _cached_nba_games(today)
        due = [
            g for g in games
            if g["state"] == "pre" and f"pregame:{g['id']}" not in posted
            and g["start"] - datetime.timedelta(minutes=NBA_PREGAME_MINUTES) <= now < g["start"]
        ]
        if not due:
            return
        await send_nba_report(
            f"## ⏰ Tip-off in about an hour · {len(due)} game{'s' if len(due) != 1 else ''}",
            due,
        )
        for g in due:
            posted[f"pregame:{g['id']}"] = today.isoformat()
        _save_nba_posted(posted)
    except Exception as exc:
        log.error("NBA pre-game injury report failed: %s", exc)


@bot.tree.command(name="nbainjury", description="ADMIN ONLY: Post an NBA injury report now")
@app_commands.guilds(discord.Object(NBA_FLOW_GUILD_ID))
@app_commands.default_permissions(administrator=True)
@app_commands.describe(report="Which report to post (default: today's full slate)")
@app_commands.choices(report=[
    Choice(name="Today's full slate", value="slate"),
    Choice(name="Next tip-off", value="next"),
])
@admin_or_superuser()
async def nbainjury(interaction: discord.Interaction, report: Choice[str] = None):
    """Post a report on demand, e.g. to test. It doesn't count as the scheduled
    noon or pre-game post, so those still go out as normal."""
    await interaction.response.defer(ephemeral=True)
    today = datetime.datetime.now(NBA_TZ).date()
    try:
        games = await asyncio.get_running_loop().run_in_executor(None, fetch_nba_games, today)
    except Exception as exc:
        log.error("NBA schedule fetch failed: %s", exc)
        return await interaction.followup.send("❌ Couldn't reach ESPN for today's schedule. Try again in a minute.", ephemeral=True)

    if report and report.value == "next":
        upcoming = [g for g in games if g["state"] == "pre"]
        if not upcoming:
            return await interaction.followup.send("No games left to tip off today.", ephemeral=True)
        first = upcoming[0]["start"]
        games = [g for g in upcoming if g["start"] == first]
        header = f"## ⏰ Next Tip-off · {len(games)} game{'s' if len(games) != 1 else ''}"
    else:
        if not games:
            return await interaction.followup.send("No NBA games today.", ephemeral=True)
        header = (f"## 🏥 NBA Injury Report · {today.strftime('%A, %B')} {today.day}\n"
                  f"{len(games)} game{'s' if len(games) != 1 else ''} today.")

    try:
        await send_nba_report(header, games)
    except Exception as exc:
        log.error("On-demand NBA report failed: %s", exc)
        return await interaction.followup.send("❌ Couldn't post the report. Check the bot can post in that channel.", ephemeral=True)
    await interaction.followup.send(f"✅ Posted in <#{NBA_INJURY_CHANNEL_ID}>.", ephemeral=True)


def _load_nba_snapshot() -> dict | None:
    try:
        with open(NBA_SNAPSHOT_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def _save_nba_snapshot(snapshot: dict) -> None:
    tmp = NBA_SNAPSHOT_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(snapshot, f)
    os.replace(tmp, NBA_SNAPSHOT_FILE)


@tasks.loop(minutes=NBA_UPDATE_CHECK_MINUTES)
async def nba_injury_update_loop() -> None:
    """Post status changes for teams playing today, from noon ET until their tip-off.
    Before noon the list is still tracked, but the noon report covers those changes."""
    try:
        loop = asyncio.get_running_loop()
        injuries = await loop.run_in_executor(None, fetch_nba_injuries)
        if len(injuries) < 15:
            log.warning("NBA injury feed looked partial (%d teams); skipping this check", len(injuries))
            return
        new = _nba_snapshot(injuries)
        old = _load_nba_snapshot()
        _save_nba_snapshot(new)
        if old is None:
            return

        now_et = datetime.datetime.now(NBA_TZ)
        if now_et.time() < NBA_DAILY_REPORT_TIME.replace(tzinfo=None):
            return
        games = [g for g in await _cached_nba_games(now_et.date()) if g["state"] == "pre"]
        playing = {g[side]["id"]: (g, side) for g in games for side in ("away", "home")}
        changes = diff_nba_injuries(old, new, set(playing))
        if not changes:
            return

        embeds = []
        for team_id, lines in changes.items():
            game, side = playing[team_id]
            other = "home" if side == "away" else "away"
            embed = discord.Embed(
                title=f"{game[side]['name']}",
                description="\n".join(lines),
                colour=0xC9082A,
            )
            tip = game["start"].astimezone(NBA_TZ)
            embed.set_footer(text=f"{'@' if side == 'away' else 'vs'} {game[other]['name']} · "
                                  f"tip-off {tip.hour % 12 or 12}:{tip:%M} {tip:%p} ET")
            embeds.append(embed)
        await _send_nba_embeds("## 🔄 Injury Update", embeds)
    except Exception as exc:
        log.error("NBA injury update check failed: %s", exc)


# ---------------------------------------------------------------- NBA Top 20 sims
# The lolmodel site publishes the day's Top 20 (sealed with AES-GCM, PBKDF2-SHA256 key from a password).
# An hour before the first tip-off the list goes to NBA_TOP20_CHANNEL_ID; after that, every 5 minutes, any
# listed player whose game hasn't started and who turns Out/Doubtful is pulled and the next spare moves in
# (the post is edited and an alert is sent); Questionable / day-to-day get a flag and one alert.

_TOP20_CAT = {"pts": "PTS", "reb": "REB", "ast": "AST", "pr": "PTS+REB", "pa": "PTS+AST", "ra": "REB+AST",
              "pra": "PTS+REB+AST"}
_ESPN_TO_NBA = {"GS": "GSW", "NO": "NOP", "SA": "SAS", "NY": "NYK", "UTAH": "UTA", "WSH": "WAS", "PHO": "PHX"}


def _nba_norm(name: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", name or "").lower()
    s = "".join(c for c in s if c.isalnum() or c == " ")
    return " ".join(w for w in s.split() if w not in ("jr", "sr", "ii", "iii", "iv"))


def fetch_nba_top20(day: str) -> list[dict] | None:
    """That day's picks (20 + spares, in rank order) from the site, or None if not published yet."""
    import base64
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    resp = requests.get(NBA_TOP20_URL, params={"t": int(datetime.datetime.now().timestamp())}, timeout=20)
    resp.raise_for_status()
    obj = resp.json()
    if obj.get("sealed"):
        key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=base64.b64decode(obj["salt"]),
                         iterations=obj["iter"]).derive(NBA_TOP20_PASSWORD.encode())
        obj = json.loads(AESGCM(key).decrypt(base64.b64decode(obj["iv"]), base64.b64decode(obj["data"]), None))
    rec = obj.get("days", {}).get(day)
    return list(rec["picks"]) if rec and rec.get("picks") else None


def _top20_decimal(o):
    return None if not o else 1 + (o / 100 if o > 0 else 100 / -o)


def _top20_pick_txt(x: dict) -> str:
    side = "Over" if x["side"] == "over" else "Under"
    return f"{side} {x['line']} {_TOP20_CAT.get(x['cat'], x['cat'])}"


def _top20_line(i: int, x: dict, flag: str = "") -> str:
    away, home = x["gid"].split("_")[1:3]
    opp = home if x.get("t") == away else away
    d = _top20_decimal(x.get("o"))
    txt = (f"{i}. {x['n']} ({x.get('t', '')} vs {opp}) | {_top20_pick_txt(x)} | sims {100 * x['p']:.0f}%"
           + (f" | {d:.2f}" if d else ""))
    txt = f"**{txt}**" if i <= 5 else txt
    return f"{txt} {flag}".rstrip()


def _top20_active(st: dict) -> list[dict]:
    return [x for x in st["picks"] if x["pid"] not in st["removed"]][:NBA_TOP_SHOWN]


def build_nba_top20_embed(day: str, st: dict) -> discord.Embed:
    active = _top20_active(st)

    def flag(x):
        return f"⚠️ {st['warned'][x['pid']].title()}" if x["pid"] in st["warned"] else ""

    parts = ["\n".join(_top20_line(i + 1, x, flag(x)) for i, x in enumerate(active))]
    gone = [x for x in st["picks"] if x["pid"] in st["removed"] and st["removed"][x["pid"]] != "Game started"]
    if gone:
        parts.append("__**Removed (injury)**__\n" + "\n".join(
            f"~~{x['n']} {_top20_pick_txt(x)}~~ - {st['removed'][x['pid']]}" for x in gone))
    parts.append("Odds are decimal (payout per $1, stake included). One pick per player, main lines only.")
    when = datetime.date.fromisoformat(day)
    e = discord.Embed(title=f"NBA Top {NBA_TOP_SHOWN} Sims | {when:%a %b} {when.day}", description="\n\n".join(parts)[:4096],
                      colour=0xF0A030)
    e.set_footer(text=f"5,000 sims per game | injuries checked every {NBA_UPDATE_CHECK_MINUTES} min until tip-off")
    return e


def _load_top20_state() -> dict:
    try:
        with open(NBA_TOP20_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _save_top20_state(state: dict) -> None:
    cutoff = (datetime.datetime.now(NBA_TZ).date() - datetime.timedelta(days=7)).isoformat()
    state = {k: v for k, v in state.items() if k.split(":")[-1] >= cutoff}
    tmp = NBA_TOP20_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1)
    os.replace(tmp, NBA_TOP20_FILE)


def _top20_game_started(x: dict, games: list[dict], now) -> bool:
    """True once the pick's game has tipped off (matched on both teams' abbreviations)."""
    away, home = x["gid"].split("_")[1:3]
    for g in games:
        ga = _ESPN_TO_NBA.get(g["away"]["abbr"], g["away"]["abbr"])
        gh = _ESPN_TO_NBA.get(g["home"]["abbr"], g["home"]["abbr"])
        if {ga, gh} == {away, home}:
            return g["state"] != "pre" or g["start"] <= now
    return False


@tasks.loop(minutes=NBA_UPDATE_CHECK_MINUTES)
async def nba_top20_loop() -> None:
    try:
        loop = asyncio.get_running_loop()
        now = datetime.datetime.now(datetime.timezone.utc)
        day = now.astimezone(NBA_TZ).date()
        games = await _cached_nba_games(day)
        if not games:
            return
        first, last = games[0]["start"], max(g["start"] for g in games)
        if now < first - datetime.timedelta(minutes=NBA_PREGAME_MINUTES) or now >= last:
            return
        state = _load_top20_state()
        key = day.isoformat()
        st = state.get(key)
        channel = bot.get_channel(NBA_TOP20_CHANNEL_ID) or await bot.fetch_channel(NBA_TOP20_CHANNEL_ID)

        if st is None:
            log_obj = await loop.run_in_executor(None, fetch_nba_top20_log)
            rec = log_obj.get("days", {}).get(key) or {}
            picks = list(rec.get("picks") or [])
            if not picks:
                if not state.get(f"waiting:{key}"):
                    log.warning("NBA Top 20 for %s not on the site yet (has the daily update been pushed?)", key)
                    state[f"waiting:{key}"] = True
                    _save_top20_state(state)
                return
            # a list that shows up after some games started keeps only the picks still to play
            picks = [x for x in picks if not _top20_game_started(x, games, now)]
            if not picks:
                return
            st = {"picks": picks, "removed": {}, "warned": {}, "message_id": None}
            msg = await channel.send(embed=build_nba_top20_embed(key, st))
            st["message_id"] = msg.id
            state[key] = st
            _save_top20_state(state)
            try:     # last night + season total + chart, right under today's picks
                rows = nba_top5_history(log_obj, key)
                if rows:
                    chart = await loop.run_in_executor(None, render_nba_top5_chart, rows)
                    await channel.send(embed=build_nba_tracker_embed(rows),
                                       file=discord.File(chart, filename="nba_top5_tracker.png"))
            except Exception as exc:
                log.error("NBA Top 5 tracker post failed: %s", exc)
            return

        injuries = await loop.run_in_executor(None, fetch_nba_injuries)
        if len(injuries) < 15:
            return
        status = {_nba_norm(inj.get("athlete", {}).get("displayName", "")): str(inj.get("status") or "")
                  for team in injuries.values() for inj in team}
        alerts = []
        for x in _top20_active(st):
            if _top20_game_started(x, games, now):
                continue
            s = status.get(_nba_norm(x["n"]), "").lower()
            if s in NBA_TOP20_REMOVE:
                before = {p["pid"] for p in _top20_active(st)}
                st["removed"][x["pid"]] = s.title()
                new = [p for p in _top20_active(st) if p["pid"] not in before]
                # a spare whose game already started (or who is out too) can't come in; skip it
                while new and (_top20_game_started(new[0], games, now)
                               or status.get(_nba_norm(new[0]["n"]), "").lower() in NBA_TOP20_REMOVE):
                    st["removed"][new[0]["pid"]] = "Game started"
                    new = [p for p in _top20_active(st) if p["pid"] not in before]
                sub = f" **{new[0]['n']}** ({_top20_pick_txt(new[0])}) moves into the list." if new else ""
                alerts.append(f"🚑 **{x['n']}** ({_top20_pick_txt(x)}) is now **{s.title()}**. "
                              f"Removed from the Top {NBA_TOP_SHOWN}.{sub}")
            elif s in NBA_TOP20_WARN and st["warned"].get(x["pid"]) != s:
                st["warned"][x["pid"]] = s
                alerts.append(f"⚠️ **{x['n']}** ({_top20_pick_txt(x)}) is listed **{s.title()}**. "
                              f"Still on the list; check before betting.")
        if not alerts:
            return
        try:
            await channel.get_partial_message(st["message_id"]).edit(embed=build_nba_top20_embed(key, st))
        except discord.HTTPException as exc:
            log.error("NBA Top 20 edit failed: %s", exc)
        await channel.send("\n".join(alerts), allowed_mentions=discord.AllowedMentions.none())
        state[key] = st
        _save_top20_state(state)
    except Exception as exc:
        log.error("NBA Top 20 loop failed: %s", exc)


# ---------------------------------------------------------------- NBA Top 5 tracker
# Posted right after each day's Top 5: last night's result, the season total, and a chart of every night.
# Results come from the same site file (lolmodel grades each night into nba_top20.json); 1u flat per pick,
# a win pays (decimal odds - 1)u, a loss -1u, a void drops out and the next pick counts (as on the site).


def fetch_nba_top20_log() -> dict:
    import base64
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    resp = requests.get(NBA_TOP20_URL, params={"t": int(datetime.datetime.now().timestamp())}, timeout=20)
    resp.raise_for_status()
    obj = resp.json()
    if obj.get("sealed"):
        key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=base64.b64decode(obj["salt"]),
                         iterations=obj["iter"]).derive(NBA_TOP20_PASSWORD.encode())
        obj = json.loads(AESGCM(key).decrypt(base64.b64decode(obj["iv"]), base64.b64decode(obj["data"]), None))
    return obj


def nba_top5_history(log_obj: dict, before: str) -> list[dict]:
    """One row per graded night before `before`: date, wins, losses, units, running total."""
    rows, total = [], 0.0
    for day, rec in sorted(log_obj.get("days", {}).items()):
        if day >= before or rec.get("invalid"):
            continue
        counted = [x for x in rec.get("picks", []) if x.get("result") != "V"][:NBA_TOP_SHOWN]
        graded = [x for x in counted if x.get("result") in ("W", "L", "P")]
        if len(graded) < len(counted) or not graded:
            continue                                     # not fully graded yet
        # a push (player left before the 2nd half) is 0u
        units = sum((_top20_decimal(x.get("o")) or 1.91) - 1 if x["result"] == "W"
                    else -1.0 if x["result"] == "L" else 0.0 for x in graded)
        total += units
        rows.append({"day": day, "w": sum(x["result"] == "W" for x in graded),
                     "l": sum(x["result"] == "L" for x in graded), "p": sum(x["result"] == "P" for x in graded),
                     "units": units, "total": total})
    return rows


def render_nba_top5_chart(rows: list[dict]) -> io.BytesIO:
    """Cumulative units (top) and each night's units (bottom), Discord dark theme."""
    surf, ink, ink2, muted, grid = "#1a1a19", "#f0efec", "#c3c2b7", "#898781", "#2c2c2a"
    up, down = "#3987e5", "#d95926"
    fig = Figure(figsize=(10, 5.6), dpi=130, facecolor=surf)
    gs = fig.add_gridspec(2, 1, height_ratios=[1.6, 1], hspace=0.12)
    ax, bx = fig.add_subplot(gs[0]), fig.add_subplot(gs[1])
    x = list(range(len(rows)))
    tot = [r["total"] for r in rows]
    day_u = [r["units"] for r in rows]
    ax.plot(x, tot, color=up, lw=2.2, solid_capstyle="round")
    ax.fill_between(x, tot, 0, color=up, alpha=0.12, linewidth=0)
    ax.axhline(0, color=muted, lw=0.8)
    if rows:
        ax.plot([x[-1]], [tot[-1]], "o", ms=7, color=up, mec=surf, mew=2)
        ax.annotate(f"{tot[-1]:+.1f}u", (x[-1], tot[-1]), xytext=(8, 0), textcoords="offset points",
                    va="center", color=ink, fontsize=11, fontweight="bold")
    bx.bar(x, day_u, color=[up if u >= 0 else down for u in day_u], width=0.72)
    bx.axhline(0, color=muted, lw=0.8)
    for a in (ax, bx):
        a.set_facecolor(surf)
        a.set_axisbelow(True)
        for s in ("top", "right", "left"):
            a.spines[s].set_visible(False)
        a.spines["bottom"].set_color(grid)
        a.grid(axis="y", color=grid, lw=0.8)
        a.tick_params(colors=muted, labelsize=8.5, length=0)
        a.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:+.0f}u"))
        a.set_xlim(-0.6, len(rows) - 0.4 + (1.6 if a is ax else 0))
    ax.set_xticks([])
    step = max(1, len(rows) // 45)                   # every night until the season gets long
    bx.set_xticks(x[::step])
    bx.set_xticklabels([datetime.date.fromisoformat(r["day"]).strftime("%m/%d") for r in rows[::step]],
                       rotation=60, ha="right", fontsize=7.5)
    ax.set_title("Season total (units)", loc="left", color=ink2, fontsize=10)
    bx.set_title("Each night (units)", loc="left", color=ink2, fontsize=10)
    fig.suptitle("NBA Top 5 Sims | 1u per pick", x=0.125, ha="left", color=ink, fontsize=13, fontweight="bold")
    buf = io.BytesIO()
    FigureCanvasAgg(fig).print_png(buf)
    buf.seek(0)
    return buf


def build_nba_tracker_embed(rows: list[dict]) -> discord.Embed:
    e = discord.Embed(title="NBA Top 5 tracker", colour=0x3987E5)
    if not rows:
        e.description = "No graded nights yet."
        return e
    last = rows[-1]
    w, l, pu = sum(r["w"] for r in rows), sum(r["l"] for r in rows), sum(r.get("p", 0) for r in rows)
    rec = lambda a, b, c: f"{a}-{b}" + (f"-{c}" if c else "")
    when = datetime.date.fromisoformat(last["day"])
    e.add_field(name=f"Last night ({when:%b} {when.day})",
                value=f"**{rec(last['w'], last['l'], last.get('p', 0))}**, **{last['units']:+.2f}u**", inline=True)
    e.add_field(name="Season total",
                value=f"**{rec(w, l, pu)}** ({w / max(w + l, 1):.1%}), **{last['total']:+.2f}u**", inline=True)
    e.add_field(name="Nights", value=f"{len(rows)} ({sum(r['units'] > 0 for r in rows)} up)", inline=True)
    e.set_image(url="attachment://nba_top5_tracker.png")
    e.set_footer(text="1u flat per pick at the posted price | record is W-L-push; a player who leaves before "
                      "the 2nd half is a push (0u)")
    return e


def _parse_gamma_time(raw: str) -> datetime.datetime:
    """Gamma sends times like "2026-12-23T00:00:00Z" or "2026-12-23 00:00:00+00"."""
    s = raw.strip().replace("Z", "+00:00")
    if re.search(r"[+-]\d\d$", s):
        s += ":00"
    return datetime.datetime.fromisoformat(s)


def _nba_main_line(markets: list[dict], kind: str) -> dict | None:
    """The spread or total line closest to even money (the main line); the busier one
    wins a tie. "line" applies to the first outcome."""
    best = None
    for m in markets:
        if m.get("sportsMarketType") != kind or m.get("line") is None:
            continue
        try:
            outcomes = json.loads(m.get("outcomes") or "[]")
            prices = [float(x) for x in json.loads(m.get("outcomePrices") or "[]")]
        except (TypeError, ValueError):
            continue
        if len(outcomes) != 2 or len(prices) != 2 or not 0.02 < prices[0] < 0.98:
            continue
        rank = (abs(prices[0] - 0.5), -float(m.get("volumeNum") or 0))
        if best is None or rank < best[0]:
            best = (rank, {"line": float(m["line"]), "outcomes": outcomes, "prices": prices})
    return best[1] if best else None


def _nba_spread_for(spread: dict | None, first_team: str) -> dict | None:
    """Add first_line: the spread from the first-listed team's side, so a line that's
    listed from the other team's side compares equal."""
    if spread:
        spread["first_line"] = spread["line"] if spread["outcomes"][0] == first_team else -spread["line"]
    return spread


def _load_nba_flow() -> dict:
    try:
        with open(NBA_FLOW_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _save_nba_flow(state: dict) -> None:
    tmp = NBA_FLOW_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, NBA_FLOW_FILE)


FLOW_SPORTS = {
    "nba": {"name": "NBA", "start_word": "Tip-off", "starts": "tip-off"},
    "nhl": {"name": "NHL", "start_word": "Puck drop", "starts": "puck drop"},
}


def fetch_moneylines(sport: str, day: datetime.date) -> list[dict]:
    """That ET date's games for a sport (nba, nhl) on Polymarket, each with its moneyline
    market, main spread and total, and volume per market type."""
    pattern = re.compile(rf"^{sport}-[a-z]+-[a-z]+-{day.isoformat()}$")
    games, offset = [], 0
    while True:
        resp = requests.get(GAMMA_EVENTS_API, params={"tag_slug": sport, "closed": "false", "limit": 100, "offset": offset},
                            timeout=20)
        resp.raise_for_status()
        page = resp.json()
        for event in page:
            if not pattern.match(event.get("slug", "")):
                continue
            market = next((m for m in event.get("markets", [])
                           if m.get("sportsMarketType") == "moneyline" or m.get("slug") == event["slug"]), None)
            if not market:
                continue
            outcomes = json.loads(market.get("outcomes") or "[]")
            prices = [float(p) for p in json.loads(market.get("outcomePrices") or "[]")]
            start_raw = market.get("gameStartTime") or event.get("startTime")
            if len(outcomes) != 2 or len(prices) != 2 or not start_raw:
                continue
            volumes = {"moneyline": 0.0, "spreads": 0.0, "totals": 0.0}
            for m in event.get("markets", []):
                if m.get("sportsMarketType") in volumes:
                    volumes[m["sportsMarketType"]] += float(m.get("volumeNum") or m.get("volume") or 0)
            abbrevs = event["slug"].split("-")[1:3]
            games.append({
                "sport": sport,
                "slug": event["slug"],
                "title": market.get("question") or event.get("title", ""),
                "condition": market["conditionId"],
                "outcomes": outcomes,
                "abbrevs": {outcomes[0]: abbrevs[0].upper(), outcomes[1]: abbrevs[1].upper()},
                "prices": prices,
                "volumes": volumes,
                "spread": _nba_spread_for(_nba_main_line(event.get("markets", []), "spreads"), outcomes[0]),
                "total": _nba_main_line(event.get("markets", []), "totals"),
                "start": _parse_gamma_time(start_raw),
            })
        if len(page) < 100:
            break
        offset += 100
    return sorted(games, key=lambda g: g["start"])


def fetch_market_trades(condition: str, since_ts: int, max_pages: int = 40) -> list[dict]:
    """The market's trades since since_ts. The API ignores a start time, so page from the
    newest trade backwards and stop once past it."""
    rows, cursor = [], None
    for _ in range(max_pages):
        params = {"condition": condition, "limit": 500}
        if cursor:
            params["cursor"] = cursor
        resp = requests.get(POLYMARKET_TRADES_API, params=params, timeout=20)
        resp.raise_for_status()
        body = resp.json()
        page = body.get("data", [])
        rows.extend(r for r in page if int(r["timestamp"]) >= since_ts)
        cursor = (body.get("pagination") or {}).get("next_cursor")
        if not cursor or not page or min(int(r["timestamp"]) for r in page) < since_ts:
            break
    return rows


def _trade_key(r: dict) -> str:
    return f"{r.get('transaction_hash')}|{r.get('outcome')}|{r.get('side')}|{r.get('size')}|{r.get('price')}|{r.get('timestamp')}"


def _short_name(name: str) -> str:
    name = (name or "?").split("-")[0]
    return name if len(name) <= 18 else f"{name[:6]}…{name[-4:]}"


def _big_bettors_text(game: dict, label: str, view: dict) -> str:
    rows = []
    for i, name in enumerate(game["outcomes"]):
        abbr = game["abbrevs"].get(name, name)
        if label == "Polymarket":
            big = sorted((v for v in view.get("wallets", [{}, {}])[i].values() if v[1] >= NBA_FLOW_BIG_BET),
                         key=lambda v: -v[1])
            if not big:
                rows.append(f"{abbr}: none yet")
                continue
            more = f" (+{len(big) - 3} more)" if len(big) > 3 else ""
            rows.append(f"{abbr} ({len(big)}): " + " · ".join(f"{n} **{_usd_short(v)}**" for n, v in big[:3]) + more)
        else:
            big = view.get("big", [[], []])[i]
            if not big:
                rows.append(f"{abbr}: none yet")
                continue
            count = view.get("big_n", [0, 0])[i]
            rows.append(f"{abbr} ({count}): " + " · ".join(f"**{_usd_short(v)}**" for v in big[:3]))
    note = "top bettors by total buys" if label == "Polymarket" else "biggest single bets (Kalshi is anonymous)"
    return f"__{label}__ · {note}\n" + "\n".join(rows)


def _add_buys(st: dict, rows: list[dict], outcomes: list[str]) -> None:
    """Add new BUY trades to the game's running totals: USD and bets per side, and each
    wallet's total per side. Trades at the last counted second are de-duplicated,
    since a re-fetch returns them again."""
    edge = set(st.get("buys_edge", []))
    last_ts = st.get("buys_ts", 0)
    newest = last_ts
    for r in rows:
        ts = int(r["timestamp"])
        if ts < last_ts or (ts == last_ts and _trade_key(r) in edge):
            continue
        if str(r.get("side", "")).upper() == "BUY" and r.get("outcome") in outcomes:
            i = outcomes.index(r["outcome"])
            usd = float(r["size"]) * float(r["price"])
            st["buys"][i] += usd
            st["buys_n"][i] += 1
            wallet = r.get("proxy_wallet") or "?"
            entry = st["wallets"][i].setdefault(wallet, [_short_name(r.get("name") or r.get("pseudonym") or wallet), 0.0])
            entry[1] += usd
        newest = max(newest, ts)
    if newest != last_ts:
        edge = set()
    edge |= {_trade_key(r) for r in rows if int(r["timestamp"]) == newest}
    st["buys_ts"] = newest
    st["buys_edge"] = sorted(edge)


def _opening_prices(rows: list[dict], outcomes: list[str], since_ts: int, fallback: list[float]) -> list[float]:
    """Both sides' prices at the first trade since since_ts, or the current prices if none."""
    first = min((r for r in rows if r.get("outcome") in outcomes and int(r["timestamp"]) >= since_ts),
                key=lambda r: int(r["timestamp"]), default=None)
    if first is None:
        return list(fallback)
    p = float(first["price"])
    return [p, 1 - p] if first["outcome"] == outcomes[0] else [1 - p, p]


def _usd_short(v: float) -> str:
    return f"${v / 1000:.1f}K" if v >= 1000 else f"${v:,.0f}"


def _flow_move(delta: float) -> str:
    cents = delta * 100
    if abs(cents) < 0.05:
        return "• 0.0¢"
    return f"{'▲' if cents > 0 else '▼'} {abs(cents):.1f}¢"


NBA_FLOW_VOLUME_LABELS = (("moneyline", "Moneyline"), ("spreads", "Spread"), ("totals", "Total"))


def _vol_change(delta: float) -> str:
    if delta >= 0.5:
        return f"+{_usd_short(delta)}"
    if delta <= -0.5:
        return f"-{_usd_short(-delta)}"
    return "+$0"


KALSHI_API = "https://api.elections.kalshi.com/trade-api/v2"
KALSHI_CODE_ALIASES = {"mon": "mtl", "lak": "la", "cal": "cgy", "las": "vgk", "utah": "uta"}


def _kalshi_events(series: str) -> list[dict]:
    events, cursor = [], None
    for _ in range(10):
        params = {"series_ticker": series, "status": "open", "limit": 200, "with_nested_markets": "true"}
        if cursor:
            params["cursor"] = cursor
        resp = requests.get(f"{KALSHI_API}/events", params=params, timeout=20)
        resp.raise_for_status()
        body = resp.json()
        events += body.get("events", [])
        cursor = body.get("cursor")
        if not cursor:
            break
    return events


def _kalshi_price(market: dict) -> float | None:
    """The YES ask (what it costs to buy, as Kalshi shows it), or the last trade if
    nobody is selling."""
    ask = float(market.get("yes_ask_dollars") or 0)
    if 0 < ask < 1:
        return ask
    last = float(market.get("last_price_dollars") or 0)
    return last or None


def _kalshi_no_price(market: dict) -> float | None:
    """The NO ask: one minus the YES bid."""
    bid = float(market.get("yes_bid_dollars") or 0)
    if 0 < bid < 1:
        return 1 - bid
    yes = _kalshi_price(market)
    return 1 - yes if yes else None


def kalshi_payout(price: float) -> float:
    """Kalshi's payout multiplier after its trading fee (7% x price x (1 - price) per
    contract), matching the "1.93x" Kalshi shows."""
    return 1 / (price + 0.07 * price * (1 - price))


def _kalshi_main_line(markets: list[dict], kind: str, code_to_outcome: dict[str, str]) -> dict | None:
    """The spread or total line closest to even money, shaped like Polymarket's."""
    best = None
    for m in markets:
        p, strike = _kalshi_price(m), m.get("floor_strike")
        no = _kalshi_no_price(m)
        if p is None or no is None or strike is None or not 0.02 < p < 0.98:
            continue
        rank = (abs(p - 0.5), -float(m.get("volume_fp") or 0))
        if best is not None and rank >= best[0]:
            continue
        if kind == "spreads":
            letters = re.match(r"[A-Za-z]+", m["ticker"].rsplit("-", 1)[1])
            team = code_to_outcome.get(letters.group(0).lower()) if letters else None
            if team is None:
                continue
            other = next(o for o in code_to_outcome.values() if o != team)
            best = (rank, {"outcomes": [team, other], "line": -float(strike), "prices": [p, no]})
        else:
            best = (rank, {"line": float(strike), "prices": [p, no]})
    return best[1] if best else None


def fetch_kalshi_games(sport: str, day: datetime.date) -> list[dict]:
    """That day's Kalshi games for a sport: both team markets plus spread and total ladders."""
    code = day.strftime("%y%b%d").upper()
    league = sport.upper()
    games: dict[str, dict] = {}
    for event in _kalshi_events(f"KX{league}GAME"):
        if f"-{code}" not in event["event_ticker"]:
            continue
        markets = {m["ticker"].rsplit("-", 1)[1].lower(): m for m in event.get("markets", [])}
        if len(markets) == 2:
            games[event["event_ticker"].split("-", 1)[1]] = {"markets": markets, "spreads": [], "totals": []}
    for kind, series in (("spreads", f"KX{league}SPREAD"), ("totals", f"KX{league}TOTAL")):
        for event in _kalshi_events(series):
            suffix = event["event_ticker"].split("-", 1)[1]
            if suffix in games:
                games[suffix][kind] = event.get("markets", [])
    return list(games.values())


def attach_kalshi(game: dict, kalshi_games: list[dict]) -> None:
    """Find the game on Kalshi and add its prices, lines and volume as game["kalshi"]."""
    codes = [KALSHI_CODE_ALIASES.get(game["abbrevs"][o].lower(), game["abbrevs"][o].lower()) for o in game["outcomes"]]
    match = next((k for k in kalshi_games if set(k["markets"]) == set(codes)), None)
    if match is None:
        partial = [k for k in kalshi_games if set(k["markets"]) & set(codes)]
        match = partial[0] if len(partial) == 1 else None
    if match is None:
        game["kalshi"] = None
        return
    keys = list(match["markets"])
    order = []
    for c in codes:
        order.append(c if c in match["markets"] else next(k for k in keys if k not in codes and k not in order))
    code_to_outcome = {order[i]: game["outcomes"][i] for i in (0, 1)}
    markets = [match["markets"][order[0]], match["markets"][order[1]]]
    prices = [_kalshi_price(m) for m in markets]
    if None in prices:
        game["kalshi"] = None
        return
    game["kalshi"] = {
        "tickers": [m["ticker"] for m in markets],
        "prices": prices,
        "volumes": {
            "moneyline": sum(float(m.get("volume_fp") or 0) for m in markets),
            "spreads": sum(float(m.get("volume_fp") or 0) for m in match["spreads"]),
            "totals": sum(float(m.get("volume_fp") or 0) for m in match["totals"]),
        },
        "spread": _nba_spread_for(_kalshi_main_line(match["spreads"], "spreads", code_to_outcome), game["outcomes"][0]),
        "total": _kalshi_main_line(match["totals"], "totals", code_to_outcome),
    }


def fetch_kalshi_trades(ticker: str, min_ts: int, max_pages: int = 40) -> list[dict]:
    rows, cursor = [], None
    for _ in range(max_pages):
        params = {"ticker": ticker, "limit": 1000}
        if min_ts:
            params["min_ts"] = min_ts
        if cursor:
            params["cursor"] = cursor
        resp = requests.get(f"{KALSHI_API}/markets/trades", params=params, timeout=20)
        resp.raise_for_status()
        body = resp.json()
        rows += body.get("trades", [])
        cursor = body.get("cursor")
        if not cursor:
            break
    return rows


def _kalshi_ts(trade: dict) -> int:
    return int(_parse_gamma_time(trade["created_time"]).timestamp())


def _add_kalshi_buys(view: dict, ticker_index: int, rows: list[dict]) -> None:
    """Add a team market's new trades to the running totals. Buying YES backs that team,
    buying NO backs the other; trades already counted are skipped by id. Single bets of
    NBA_FLOW_BIG_BET or more are kept (Kalshi trades are anonymous)."""
    key = str(ticker_index)
    last_ts = view["buys_ts"].get(key, 0)
    edge = set(view["buys_edge"].get(key, []))
    newest = last_ts
    for r in rows:
        ts = _kalshi_ts(r)
        if ts < last_ts or (ts == last_ts and r["trade_id"] in edge):
            continue
        count = float(r.get("count_fp") or 0)
        side, usd = None, 0.0
        if r.get("taker_side") == "yes":
            side, usd = ticker_index, count * float(r.get("yes_price_dollars") or 0)
        elif r.get("taker_side") == "no":
            side, usd = 1 - ticker_index, count * float(r.get("no_price_dollars") or 0)
        if side is not None:
            view["buys"][side] += usd
            view["buys_n"][side] += 1
            if usd >= NBA_FLOW_BIG_BET:
                view["big_n"][side] += 1
                view["big"][side] = sorted(view["big"][side] + [round(usd, 2)], reverse=True)[:5]
        newest = max(newest, ts)
    if newest != last_ts:
        edge = set()
    edge |= {r["trade_id"] for r in rows if _kalshi_ts(r) == newest}
    view["buys_ts"][key] = newest
    view["buys_edge"][key] = sorted(edge)


def _kalshi_opening(rows_by_index: list[list[dict]], since_ts: int, fallback: list[float]) -> list[float]:
    """Each team's price at its own market's first trade since since_ts. A team whose
    market hasn't traded yet is taken as the other team's complement."""
    firsts: list[float | None] = []
    for rows in rows_by_index:
        first = min((r for r in rows if _kalshi_ts(r) >= since_ts), key=_kalshi_ts, default=None)
        firsts.append(float(first["yes_price_dollars"]) if first else None)
    if firsts[0] is None and firsts[1] is None:
        return list(fallback)
    if firsts[0] is None:
        return [1 - firsts[1], firsts[1]]
    if firsts[1] is None:
        return [firsts[0], 1 - firsts[0]]
    return firsts


def detect_rlm(prices: list[float], view: dict) -> dict | None:
    """Reverse line move: most of the buys on one side while that side's price has
    dropped since the day's first trade."""
    buys = view["buys"]
    total = sum(buys)
    if total < NBA_FLOW_RLM_MIN_BUYS:
        return None
    for i in (0, 1):
        share = buys[i] / total
        drop = view["open"][i] - prices[i]
        if share >= NBA_FLOW_RLM_SHARE and drop >= NBA_FLOW_RLM_MOVE - 1e-9:
            return {"side": i, "share": share, "drop": drop}
    return None


def _platforms(game: dict, st: dict) -> list[tuple[str, dict, dict]]:
    """(label, market data, saved state) for each platform the game is on."""
    out = [("Polymarket", game, st)]
    if game.get("kalshi") and st.get("k"):
        out.append(("Kalshi", game["kalshi"], st["k"]))
    return out


def _lines_text(game: dict, data: dict, view: dict) -> str:
    last_lines = view.get("last_lines") or {}
    parts = []
    spread = data.get("spread")
    if spread:
        team0, team1 = (game["abbrevs"].get(t, t) for t in spread["outcomes"])
        moved = last_lines.get("spread")
        first = game["abbrevs"].get(game["outcomes"][0], game["outcomes"][0])
        was = f" (was {first} {moved:+g})" if moved is not None and moved != spread["first_line"] else ""
        parts.append(f"Spread **{team0} {spread['line']:+g}** ({spread['prices'][0] * 100:.0f}¢) · "
                     f"**{team1} {-spread['line']:+g}** ({spread['prices'][1] * 100:.0f}¢){was}")
    total_line = data.get("total")
    if total_line:
        moved = last_lines.get("total")
        was = f" (was {moved:g})" if moved is not None and moved != total_line["line"] else ""
        parts.append(f"Total **O {total_line['line']:g}** ({total_line['prices'][0] * 100:.0f}¢) · "
                     f"**U {total_line['line']:g}** ({total_line['prices'][1] * 100:.0f}¢){was}")
    return "\n".join(parts) or "—"


def _money_text(game: dict, view: dict) -> str:
    buys, bets = view["buys"], view.get("buys_n", [0, 0])
    total = sum(buys)
    if total < 0.5:
        return "No buys yet."
    before = view.get("buys_at_last_post") or buys
    a, b = (game["abbrevs"].get(o, o) for o in game["outcomes"])
    text = (f"{a} **{_usd_short(buys[0])}** ({buys[0] / total:.0%}) · {b} **{_usd_short(buys[1])}** ({buys[1] / total:.0%})"
            f" · {_usd_short(total)} total\n"
            f"Bets: {a} {bets[0]:,} · {b} {bets[1]:,} · {sum(bets):,} total\n"
            f"Since last update: {a} {_vol_change(buys[0] - before[0])} · {b} {_vol_change(buys[1] - before[1])}")
    leader = 0 if buys[0] >= buys[1] else 1
    prev = view.get("money_leader")
    if prev is not None and prev != leader:
        codes = (a, b)
        text += f"\n⬆️ **{codes[leader]}** took the money lead · ⬇️ {codes[1 - leader]}"
    return text


def build_flow_embed(game: dict, st: dict, kind: str, rlms: list[tuple[str, dict, dict]] | None = None) -> discord.Embed:
    """One game's card with Polymarket and Kalshi side by side. Volume is each site's own
    figure; Money is the USD spent buying each side and the number of those buys.
    Green/red arrows appear only when a side takes over the favourite spot or the money lead."""
    sport = FLOW_SPORTS[game["sport"]]
    start_ts = int(game["start"].timestamp())
    description = f"{sport['start_word']} <t:{start_ts}:t> (<t:{start_ts}:R>)"
    for label, rlm, view in rlms or []:
        i, o = rlm["side"], 1 - rlm["side"]
        prices = game["prices"] if label == "Polymarket" else game["kalshi"]["prices"]
        description = (f"🚨 **{label}: {rlm['share']:.0%} of the money is on {game['outcomes'][i]}**, but the line moved "
                       f"toward **{game['outcomes'][o]}**: {view['open'][o] * 100:.0f}¢ at open → {prices[o] * 100:.0f}¢ now.\n"
                       + description)
    e = discord.Embed(
        title=game["title"],
        url=f"https://polymarket.com/event/{game['slug']}",
        description=description,
        colour={"hourly": 0x1D428A, "final": 0x8E44AD, "move": 0xF0A030, "rlm": 0xE03A3E}[kind],
    )
    platforms = _platforms(game, st)
    for i, name in enumerate(game["outcomes"]):
        rows = []
        for label, data, view in platforms:
            p = data["prices"][i]
            odds = "—" if p <= 0 else f"{kalshi_payout(p):.2f}x" if label == "Kalshi" else f"{1 / p:.2f}x"
            fav = 0 if data["prices"][0] >= data["prices"][1] else 1
            prev_fav = view.get("fav")
            flip = ""
            if prev_fav is not None and prev_fav != fav:
                flip = " ⬆️ now favored" if i == fav else " ⬇️ lost favorite"
            day_open = (view.get("day_open") or {}).get("prices", view["open"])
            rows.append(f"**{label}** {p * 100:.1f}¢ ({odds}){flip}\n"
                        f"{_flow_move(p - view['last_post'][i])} last · {_flow_move(p - day_open[i])} today\n"
                        f"{_flow_move(p - view['open'][i])} since open ({view['open'][i] * 100:.0f}¢)")
        if not game.get("kalshi"):
            rows.append("**Kalshi** not listed")
        e.add_field(name=name, value="\n".join(rows)[:1024], inline=True)
    e.add_field(name="Main lines",
                value="\n".join(f"__{label}__\n{_lines_text(game, data, view)}" for label, data, view in platforms)[:1024],
                inline=False)
    vol_rows = []
    for label, data, view in platforms:
        last_vol = view.get("last_volumes") or {}
        vol_rows.append(f"__{label}__ " + " · ".join(
            f"{name} **{_usd_short(data['volumes'][key])}** ({_vol_change(data['volumes'][key] - last_vol.get(key, data['volumes'][key]))})"
            for key, name in NBA_FLOW_VOLUME_LABELS))
    e.add_field(name="Total volume", value="\n".join(vol_rows)[:1024], inline=False)
    e.add_field(name="Money",
                value="\n".join(f"__{label}__\n{_money_text(game, view)}" for label, _, view in platforms)[:1024],
                inline=False)
    e.add_field(name=f"Big bettors (${NBA_FLOW_BIG_BET:,.0f}+)",
                value="\n".join(_big_bettors_text(game, label, view) for label, _, view in platforms)[:1024],
                inline=False)
    return e


def _flow_history_path(day: str) -> str:
    return os.path.join(NBA_FLOW_HISTORY_DIR, f"{day}.jsonl")


def _record_flow(day: str, entries: list[dict]) -> None:
    """Append to that day's flow history (one JSON object per line), kept for spotting trends."""
    if not entries:
        return
    os.makedirs(NBA_FLOW_HISTORY_DIR, exist_ok=True)
    with open(_flow_history_path(day), "a", encoding="utf-8") as f:
        for entry in entries:
            f.write(json.dumps(entry) + "\n")


def _flow_series(day: str, slug: str) -> tuple[list[tuple[int, float]], list[tuple[int, float]]]:
    """(timestamp, first-team price) on Polymarket and on Kalshi from that day's and the
    previous day's checks, so the chart covers the time since the market opened."""
    poly, kalshi = [], []
    previous = (datetime.date.fromisoformat(day) - datetime.timedelta(days=1)).isoformat()
    for d in (previous, day):
        try:
            with open(_flow_history_path(d), "r", encoding="utf-8") as f:
                for line in f:
                    if f'"{slug}"' not in line:
                        continue
                    entry = json.loads(line)
                    if entry.get("slug") != slug or "posted" in entry or not entry.get("prices"):
                        continue
                    poly.append((int(entry["ts"]), float(entry["prices"][0])))
                    if (entry.get("kalshi") or {}).get("prices"):
                        kalshi.append((int(entry["ts"]), float(entry["kalshi"]["prices"][0])))
        except OSError:
            pass
    return sorted(poly), sorted(kalshi)


def render_flow_chart(game: dict, series: tuple[list[tuple[int, float]], list[tuple[int, float]]]) -> io.BytesIO | None:
    """Both teams' win chance through the day: Polymarket solid, Kalshi dashed."""
    poly, kalshi = series
    if len(poly) < 2:
        return None
    surf, ink, muted, grid = "#1a1a19", "#f0efec", "#898781", "#2c2c2a"
    colours = ("#3987e5", "#d95926")
    fig = Figure(figsize=(9, 4.2), dpi=130, facecolor=surf)
    ax = fig.add_subplot(111)
    ax.set_facecolor(surf)
    for points, style, label in ((poly, "-", "Polymarket"), (kalshi, "--", "Kalshi")):
        if len(points) < 2:
            continue
        times = [datetime.datetime.fromtimestamp(t, NBA_TZ) for t, _ in points]
        for k, name in enumerate(game["outcomes"]):
            values = [(p if k == 0 else 1 - p) * 100 for _, p in points]
            abbr = game["abbrevs"].get(name, name)
            ax.plot(times, values, color=colours[k], lw=2 if style == "-" else 1.4, ls=style,
                    label=f"{abbr} {label} {values[-1]:.0f}%", drawstyle="steps-post")
            ax.plot([times[-1]], [values[-1]], "o", ms=5, color=colours[k], mec=surf, mew=1.5)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(grid)
    ax.grid(axis="y", color=grid, lw=0.8)
    ax.tick_params(colors=muted, labelsize=8.5, length=0)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%-I %p" if os.name != "nt" else "%I %p", tz=NBA_TZ))
    fig.subplots_adjust(bottom=0.2)
    legend = ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.1), frameon=False, fontsize=8.5, ncol=4)
    for text in legend.get_texts():
        text.set_color(ink)
    fig.suptitle(f"{game['title']} · % to win (solid Polymarket, dashed Kalshi)", x=0.125, ha="left", color=ink,
                 fontsize=12, fontweight="bold")
    buf = io.BytesIO()
    FigureCanvasAgg(fig).print_png(buf)
    buf.seek(0)
    return buf


async def _send_flow_cards(header: str, cards: list[tuple[discord.Embed, io.BytesIO | None]]) -> None:
    """Post cards (each optionally with a chart) to the flow channel, split to stay inside
    Discord's limits (10 embeds and 6000 characters per message)."""
    channel = bot.get_channel(NBA_FLOW_CHANNEL_ID) or await bot.fetch_channel(NBA_FLOW_CHANNEL_ID)
    batch, files, size, first = [], [], 0, True
    for n, (embed, chart) in enumerate(cards):
        if batch and (len(batch) == 10 or size + len(embed) > 5500):
            await channel.send(content=header if first else None, embeds=batch, files=files)
            batch, files, size, first = [], [], 0, False
        if chart is not None:
            name = f"flow_{n}.png"
            embed.set_image(url=f"attachment://{name}")
            files.append(discord.File(chart, filename=name))
        batch.append(embed)
        size += len(embed)
    await channel.send(content=header if first else None, embeds=batch, files=files)


async def _update_poly_state(loop, g: dict, st: dict | None, today: str) -> dict:
    """Bring a game's Polymarket totals up to date. The first time (or after an upgrade
    that added new totals) the whole trade history is read, which also gives the
    opening line."""
    if st is None or "buys_n" not in st:
        rows = await loop.run_in_executor(None, fetch_market_trades, g["condition"], 0)
        opening = _opening_prices(rows, g["outcomes"], 0, g["prices"])
        st = {"open": opening, "last_post": list(g["prices"]), "last_post_ts": 0, "buys": [0.0, 0.0], "buys_n": [0, 0],
              "wallets": [{}, {}], "buys_ts": 0, "buys_edge": []}
    else:
        rows = await loop.run_in_executor(None, fetch_market_trades, g["condition"], st["buys_ts"])
    _add_buys(st, rows, g["outcomes"])
    st["start"] = g["start"].isoformat()
    if (st.get("day_open") or {}).get("date") != today:
        st["day_open"] = {"date": today, "prices": list(g["prices"])}
    st.setdefault("last_volumes", dict(g["volumes"]))
    st.setdefault("buys_at_last_post", list(st["buys"]))
    return st


async def _update_kalshi_state(loop, g: dict, st: dict, today: str) -> None:
    k = g.get("kalshi")
    if not k:
        return
    view = st.get("k")
    if view is None or view.get("tickers") != k["tickers"] or "buys_n" not in view:
        rows = [await loop.run_in_executor(None, fetch_kalshi_trades, t, 0) for t in k["tickers"]]
        opening = _kalshi_opening(rows, 0, k["prices"])
        view = st["k"] = {"tickers": k["tickers"], "open": opening, "last_post": list(k["prices"]), "buys": [0.0, 0.0],
                          "buys_n": [0, 0], "big": [[], []], "big_n": [0, 0], "buys_ts": {}, "buys_edge": {}}
    else:
        rows = [await loop.run_in_executor(None, fetch_kalshi_trades, t, view["buys_ts"].get(str(i), 0))
                for i, t in enumerate(k["tickers"])]
    for i, r in enumerate(rows):
        _add_kalshi_buys(view, i, r)
    if (view.get("day_open") or {}).get("date") != today:
        view["day_open"] = {"date": today, "prices": list(k["prices"])}
    view.setdefault("last_volumes", dict(k["volumes"]))
    view.setdefault("buys_at_last_post", list(view["buys"]))


def _lines_snapshot(data: dict) -> dict:
    return {"spread": data["spread"]["first_line"] if data.get("spread") else None,
            "total": data["total"]["line"] if data.get("total") else None}


async def run_flow(force: bool = False) -> int:
    """Market flow for every NBA and NHL game, from Polymarket and Kalshi. Games are
    tracked from when their market opens: tomorrow's games are checked hourly and only
    recorded, today's every few minutes. Today's games get an hourly post from
    NBA_FLOW_FIRST_HOUR, a post every NBA_FLOW_FINAL_EVERY_MINUTES in their last
    NBA_FLOW_FINAL_MINUTES, an alert when either site's line moves NBA_FLOW_MOVE_ALERT
    since the last post, and a reverse-line-move alert on either site. force posts every
    upcoming game today now. Returns cards posted."""
    loop = asyncio.get_running_loop()
    now = datetime.datetime.now(NBA_TZ)
    now_ts = int(now.timestamp())
    today = now.date().isoformat()
    state = _load_nba_flow()
    state.pop("day", None)
    state.setdefault("games", {})
    for slug in [s for s, v in state["games"].items()
                 if v.get("start") and _parse_gamma_time(v["start"]).timestamp() < now_ts - 12 * 3600]:
        del state["games"][slug]

    days = [now.date()]
    if now_ts - state.get("future_checked", 0) >= 3600:
        days.append(now.date() + datetime.timedelta(days=1))
        state["future_checked"] = now_ts

    upcoming: list[dict] = []
    future: list[dict] = []
    for sport in FLOW_SPORTS:
        for d in days:
            try:
                games = await loop.run_in_executor(None, fetch_moneylines, sport, d)
            except Exception as exc:
                log.warning("Market flow: couldn't load %s games for %s from Polymarket: %s", sport.upper(), d, exc)
                continue
            try:
                kalshi_games = await loop.run_in_executor(None, fetch_kalshi_games, sport, d)
            except Exception as exc:
                log.warning("Market flow: couldn't load %s games for %s from Kalshi: %s", sport.upper(), d, exc)
                kalshi_games = []
            for g in games:
                if g["start"] > now:
                    attach_kalshi(g, kalshi_games)
                    (upcoming if d == now.date() else future).append(g)

    for g in upcoming + future:
        st = state["games"][g["slug"]] = await _update_poly_state(loop, g, state["games"].get(g["slug"]), today)
        try:
            await _update_kalshi_state(loop, g, st, today)
        except Exception as exc:
            log.warning("Market flow: Kalshi trades failed for %s: %s", g["slug"], exc)
            g["kalshi"] = None

    _record_flow(today, [
        {"ts": now_ts, "sport": g["sport"], "slug": g["slug"], "title": g["title"], "start": g["start"].isoformat(),
         "outcomes": g["outcomes"], "prices": g["prices"], "volumes": g["volumes"],
         "buys": state["games"][g["slug"]]["buys"], "bets": state["games"][g["slug"]]["buys_n"],
         "spread": g.get("spread"), "total": g.get("total"),
         "kalshi": ({"prices": g["kalshi"]["prices"], "volumes": g["kalshi"]["volumes"],
                     "buys": state["games"][g["slug"]]["k"]["buys"], "bets": state["games"][g["slug"]]["k"]["buys_n"],
                     "spread": g["kalshi"]["spread"], "total": g["kalshi"]["total"]} if g.get("kalshi") else None)}
        for g in upcoming + future
    ])

    try:
        await check_bet_signals(loop, upcoming + future, state, now)
    except Exception as exc:
        log.error("Bet signals failed: %s", exc)

    hour_key = now.strftime("%Y-%m-%dT%H")
    in_window = now.hour >= NBA_FLOW_FIRST_HOUR
    hourly = force or (in_window and state.get("last_hourly") != hour_key)
    rlm_by_slug: dict[str, list[tuple[str, dict, dict]]] = {}
    if in_window or force:
        for g in upcoming:
            for label, data, view in _platforms(g, state["games"][g["slug"]]):
                rlm = detect_rlm(data["prices"], view)
                prev = view.get("rlm")
                if rlm and (prev is None or prev["side"] != rlm["side"] or rlm["drop"] >= prev["drop"] + NBA_FLOW_RLM_MOVE - 1e-9):
                    rlm_by_slug.setdefault(g["slug"], []).append((label, rlm, view))

    def line_moved(g: dict) -> bool:
        return any(abs(data["prices"][i] - view["last_post"][i]) >= NBA_FLOW_MOVE_ALERT - 1e-9
                   for _, data, view in _platforms(g, state["games"][g["slug"]]) for i in (0, 1))

    batches: list[tuple[str, list[dict]]] = []
    if rlm_by_slug:
        batches.append(("rlm", [g for g in upcoming if g["slug"] in rlm_by_slug]))
    if hourly:
        batches.append(("hourly", [g for g in upcoming if g["slug"] not in rlm_by_slug]))
    else:
        final = [g for g in upcoming if g["slug"] not in rlm_by_slug
                 and (g["start"] - now).total_seconds() <= NBA_FLOW_FINAL_MINUTES * 60
                 and now_ts - state["games"][g["slug"]]["last_post_ts"] >= NBA_FLOW_FINAL_EVERY_MINUTES * 60 - 60]
        moved = [g for g in upcoming if in_window and g not in final and g["slug"] not in rlm_by_slug and line_moved(g)]
        batches += [("final", final), ("move", moved)]

    when = f"{now.hour % 12 or 12}:{now:%M} {now:%p} ET"
    posted = 0
    for kind, due in batches:
        for sport, cfg in FLOW_SPORTS.items():
            games = [g for g in due if g["sport"] == sport]
            if not games:
                continue
            header = {
                "hourly": f"## {cfg['name']} Market Flow · {when}",
                "final": f"## {cfg['name']} Market Flow · {cfg['starts']} within the hour · {when}",
                "move": f"## {cfg['name']} line move: {NBA_FLOW_MOVE_ALERT * 100:.0f}¢ or more since the last update · {when}",
                "rlm": f"## 🚨 {cfg['name']} reverse line move · {when}",
            }[kind]
            cards, records = [], []
            for g in games:
                st = state["games"][g["slug"]]
                rlms = rlm_by_slug.get(g["slug"])
                embed = build_flow_embed(g, st, kind, rlms)
                last_before_start = kind == "final" and (g["start"] - now).total_seconds() <= NBA_FLOW_FINAL_EVERY_MINUTES * 60
                chart = None
                if kind == "rlm" or last_before_start:
                    chart = await loop.run_in_executor(None, render_flow_chart, g, _flow_series(today, g["slug"]))
                cards.append((embed, chart))
                records.append({"ts": now_ts, "sport": sport, "slug": g["slug"], "posted": kind, "prices": g["prices"],
                                "kalshi_prices": g["kalshi"]["prices"] if g.get("kalshi") else None,
                                "rlm": [(label, rlm) for label, rlm, _ in rlms or []]})
                st["last_post_ts"] = now_ts
                for label, data, view in _platforms(g, st):
                    view.update(last_post=list(data["prices"]), last_volumes=dict(data["volumes"]),
                                buys_at_last_post=list(view["buys"]), last_lines=_lines_snapshot(data),
                                fav=0 if data["prices"][0] >= data["prices"][1] else 1,
                                money_leader=0 if view["buys"][0] >= view["buys"][1] else 1)
                for label, rlm, view in rlms or []:
                    view["rlm"] = rlm
            cards[-1][0].set_footer(text="Polymarket + Kalshi · volume matches each site · Money = USD spent buying each side")
            await _send_flow_cards(header, cards)
            _record_flow(today, records)
            posted += len(games)

    if hourly and not force:
        state["last_hourly"] = hour_key
    _save_nba_flow(state)
    return posted


def _signal_open(points: list[tuple[int, float]]) -> float | None:
    """Opening line as in the backtest: the average of the first 10 trades, once 15 exist."""
    if len(points) < 15:
        return None
    first = sorted(points)[:10]
    return sum(p for _, p in first) / len(first)


def _poly_points(condition: str, outcomes: list[str], since_ts: int, max_pages: int) -> list[tuple[int, float]]:
    rows = fetch_market_trades(condition, since_ts, max_pages=max_pages)
    return [(int(r["timestamp"]), float(r["price"]) if r["outcome"] == outcomes[0] else 1 - float(r["price"]))
            for r in rows if r.get("outcome") in outcomes]


def _kalshi_points(tickers: list[str], since_ts: int, max_pages: int) -> list[tuple[int, float]]:
    points = []
    for i, ticker in enumerate(tickers):
        for r in fetch_kalshi_trades(ticker, since_ts, max_pages=max_pages):
            yes = float(r.get("yes_price_dollars") or 0)
            if 0 < yes < 1:
                points.append((_kalshi_ts(r), yes if i == 0 else 1 - yes))
    return points


def _latest(points: list[tuple[int, float]]) -> float | None:
    return max(points)[1] if points else None


_nba_sims_cache: dict = {"ts": 0, "data": None}


def fetch_nba_sims() -> dict | None:
    """Today's NBA model file from the lolmodel site (same seal as the Top 20), cached for 30 minutes."""
    import base64
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    now = time.time()
    if _nba_sims_cache["data"] is not None and now - _nba_sims_cache["ts"] < 1800:
        return _nba_sims_cache["data"]
    resp = requests.get(NBA_SIMS_URL, params={"t": int(now)}, timeout=20)
    resp.raise_for_status()
    obj = resp.json()
    if obj.get("sealed"):
        key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=base64.b64decode(obj["salt"]),
                         iterations=obj["iter"]).derive(NBA_TOP20_PASSWORD.encode())
        obj = json.loads(AESGCM(key).decrypt(base64.b64decode(obj["iv"]), base64.b64decode(obj["data"]), None))
    _nba_sims_cache.update(ts=now, data=obj)
    return obj


def _model_spread_pick(sims: dict | None, g: dict, day: str) -> dict | None:
    if not sims:
        return None
    codes = {g["abbrevs"][o] for o in g["outcomes"]}
    for m in sims.get("games", []):
        if m.get("date") == day and {m.get("away"), m.get("home")} == codes:
            pick = (m.get("pick") or {}).get("spread") or {}
            if pick.get("team") and pick.get("line") is not None:
                return {"team": pick["team"], "line": float(pick["line"])}
    return None


def _load_bet_signals() -> list[dict]:
    try:
        with open(BET_SIGNAL_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return []


def _save_bet_signals(rows: list[dict]) -> None:
    tmp = BET_SIGNAL_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=1)
    os.replace(tmp, BET_SIGNAL_FILE)


def _cents(p: float) -> str:
    return f"{p * 100:.0f}¢"


def build_bet_signal_embed(g: dict, sig: dict) -> discord.Embed:
    sport = FLOW_SPORTS[g["sport"]]
    team = sig["team"]
    other = next(o for o in g["outcomes"] if o != team)
    bet = f"{team} ML"
    start = g["start"].astimezone(NBA_TZ)
    e = discord.Embed(title=f"✅ BET: {bet} · {sig['units']:g}u",
                      description=f"**{g['abbrevs'][team]} vs {g['abbrevs'][other]}** · {sport['start_word']} "
                                  f"{start.hour % 12 or 12}:{start:%M} {start:%p} ET (<t:{int(g['start'].timestamp())}:R>)",
                      colour=0x2E9E5B)
    why = [f"Polymarket: {team} {_cents(sig['poly_open'])} → {_cents(sig['poly_now'])} "
           f"(**{(sig['poly_now'] - sig['poly_open']) * 100:+.0f}¢** since open)"]
    if sig.get("kalshi_open") is not None:
        why.append(f"Kalshi: {team} {_cents(sig['kalshi_open'])} → {_cents(sig['kalshi_now'])} "
                   f"(**{(sig['kalshi_now'] - sig['kalshi_open']) * 100:+.0f}¢** since open)")
    e.add_field(name="Why", value="\n".join(why), inline=False)
    where = [f"Polymarket ML **{_cents(sig['poly_now'])}** ({1 / sig['poly_now']:.2f}x)"]
    if sig.get("kalshi_price"):
        where.append(f"Kalshi ML **{_cents(sig['kalshi_price'])}** ({kalshi_payout(sig['kalshi_price']):.2f}x after fee)")
    e.add_field(name="Best prices now", value="\n".join(where), inline=False)
    if sig.get("money_share") is not None:
        size = (f"**{sig['money_share']:.0%}** of Polymarket buys are on {g['abbrevs'][team]}, so the money is "
                + ("split or against the line → **2u**" if sig["double"] else "already with the line → **1u**"))
        e.add_field(name="Size", value=f"{size}\n{sig['size_note']}", inline=False)
    if sig.get("model_note"):
        e.add_field(name="Your NBA model", value=sig["model_note"], inline=False)
    e.add_field(name="Backtest (Oct–Dec)", value=sig["record_note"], inline=False)
    e.set_footer(text="1u = your standard bet (1–2% of bankroll). Bet before the game starts; graded automatically after.")
    return e


async def check_bet_signals(loop, games: list[dict], state: dict, now: datetime.datetime) -> None:
    """Measure each game's line move the way the backtest did and, about BET_SIGNAL_MINUTES
    before the start, post the bet for any game that qualifies. NBA: Polymarket moved
    BET_SIGNAL_MOVE or more. NHL: Polymarket and Kalshi both moved it the same way.
    Every bet is the moneyline."""
    now_ts = int(now.timestamp())
    for g in games:
        st = state["games"].get(g["slug"])
        if st is None:
            continue
        try:
            if st.get("sig_open_poly") is None:
                pts = await loop.run_in_executor(None, _poly_points, g["condition"], g["outcomes"], 0, 200)
                st["sig_open_poly"] = _signal_open(pts)
            k = g.get("kalshi")
            if k and (st.get("sig_open_kalshi") is None or st.get("sig_kalshi_tickers") != k["tickers"]):
                pts = await loop.run_in_executor(None, _kalshi_points, k["tickers"], 0, 200)
                st["sig_open_kalshi"] = _signal_open(pts)
                st["sig_kalshi_tickers"] = k["tickers"]
        except Exception as exc:
            log.warning("Bet signals: opening line failed for %s: %s", g["slug"], exc)
        if st.get("sig_open_poly") is not None:
            st["open"] = [st["sig_open_poly"], 1 - st["sig_open_poly"]]
        if st.get("k") and st.get("sig_open_kalshi") is not None:
            st["k"]["open"] = [st["sig_open_kalshi"], 1 - st["sig_open_kalshi"]]

    due = [g for g in games if g["start"] > now and (g["start"] - now).total_seconds() <= BET_SIGNAL_MINUTES * 60
           and g["slug"] in state["games"] and not state["games"][g["slug"]].get("signal_checked")]
    if not due:
        return
    today = now.date().isoformat()
    sims = None
    if any(g["sport"] == "nba" for g in due):
        try:
            sims = await loop.run_in_executor(None, fetch_nba_sims)
        except Exception as exc:
            log.warning("Bet signals: NBA model file failed: %s", exc)
    channel = None
    log_rows = _load_bet_signals()
    for g in due:
        st = state["games"][g["slug"]]
        st["signal_checked"] = True
        p_open = st.get("sig_open_poly")
        if p_open is None:
            continue
        try:
            p_now = _latest(await loop.run_in_executor(None, _poly_points, g["condition"], g["outcomes"], now_ts - 6 * 3600, 2))
            k = g.get("kalshi")
            k_open = st.get("sig_open_kalshi") if k else None
            k_now = None
            if k and k_open is not None:
                k_now = _latest(await loop.run_in_executor(None, _kalshi_points, k["tickers"], now_ts - 6 * 3600, 2))
        except Exception as exc:
            log.warning("Bet signals: current price failed for %s: %s", g["slug"], exc)
            continue
        if p_now is None:
            continue
        mp = p_now - p_open
        mk = (k_now - k_open) if (k_now is not None and k_open is not None) else None
        side = None
        if g["sport"] == "nba" and abs(mp) >= BET_SIGNAL_MOVE - 1e-9:
            side = 0 if mp > 0 else 1
        elif (g["sport"] == "nhl" and mk is not None and abs(mp) >= BET_SIGNAL_MOVE - 1e-9
              and abs(mk) >= BET_SIGNAL_MOVE - 1e-9 and (mp > 0) == (mk > 0)):
            side = 0 if mp > 0 else 1
        if side is None:
            continue
        team = g["outcomes"][side]
        flip = (lambda p: p) if side == 0 else (lambda p: 1 - p)
        buys = st.get("buys") or [0.0, 0.0]
        share = buys[side] / sum(buys) if sum(buys) else None
        double = share is not None and share < BET_SIGNAL_MONEY_SHARE
        sig = {"team": team, "units": BET_SIGNAL_UNITS[g["sport"]] * (2 if double else 1),
               "poly_open": flip(p_open), "poly_now": flip(p_now), "money_share": share, "double": double}
        if mk is not None:
            sig.update(kalshi_open=flip(k_open), kalshi_now=flip(k_now))
        if g.get("kalshi"):
            sig["kalshi_price"] = g["kalshi"]["prices"][side]
        if g["sport"] == "nba":
            sig["record_note"] = "NBA 3¢+ Polymarket line move: 214-128 (63%), +7.7% per bet, profitable every month"
            sig["size_note"] = ("Money split or against the line: 81-71, +25.6u (+17% per bet)" if double
                                else "Money already with the line: 133-57, +0.7u (about break-even)")
            pick = _model_spread_pick(sims, g, today)
            if pick:
                pick_abbr = pick["team"]
                picked_team = next((o for o in g["outcomes"] if g["abbrevs"][o] == pick_abbr), None)
                label = f"{pick_abbr} {pick['line']:+g}"
                if picked_team == team:
                    sig["model_note"] = f"Agrees: your spread pick is **{label}**."
                elif pick["line"] > 0:
                    sig["model_note"] = (f"⛔ Your spread pick is **{label}** (underdog), but the line moved against it. "
                                         f"Skip that dog on the moneyline (14-69 in the backtest when this happened).")
                else:
                    sig["model_note"] = f"Disagrees: your spread pick is **{label}**."
        else:
            sig["record_note"] = "NHL, Polymarket and Kalshi both moved 3¢+: 54-28 (66%), +18% per bet, profitable every month"
            sig["size_note"] = ("Money split or against the line: 22-9, +12.2u (+39% per bet)" if double
                                else "Money already with the line: 32-19, +2.5u (+5% per bet)")
        try:
            channel = channel or bot.get_channel(BET_SIGNAL_CHANNEL_ID) or await bot.fetch_channel(BET_SIGNAL_CHANNEL_ID)
            msg = await channel.send(embed=build_bet_signal_embed(g, sig))
        except discord.HTTPException as exc:
            log.error("Bet signals: couldn't post %s: %s", g["slug"], exc)
            continue
        log_rows.append({"slug": g["slug"], "sport": g["sport"], "team": team, "units": sig["units"],
                         "price": sig["poly_now"], "start": g["start"].isoformat(), "posted": now_ts,
                         "message_id": msg.id, "status": "pending"})
        _save_bet_signals(log_rows)


def _grade_signal(row: dict) -> tuple[str, float | None] | None:
    """("won" | "lost", units) once Polymarket has settled the moneyline, else None."""
    resp = requests.get(GAMMA_EVENTS_API, params={"slug": row["slug"]}, timeout=20)
    resp.raise_for_status()
    events = resp.json()
    if not events:
        return None
    for m in events[0].get("markets", []):
        outcomes = json.loads(m.get("outcomes") or "[]")
        prices = [float(x) for x in json.loads(m.get("outcomePrices") or "[]")]
        if m.get("sportsMarketType") != "moneyline" or row["team"] not in outcomes or sorted(prices) != [0.0, 1.0]:
            continue
        if prices[outcomes.index(row["team"])] != 1.0:
            return "lost", -row["units"]
        return "won", row["units"] * (1 / row["price"] - 1)
    return None


async def grade_bet_signals() -> None:
    rows = _load_bet_signals()
    now_ts = time.time()
    pending = [r for r in rows if r["status"] == "pending"
               and _parse_gamma_time(r["start"]).timestamp() + BET_SIGNAL_GRADE_HOURS * 3600 <= now_ts]
    if not pending:
        return
    loop = asyncio.get_running_loop()
    channel = bot.get_channel(BET_SIGNAL_CHANNEL_ID) or await bot.fetch_channel(BET_SIGNAL_CHANNEL_ID)
    for r in pending:
        try:
            result = await loop.run_in_executor(None, _grade_signal, r)
        except Exception as exc:
            log.warning("Bet signals: grading %s failed: %s", r["slug"], exc)
            continue
        if result is None:
            continue
        r["status"], r["profit"] = result
        _save_bet_signals(rows)
        done = [x for x in rows if x["status"] in ("won", "lost")]
        w = sum(x["status"] == "won" for x in done)
        total = sum(x["profit"] for x in done)
        text = (f"{'✅' if r['status'] == 'won' else '❌'} **{r['team']} ML** {r['status']} · {r['profit']:+.2f}u\n"
                f"Signals record: **{w}-{len(done) - w}** · {total:+.2f}u")
        try:
            msg = channel.get_partial_message(r["message_id"])
            await msg.add_reaction("✅" if r["status"] == "won" else "❌")
            await msg.reply(text, mention_author=False)
        except discord.HTTPException as exc:
            log.warning("Bet signals: couldn't post the result for %s: %s", r["slug"], exc)


@tasks.loop(minutes=NBA_FLOW_CHECK_MINUTES)
async def nba_flow_loop() -> None:
    try:
        await run_flow()
    except Exception as exc:
        log.error("Market flow check failed: %s", exc)
    try:
        await grade_bet_signals()
    except Exception as exc:
        log.error("Bet signal grading failed: %s", exc)


@bot.tree.command(name="nbaflow", description="ADMIN ONLY: Post the NBA and NHL market flow for today's games now")
@app_commands.guilds(discord.Object(NBA_FLOW_GUILD_ID))
@app_commands.default_permissions(administrator=True)
@admin_or_superuser()
async def nbaflow(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    try:
        posted = await run_flow(force=True)
    except Exception as exc:
        log.error("On-demand NBA market flow failed: %s", exc)
        return await interaction.followup.send("❌ Couldn't build the market flow right now. Try again in a minute.", ephemeral=True)
    if not posted:
        return await interaction.followup.send("No NBA or NHL games left to start today.", ephemeral=True)
    await interaction.followup.send(f"✅ Posted {posted} game(s) in <#{NBA_FLOW_CHANNEL_ID}>.", ephemeral=True)


@bot.tree.command(name="sunshine", description="⚙️ Advanced settings")
@app_commands.guilds(discord.Object(VERITAS_GUILD_ID))
async def sunshine(interaction: discord.Interaction):
    if interaction.channel_id != SUNSHINE_CHANNEL_ID:
        return await interaction.response.send_message("❌ This command cannot be used here.", ephemeral=True)
    await interaction.response.send_modal(SunshineModal())


bot.run(token)