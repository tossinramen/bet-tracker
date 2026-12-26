"""Cache the public inputs once. No API keys or live bot connections."""

import argparse
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "data/trends"
LAST = "2026-12-24"


def fetch(item):
    name, url = item
    path = CACHE / name
    if path.exists():
        return
    for retry in range(4):
        try:
            response = requests.get(url, timeout=40)
            response.raise_for_status()
            if name.endswith(".json"):
                response.json()
            elif name.endswith(".parquet"):
                if response.content[:4] != b"PAR1":
                    raise ValueError(url)
            elif b"," not in response.content[:200]:
                raise ValueError(url)
            tmp = path.with_suffix(".part")
            tmp.write_bytes(response.content)
            tmp.replace(path)
            print(name, len(response.content), flush=True)
            return
        except (requests.RequestException, ValueError):
            if retry == 3:
                raise
            time.sleep(2**retry)


def download(sport):
    CACHE.mkdir(parents=True, exist_ok=True)
    if sport == "nfl":
        urls = {
            "games.csv": "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
        }
        for year in range(2014, 2027):
            if year < 2018:
                urls[f"pbp_epa_{year}.parquet"] = (
                    "https://github.com/nflverse/nflverse-data/releases/download/"
                    f"pbp/play_by_play_{year}.parquet"
                )
            urls[f"team{year}.csv"] = (
                "https://github.com/nflverse/nflverse-data/releases/download/"
                f"stats_team/stats_team_week_{year}.csv"
            )
    elif sport == "nhl":
        urls = {
            f"nhl{day}.json": f"https://api-web.nhle.com/v1/score/2026-12-{day}"
            for day in range(19, 25)
        }
    else:
        raise ValueError(sport)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(fetch, urls.items()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sport")
    download(parser.parse_args().sport)
