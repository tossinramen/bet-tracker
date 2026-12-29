"""Run python -m unittest scripts.test_bet_store from the bot directory."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bet_store import BetStore

BETS = {"1_2": [{"bet_id": "a", "pick": "Niño ✅", "units": 1.5}]}


class Store(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name, "bets.json")
        self.path.write_text(json.dumps(BETS), encoding="utf-8")
        self.store = BetStore(str(self.path))

    def test_one_shared_copy(self):
        self.assertEqual(self.store.load(), BETS)
        self.assertIs(self.store.load(), self.store.load())

    def test_save_survives_restart_in_the_same_format(self):
        data = self.store.load()
        data["1_3"] = []
        self.store.save(data)
        self.assertIs(self.store.load(), data)
        self.assertEqual(BetStore(str(self.path)).load(), data)
        self.assertEqual(self.path.read_text(encoding="utf-8"), json.dumps(data, indent=4, ensure_ascii=False))

    def test_hand_edit_is_picked_up(self):
        self.store.load()
        self.path.write_text('{"edited": []}', encoding="utf-8")
        self.assertEqual(self.store.load(), {"edited": []})

    def test_damaged_file_raises_and_is_left_alone(self):
        for text in ('{"1_2": [{"bet', "", "[]"):
            self.path.write_text(text, encoding="utf-8")
            with self.assertRaises(RuntimeError):
                BetStore(str(self.path)).load()
            self.assertEqual(self.path.read_text(encoding="utf-8"), text)

    def test_crash_while_saving_keeps_the_old_file(self):
        before = self.path.read_bytes()
        with patch("bet_store.json.dump", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.store.save({"new": []})
        self.assertEqual(self.path.read_bytes(), before)

    def test_first_run_and_vanished_file(self):
        self.assertEqual(BetStore(str(self.path) + ".none").load(), {})
        self.store.load()
        os.remove(self.path)
        self.assertEqual(self.store.load(), BETS)


if __name__ == "__main__":
    unittest.main()
