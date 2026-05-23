"""
Safe RPC connection diagnostic — run this on the server to debug without affecting the bot.
Usage:  python test_rpc.py
It connects to your RPC WebSocket, subscribes to Polymarket logs, and prints every
matching event it sees for 60 seconds. It does NOT start the Discord bot.
"""
import asyncio
import json
import os
import datetime
from dotenv import load_dotenv

load_dotenv()

RPC_WS_URL   = os.getenv("RPC_WS_URL", "") or os.getenv("ALCHEMY_WS_URL", "")
TRACKED_WALLETS = [w.strip() for w in os.getenv("TRACKED_WALLETS", "").split(",") if w.strip()]
WALLET_NAMES = {}
for entry in os.getenv("WALLET_NAMES", "").split(","):
    if ":" in entry:
        addr, name = entry.strip().split(":", 1)
        WALLET_NAMES[addr.strip().lower()] = name.strip()

POLYMARKET_CTF_EXCHANGE    = "0x4bFb41d5B3570DeFd03C39a9A4D8dE6Bd8B8982E"
POLYMARKET_NEG_RISK_EXCHANGE = "0xC5d563A36AE78145C45a50134d48A1215220f80a"
ORDER_FILLED_TOPIC = "0xd0a08e8c493f9c94f29311604c9de1b4e8c8d4c06bd0c789af57f2d65bfec0f6"

LISTEN_SECONDS = 60


async def main():
    if not RPC_WS_URL:
        print("❌  No RPC_WS_URL or ALCHEMY_WS_URL found in .env — nothing to test.")
        return

    provider = "QuickNode" if "quiknode" in RPC_WS_URL else "Alchemy" if "alchemy" in RPC_WS_URL else "Unknown"
    masked = RPC_WS_URL[:40] + "…" if len(RPC_WS_URL) > 40 else RPC_WS_URL
    print(f"Provider  : {provider}")
    print(f"URL       : {masked}")
    print(f"Wallets   : {TRACKED_WALLETS}")
    print(f"Listening for {LISTEN_SECONDS}s — waiting for Polymarket OrderFilled events…\n")

    try:
        import websockets
    except ImportError:
        print("❌  websockets package not installed. Run: pip install websockets")
        return

    wallets_lower = {w.lower() for w in TRACKED_WALLETS}
    events_seen = 0
    matches = 0

    try:
        async with websockets.connect(RPC_WS_URL, ping_interval=20, ping_timeout=10) as ws:
            sub_msg = json.dumps({
                "jsonrpc": "2.0", "id": 1, "method": "eth_subscribe",
                "params": [
                    "logs",
                    {
                        "address": [POLYMARKET_CTF_EXCHANGE, POLYMARKET_NEG_RISK_EXCHANGE],
                        "topics": [ORDER_FILLED_TOPIC],
                    },
                ],
            })
            await ws.send(sub_msg)
            ack = json.loads(await ws.recv())
            if "result" in ack:
                print(f"✅  Subscribed — subscription ID: {ack['result']}")
            elif "error" in ack:
                print(f"❌  Subscription error: {ack['error']}")
                return
            else:
                print(f"⚠️  Unexpected ack: {ack}")

            deadline = asyncio.get_event_loop().time() + LISTEN_SECONDS
            while asyncio.get_event_loop().time() < deadline:
                remaining = deadline - asyncio.get_event_loop().time()
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=min(remaining, 5))
                except asyncio.TimeoutError:
                    continue

                data = json.loads(raw)
                if "params" not in data:
                    continue

                log_event = data["params"]["result"]
                topics = log_event.get("topics", [])
                events_seen += 1

                if len(topics) < 4:
                    print(f"  [{datetime.datetime.now().strftime('%H:%M:%S')}] Event received but only {len(topics)} topics (need 4) — skipping")
                    continue

                maker = ("0x" + topics[2][-40:]).lower()
                taker = ("0x" + topics[3][-40:]).lower()
                tx    = log_event.get("transactionHash", "?")

                maker_name = WALLET_NAMES.get(maker, maker[:10] + "…")
                taker_name = WALLET_NAMES.get(taker, taker[:10] + "…")

                is_watched = bool(wallets_lower & {maker, taker})
                tag = "🎯 WATCHED WALLET" if is_watched else "   other trade"
                if is_watched:
                    matches += 1

                print(
                    f"  [{datetime.datetime.now().strftime('%H:%M:%S')}] {tag}"
                    f"  maker={maker_name}  taker={taker_name}"
                    f"  tx={tx[:18]}…"
                )

    except OSError as exc:
        print(f"\n❌  Could not connect: {exc}")
        print("    → Check that your URL/API key is correct and not expired.")
        return
    except Exception as exc:
        print(f"\n❌  Unexpected error: {exc}")
        return

    print(f"\n--- Summary ---")
    print(f"Total Polymarket events seen : {events_seen}")
    print(f"Events matching your wallets : {matches}")
    if events_seen == 0:
        print("\n⚠️  No events received at all.")
        print("   Possible causes:")
        print("   1. API key is wrong or expired — double-check your .env")
        print("   2. Wrong network — make sure the URL is for Polygon Mainnet, not Ethereum")
        print("   3. QuickNode free plan may not support eth_subscribe log filters — upgrade or switch to Alchemy")
    elif matches == 0:
        print("\n✅  WebSocket is working! No trades from your wallets during this window — that's normal if they're inactive.")
    else:
        print(f"\n✅  Everything looks good — {matches} wallet event(s) detected.")


if __name__ == "__main__":
    asyncio.run(main())
