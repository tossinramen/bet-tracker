"""Loads and saves data/bets.json: one shared copy in memory, and saves that cannot leave half a file."""

import json
import os


class BetStore:
    def __init__(self, path):
        self.path = path
        self.data = None
        self.seen = None  # the file's identity when it was last read or written

    def _stamp(self):
        try:
            s = os.stat(self.path)
        except FileNotFoundError:
            return None
        return s.st_mtime_ns, s.st_size, s.st_ino

    def load(self) -> dict:
        """The shared data. Read from disk again only if the file was changed by hand.

        A broken file raises instead of looking empty, so the next save cannot wipe every bet.
        """
        stamp = self._stamp()
        if self.data is not None and stamp in (self.seen, None):
            return self.data
        if stamp is None:
            self.data = {}
            return self.data
        with open(self.path, "r", encoding="utf-8") as f:
            try:
                data = json.load(f)
            except ValueError as exc:
                raise RuntimeError(f"{self.path} is damaged. Nothing was changed. Restore a backup.") from exc
        if not isinstance(data, dict):
            raise RuntimeError(f"{self.path} does not hold bet data. Nothing was changed. Restore a backup.")
        self.data, self.seen = data, stamp
        return data

    def save(self, data: dict) -> None:
        """Write a full new file beside the old one, then swap it in."""
        temp = self.path + ".tmp"
        with open(temp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, self.path)
        self.data, self.seen = data, self._stamp()
