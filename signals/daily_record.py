"""Daily and all-time records by sport and bet type, read from the alert ledgers."""

import datetime as dt
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import discord

ET = ZoneInfo("America/New_York")
SINCE = dt.date(2026, 12, 26)
SPORTS = ("NBA ML", "NBA ATS", "NBA props", "NFL ML", "NFL ATS", "NHL", "NCAAB")
LEDGERS = {
    "nba_alerts.json": "NBA ML",
    "nba_ats_alerts.json": "NBA ATS",
    "nfl_alerts.json": "NFL ML",
    "nfl_ats_alerts.json": "NFL ATS",
    "nhl_alerts.json": "NHL",
    "nhl_trend_alerts.json": "NHL",
    "ncaab_alerts.json": "NCAAB",
    "ncaab_trend_alerts.json": "NCAAB",
}


def game_day(start):
    """Eastern date of the slate. A tip shortly after midnight belongs to the night before."""
    return (dt.datetime.fromtimestamp(start, ET) - dt.timedelta(hours=4)).date()


def load(data_dir):
    """Every staked pick as (sport, day, units, profit). Profit is None until it settles."""
    picks = []
    for name, sport in LEDGERS.items():
        path = Path(data_dir) / name
        if not path.exists():
            continue
        for row in json.loads(path.read_text(encoding="utf8")).values():
            day = game_day(row["start"])
            if not row["units"] or day < SINCE:
                continue
            group = "NBA props" if row.get("kind") == "PROP" else sport
            picks.append((group, day, row["units"], row.get("profit")))
    return picks


def line(name, picks):
    # A void pays exactly zero and counts as neither a result nor a stake.
    done = [(units, profit) for _, _, units, profit in picks if profit]
    if not done:
        return f"{name:<10}{'0-0':>6}{'-':>9}{'-':>7}"
    wins = sum(profit > 0 for _, profit in done)
    net = sum(profit for _, profit in done)
    roi = net / sum(units for units, _ in done)
    return f"{name:<10}{f'{wins}-{len(done) - wins}':>6}{f'{net:+.2f}u':>9}{f'{roi:+.0%}':>7}"


def table(picks):
    rows = [f"{'':<10}{'W-L':>6}{'Units':>9}{'ROI':>7}"]
    rows += [line(s, [p for p in picks if p[0] == s]) for s in SPORTS]
    rows += ["-" * 32, line("Total", picks)]
    return "```\n" + "\n".join(rows) + "\n```"


def embed(picks, day):
    """The card for one finished day, plus the running total through that day."""
    picks = [p for p in picks if p[1] <= day]
    today = [p for p in picks if p[1] == day]
    net = sum(p[3] or 0 for p in today)
    card = discord.Embed(
        title=f"Daily record · {day:%A, %B} {day.day}",
        colour=0x15806B if net > 0 else 0xB3403A if net < 0 else 0x839095,
    )
    card.add_field(name=f"{day:%b} {day.day}", value=table(today), inline=False)
    card.add_field(
        name=f"All time · since {SINCE:%b} {SINCE.day}, {SINCE.year}",
        value=table(picks),
        inline=False,
    )
    waiting = sum(p[3] is None for p in picks)
    note = "Graded at the alert price after estimated fees"
    if waiting:
        note += f" · {waiting} pick{'s' * (waiting != 1)} not settled yet"
    return card.set_footer(text=note)
