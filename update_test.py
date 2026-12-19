"""
update_test.py - checks that a failed save in update.py can't lose the salaries already saved.

Runs the real salaries step on a temporary database with made-up salaries. Never opens data/nba.db or goes online.

Run it:    python update_test.py
"""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import pandas as pd

import contracts
import injuries
import update

SEASON = update.season_id(update.CURRENT_SEASON)


def salaries(*amounts):
    return pd.DataFrame(
        {
            "BREF_ID": [f"player{i}" for i in range(len(amounts))],
            "PLAYER_NAME": [f"Player {i}" for i in range(len(amounts))],
            "TEAM_ABBREVIATION": "BOS",
            "SEASON_ID": SEASON,
            "SALARY": pd.Series(amounts, dtype=object),
            "OPTION": "",
        }
    )


class SalariesStep(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        with closing(sqlite3.connect(self.path)) as conn:
            people = {"PERSON_ID": [1], "PLAYER_FIRST_NAME": ["Player"], "PLAYER_LAST_NAME": ["0"], "TO_YEAR": ["2026"]}
            pd.DataFrame(people).to_sql("players", conn, index=False)
            old = salaries(100, 200).assign(PLAYER_ID=1, PULLED_AT="2026-01-01T00:00:00")  # old enough to pull again
            old.to_sql("contracts", conn, index=False)

    def run_update(self, new):
        """The salaries step, then the injuries step, which saves its work on the same connection."""
        real_step = update.step

        def only_these(name, func):
            if name in ("contracts", "injuries"):
                real_step(name, func)

        report = pd.DataFrame({"report_time": ["now"], "player": ["Player 0"], "game_date": ["today"]})
        with (
            patch.object(update, "DB_PATH", self.path),
            patch.object(update, "step", only_these),
            patch.object(contracts, "collect", lambda: new),
            patch.object(injuries, "fetch_report", lambda season: (report, "")),
        ):
            update.collect(update.CURRENT_SEASON, skip_pbp=True)

    def saved(self):
        with closing(sqlite3.connect(self.path)) as conn:
            later = conn.execute("SELECT COUNT(*) FROM injuries").fetchone()[0]
            self.assertEqual(later, 1, "the later step should have saved")
            return [r[0] for r in conn.execute("SELECT SALARY FROM contracts ORDER BY SALARY")]

    def test_good_run_replaces_the_rows(self):
        self.run_update(salaries(300, 400, 500))
        self.assertEqual(self.saved(), [300, 400, 500])

    def test_failure_before_the_write_keeps_the_old_rows(self):
        real_write = update._write

        def broken(conn, df, table):
            if table == "contracts":
                raise RuntimeError("made-up failure")
            real_write(conn, df, table)

        with patch.object(update, "_write", broken):
            self.run_update(salaries(300, 400))
        self.assertEqual(self.saved(), [100, 200])

    def test_failure_during_the_write_keeps_the_old_rows(self):
        self.run_update(salaries(300, object()))  # the second row can't be saved
        self.assertEqual(self.saved(), [100, 200])


if __name__ == "__main__":
    unittest.main()
