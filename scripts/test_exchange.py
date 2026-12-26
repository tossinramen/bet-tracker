"""Exchange prices, Kalshi backup, NBA history and the injury check. No network."""

import datetime as dt
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from signals import exchange as x, injuries, nba_results
from signals.book_trends import games_by_start

START = 1798322400  # Dec 26, 5pm Eastern
GAME = dict(
    slug="nfl-cin-ind-2026-12-27",
    league="nfl",
    start=START,
    teams=["Bengals", "Colts"],
    codes=["CIN", "IND"],
)


def market(kind, outcomes, bid, ask, line=None, **kw):
    return dict(
        dict(
            sportsMarketType=kind,
            outcomes=json.dumps(outcomes),
            clobTokenIds=json.dumps([kind + "0", kind + "1"]),
            conditionId="0xA",
            bestBid=bid,
            bestAsk=ask,
            line=line,
            active=True,
            acceptingOrders=True,
            closed=False,
            feeSchedule={"rate": 0.05},
        ),
        **kw,
    )


def event():
    return dict(
        slug=GAME["slug"],
        markets=[
            market("moneyline", ["Bengals", "Colts"], 0.39, 0.41),
            market("spreads", ["Colts", "Bengals"], 0.49, 0.51, -2.5),
            market("spreads", ["Colts", "Bengals"], 0.30, 0.32, -6.5),
            market("spreads", ["Colts", "Bengals"], 0.01, 0.99, -3.5),
            market("first_half_spreads", ["Colts", "Bengals"], 0.5, 0.5, -1.5),
            market("totals", ["Over", "Under"], 0.48, 0.50, 44.5),
        ],
    )


def missing():
    return requests.HTTPError(response=Mock(status_code=404))


class Prices(unittest.TestCase):
    def test_main_line_and_team_order(self):
        b = x.poly_board(GAME, event())
        self.assertEqual((b["spreads"], b["total"]), ([2.5, -2.5], 44.5))
        self.assertAlmostEqual(b["ml"][0], 0.4)
        book = dict(
            market="0xa",
            asset_id="spreads1",
            asks=[dict(price=".53", size="5"), dict(price=".52", size="9")],
        )
        with patch.object(x, "get", return_value=book) as get:
            t = x.poly_ticket(GAME, b, "spread", 0)
            self.assertEqual(get.call_args.kwargs["token_id"], "spreads1")
        self.assertEqual((t["ask"], t["ask_size"]), (0.52, 9))
        self.assertAlmostEqual(t["all_in"], 0.52 + 0.05 * 0.52 * 0.48)

    def test_distant_or_wide_lines_are_not_main(self):
        e = event()
        e["markets"] = [e["markets"][i] for i in (0, 2, 3)]
        self.assertIsNone(x.poly_board(GAME, e)["spreads"])
        e["markets"][0]["bestBid"] = 0.2
        self.assertIsNone(x.poly_board(GAME, e))

    def test_kalshi_backup_uses_eastern_date_and_either_order(self):
        def row(code, bid, ask, strike=None):
            return dict(
                ticker="T-" + code,
                status="active",
                yes_bid_dollars=str(bid),
                yes_ask_dollars=str(ask),
                floor_strike=strike,
            )

        data = {
            "KXNFLGAME-26DEC26INDCIN": [row("CIN", 0.4, 0.41), row("IND", 0.59, 0.6)],
            "KXNFLSPREAD-26DEC26INDCIN": [
                row("IND2", 0.5, 0.52, 2.5),
                row("IND7", 0.3, 0.32, 7.5),
                row("CIN2", 0.3, 0.32, 2.5),
            ],
        }

        def get(url, **kw):
            name = url.rsplit("/", 1)[1]
            if "gamma" in url:
                raise requests.ConnectionError("down")
            if "/markets/" in url:
                return dict(market=data["KXNFLSPREAD-26DEC26INDCIN"][0])
            if name not in data:
                raise missing()
            return dict(event=dict(markets=data[name]))

        with patch.object(x, "get", side_effect=get), self.assertLogs(
            "signals.exchange", "WARNING"
        ):
            b = x.board(GAME, ("ml", "spreads"))
            self.assertEqual((b["source"], b["spreads"]), ("Kalshi", [2.5, -2.5]))
            dog, fav = (x.ticket(GAME, b, "spread", i) for i in (0, 1))
        self.assertEqual((dog["yes"], dog["ask"]), (False, 0.5))
        self.assertEqual((fav["yes"], fav["ask"]), (True, 0.52))
        self.assertAlmostEqual(dog["all_in"], 0.5 + 0.07 * 0.25)

    def test_kalshi_settlement(self):
        for status, result, yes, expected in (
            ("active", "", True, None),
            ("finalized", "yes", True, 1),
            ("finalized", "yes", False, 0),
            ("finalized", "no", False, 1),
            ("finalized", "void", False, "void"),
        ):
            m = dict(market=dict(status=status, result=result))
            with patch.object(x, "get", return_value=m):
                row = dict(venue="Kalshi", ticker="T", yes=yes)
                self.assertEqual(x.settlement(row), expected)

    def test_relisted_game_is_one_game(self):
        teams = ["A", "B"]
        games = {
            s: dict(start=START, teams=teams)
            for s in ("nba-por-was-2026-12-24", "nba-por-was-2026-12-26")
        }
        self.assertEqual(list(games_by_start("nba", games)), ["nba-por-was-2026-12-26"])


class History(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = nba_results.NBAResults(folder.name)
        rows = {
            f"nba-por-was-2026-12-{d}": dict(
                a="POR", b="WAS", line=-3.5, score=[110, 100], start=START - (26 - d) * 86400
            )
            for d in (20, 22)
        }
        turnovers = patch.object(nba_results.NBAResults, "add_turnovers")
        if "turnover" not in self.id():
            turnovers.start()
            self.addCleanup(turnovers.stop)
        self.store.file.write_text(json.dumps(dict(season=2026, games=rows)))
        self.g = dict(slug="nba-was-por-2026-12-26", codes=["WAS", "POR"], start=START)

    def test_sides_and_strictly_prior(self):
        was, por = self.store.match(self.g)
        self.assertEqual((was.allowed, was.prev_cover, was.rest), (110, -6.5, 4))
        self.assertEqual((por.allowed, por.prev_cover, por.win), (100, 6.5, 1))

    def test_finished_game_is_added_and_missing_score_blocks(self):
        past = dict(slug="nba-por-lal-2026-12-24", codes=["POR", "LAL"], start=START - 2 * 86400)
        with patch.object(nba_results.time, "time", return_value=START), patch.object(
            nba_results.exchange, "poly_event", return_value=dict(markets=[], score="")
        ) as fetch:
            self.store.sync({"x": past})
            self.store.record_line(past["slug"], [1.5, -1.5])
            with self.assertRaisesRegex(ValueError, "Missing prior NBA score"):
                self.store.match(self.g)
            fetch.return_value = dict(markets=[], score="90-101", ended=True)
            self.store.sync({})
        fresh = nba_results.NBAResults(self.store.file.parent)
        self.assertEqual(fresh.match(self.g)[1].prev_cover, -9.5)

    def test_turnovers_need_the_same_score(self):
        games = {
            "2026-12-20|POR": [110, 18],
            "2026-12-20|WAS": [100, 12],
            "2026-12-22|POR": [110, 14],
            "2026-12-22|WAS": [99, 9],
        }
        with patch.object(nba_results.time, "time", return_value=START), patch.object(
            nba_results, "get", return_value=dict(season=2026, games=games)
        ) as get, self.assertLogs("signals.nba_results", "WARNING"):
            self.store.sync({})
            self.store.sync({})
            get.assert_called_once()
            self.assertTrue(math.isnan(self.store.match(self.g)[1].prev_tov))
            games["2026-12-22|WAS"][0] = 100
            self.store.turnovers_at = 0
            self.store.sync({})
        was, por = self.store.match(self.g)
        self.assertEqual((por.prev_tov, por.turnovers, was.turnovers), (14, 16, 10.5))

    def test_turnover_outage_keeps_the_rest(self):
        with patch.object(nba_results.time, "time", return_value=START), patch.object(
            nba_results, "get", side_effect=requests.ConnectionError
        ), self.assertLogs("signals.nba_results", "WARNING"):
            self.store.sync({})
        por = self.store.match(self.g)[1]
        self.assertTrue(math.isnan(por.prev_tov))
        self.assertEqual(por.allowed, 100)

    def test_cancelled_moved_and_all_star(self):
        past = dict(slug="nba-por-lal-2026-12-24", codes=["POR", "LAL"], start=START - 2 * 86400)
        star = dict(slug="nba-east-west-2026-12-24", codes=["EAST", "WEST"], start=START)
        when = dt.datetime.fromtimestamp(START + 86400, dt.timezone.utc).isoformat()
        moved = dict(markets=[dict(sportsMarketType="moneyline", gameStartTime=when)])
        with patch.object(nba_results.time, "time", return_value=START), patch.object(
            nba_results.exchange, "poly_event", return_value=moved
        ) as fetch:
            self.store.sync({"x": past, "s": star})
            self.store.match(self.g)
            self.assertNotIn(star["slug"], self.store.data["games"])
            self.store.data["games"][past["slug"]]["start"] = START - 86400
            fetch.return_value = dict(markets=[], closed=True)
            with self.assertLogs("signals.nba_results", "WARNING"):
                self.store.sync({})
            self.assertNotIn(past["slug"], self.store.data["games"])

    def test_wrong_season_and_missing_file(self):
        with self.assertRaisesRegex(ValueError, "another season"):
            self.store.match(dict(self.g, start=START + 330 * 86400))
        with self.assertRaises(FileNotFoundError):
            nba_results.NBAResults(Path(self.store.file.parent) / "none").match(self.g)


PAGE = """<div class="page-title__secondary">Starting lineups for December 26, 2026</div>
<div class="lineup is-nba"><div class="lineup__abbr">NY</div><div class="lineup__abbr">BOS</div>
<li><a title="Demo O&#39;Guard" href="/x">D. Guard</a> <span class="lineup__inj">Out</span></li>
<li><a title="Second Man" href="/x">S. Man</a><span class="lineup__inj">Ques</span></li>
<li><a title="Healthy Man" href="/x">H. Man</a></li></div>"""


class Injuries(unittest.TestCase):
    day = dt.date(2026, 12, 26)

    def test_lineups_and_stale_page(self):
        r = injuries.parse_lineups(PAGE, self.day, str.lower)
        self.assertEqual(r["teams"], {"NYK", "BOS"})
        self.assertEqual(r["status"], {"demo o'guard": "out", "second man": "questionable"})
        with self.assertRaises(ValueError):
            injuries.parse_lineups(PAGE, dt.date(2026, 12, 27), str.lower)

    def test_board_backup_then_nothing(self):
        board = dict(
            meta=dict(today=dt.datetime.now(injuries.ET).date().isoformat()),
            injury_games=[
                dict(teams=dict(NYK=[dict(n="A B", status="Out for season")], BOS=[]))
            ],
        )

        def get(url):
            if url == injuries.LINEUPS:
                raise requests.ConnectionError("down")
            return Mock(json=lambda: board)

        with patch.object(injuries, "_get", side_effect=get), patch.dict(
            injuries._cache, clear=True
        ), self.assertLogs("signals.injuries", "WARNING"):
            r = injuries.fetch(str.lower)
            self.assertEqual((r["source"], r["status"]), ("board", {"a b": "out"}))
            board["meta"]["today"] = "2020-01-01"
            injuries._cache.clear()
            with self.assertRaises(ValueError):
                injuries.fetch(str.lower)


if __name__ == "__main__":
    unittest.main()
