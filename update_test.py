"""
update_test.py - checks that a failed save in update.py can't lose the rows already saved.

Covers every step that deletes old rows before writing new ones. Runs the real steps on a temporary database with
made-up rows. Never opens data/nba.db or goes online.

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
import moves
import update

NOW = update.season_id(update.CURRENT_SEASON)
LAST = "22025"
# injuries is last on purpose: a later step that saves its work
STEPS = ["schedule", "roles", "draft", "careers", "play_types", "matchups", "transactions", "contracts", "injuries"]
SEASON_TABLES = ["schedule", "player_roles", "play_types", "matchups"]
WHOLE_LISTS = ["players", "draft", "career_totals", "transactions"]  # no seasons: every row is replaced
TABLES = [*WHOLE_LISTS, "contracts", *SEASON_TABLES]


def rows(table, *values, season=NOW):
    """Made-up rows with the columns the steps need, plus VALUE to tell old from new."""
    n = range(len(values))
    df = pd.DataFrame({"VALUE": pd.Series(values, dtype=object)})
    if table == "players":
        return df.assign(
            PERSON_ID=list(n), PLAYER_FIRST_NAME="Player", PLAYER_LAST_NAME=[str(i) for i in n], TO_YEAR="2026"
        )
    if table in WHOLE_LISTS:
        return df
    df["SEASON_ID"] = season
    if table == "matchups":
        df["DEF_TEAM"] = "BOS"
    if table == "contracts":
        df = df.assign(BREF_ID=[f"player{i}" for i in n], PLAYER_NAME=[f"Player {i}" for i in n])
    return df


class FailedSaves(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"

    def save_old(self, old_layout=False):
        """Values 1 and 2 are this season's rows. 0 is last season's, which no run should touch."""
        self.path.unlink(missing_ok=True)
        with closing(sqlite3.connect(self.path)) as conn:
            for table in TABLES:
                df = rows(table, 1, 2)
                if table not in WHOLE_LISTS:
                    df = pd.concat([rows(table, 0, season=LAST), df]).assign(PULLED_AT="2026-01-01T00:00:00")
                if old_layout and table in SEASON_TABLES:
                    df = df.drop(columns="DEF_TEAM" if table == "matchups" else "SEASON_ID")
                df.to_sql(table, conn, index=False)

    def run_update(self, bad_table=None, fail=None):
        """The steps in STEPS, with new rows 3, 4 and 5. `fail` breaks bad_table 'before' or 'during' its write."""
        real_step, real_write = update.step, update._write

        def only_these(name, func):
            if name in STEPS:
                real_step(name, func)

        def write(conn, df, table):
            if table == bad_table and fail == "before":
                raise RuntimeError("made-up failure")
            real_write(conn, df, table)

        def new(table):
            # object() can't be saved, so the write breaks on its second row
            return rows(table, 3, object() if table == bad_table and fail == "during" else 4, 5)

        report = pd.DataFrame({"report_time": ["now"], "player": ["Player 0"], "game_date": ["today"]})
        with (
            patch.object(update, "DB_PATH", self.path),
            patch.object(update, "step", only_these),
            patch.object(update, "_write", write),
            patch.object(update.time, "sleep", lambda seconds: None),
            patch.object(update, "fetch_players", lambda: new("players")),
            patch.object(update, "fetch_draft", lambda: new("draft")),
            patch.object(update, "fetch_careers", lambda: new("career_totals")),
            patch.object(update, "fetch_roles", lambda season, cup_final=None: new("player_roles")),
            patch.object(update, "fetch_schedule", lambda season: new("schedule").assign(gameId="1", gameStatus=1)),
            patch.object(update, "fetch_play_types", lambda season: new("play_types")),
            patch.object(update, "fetch_matchups", lambda season: new("matchups")),
            patch.object(moves, "fetch", lambda: new("transactions")),
            patch.object(contracts, "collect", lambda: new("contracts")),
            patch.object(injuries, "fetch_report", lambda season: (report, "")),
        ):
            update.collect(update.CURRENT_SEASON, skip_pbp=True)

    def saved(self, table):
        with closing(sqlite3.connect(self.path)) as conn:
            later = conn.execute("SELECT COUNT(*) FROM injuries").fetchone()[0]
            self.assertEqual(later, 1, "the later step should have saved")
            return [r[0] for r in conn.execute(f"SELECT VALUE FROM {table} ORDER BY VALUE")]

    def test_good_run_replaces_the_rows(self):
        self.save_old()
        self.run_update()
        for table in TABLES:
            with self.subTest(table):
                self.assertEqual(self.saved(table), [3, 4, 5] if table in WHOLE_LISTS else [0, 3, 4, 5])

    def test_first_run_makes_the_tables(self):
        self.run_update()
        for table in TABLES:
            with self.subTest(table):
                self.assertEqual(self.saved(table), [3, 4, 5])

    def test_failed_save_keeps_the_old_rows(self):
        for table in TABLES:
            for fail in ("before", "during"):
                with self.subTest(table, fail=fail):
                    self.save_old()
                    self.run_update(table, fail)
                    self.assertEqual(self.saved(table), [1, 2] if table in WHOLE_LISTS else [0, 1, 2])

    def test_empty_reply_keeps_the_old_rows(self):
        self.save_old()
        nothing = pd.DataFrame({"VALUE": []})
        with closing(sqlite3.connect(self.path)) as conn:
            for table in WHOLE_LISTS:
                with self.subTest(table):
                    update.replace_all(conn, nothing, table)
                    self.assertEqual(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 2)

    def test_season_totals_fills_in_older_seasons_once(self):
        asked, broken = [], {"2025-26"}

        def fetch(season):
            asked.append(season)
            if season in broken:
                raise RuntimeError("made-up failure")
            return pd.DataFrame({"SEASON_ID": [update.season_id(season)], "VALUE": [1]})

        real_step = update.step
        with (
            patch.object(update, "DB_PATH", self.path),
            patch.object(update, "step", lambda name, func: name == "season_totals" and real_step(name, func)),
            patch.object(update, "FIRST_TOTALS", 2024),
            patch.object(update, "CURRENT_SEASON", "2026-27"),
            patch.object(update.time, "sleep", lambda seconds: None),
            patch.object(update, "fetch_season_totals", fetch),
        ):
            # past-season runs, so the current-season steps stay out of it
            update.collect("2024-25", skip_pbp=True)
            self.assertEqual(asked, ["2024-25", "2025-26"])
            broken.clear()
            asked.clear()
            update.collect("2024-25", skip_pbp=True)
            self.assertEqual(asked, ["2024-25", "2025-26", "2026-27"], "picks up where it broke")
            asked.clear()
            update.collect("2024-25", skip_pbp=True)
            self.assertEqual(asked, ["2024-25"], "older seasons are only pulled once")
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM season_totals").fetchone()[0], 3)

    def test_old_layout_starts_over(self):
        self.save_old(old_layout=True)
        self.run_update()
        for table in SEASON_TABLES:
            with self.subTest(table):
                self.assertEqual(self.saved(table), [3, 4, 5])

    def test_old_layout_failed_save_keeps_the_old_rows(self):
        for table in SEASON_TABLES:
            for fail in ("before", "during"):
                with self.subTest(table, fail=fail):
                    self.save_old(old_layout=True)
                    self.run_update(table, fail)
                    self.assertEqual(self.saved(table), [0, 1, 2])


def matchup_rows(game_id, teams=(1, 2), poss=500.0):
    """Made-up who-guarded-whom for one game: one row per defending team, `poss` possessions in all."""
    return pd.DataFrame(
        {
            "GAME_ID": game_id,
            "OFF_PLAYER_ID": [10, 20][: len(teams)],
            "OFF_TEAM_ID": list(reversed(teams)),
            "DEF_PLAYER_ID": [11, 21][: len(teams)],
            "DEF_TEAM_ID": list(teams),
            "partialPossessions": poss / len(teams),
        }
    )


class MatchupStubs(unittest.TestCase):
    """#145: NBA.com sometimes answers with a stub (a few rows, one team as 0). It must not count as a finished game."""

    def test_stubs_are_removed_skipped_and_retried(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with closing(sqlite3.connect(Path(folder.name) / "test.db")) as conn:
            games = [
                "A",
                "B",
                "C",
            ]  # A: whole, saved earlier. B: stub saved earlier. C: new, NBA.com still sends a stub
            pd.DataFrame({"GAME_ID": games, "GAME_DATE": "2026-10-24", "SEASON_ID": NOW, "WL": "W"}).to_sql(
                "team_games", conn, index=False
            )
            pd.concat([matchup_rows("A"), matchup_rows("B", teams=(0,), poss=5)]).to_sql(
                "game_matchups", conn, index=False
            )
            asked = []

            def fetch(game_id):
                asked.append(game_id)
                return matchup_rows(game_id) if game_id == "B" else matchup_rows(game_id, teams=(0,), poss=5)

            with patch.object(update, "fetch_game_matchups", fetch), patch.object(update.time, "sleep", lambda s: 0):
                update.save_game_matchups(conn, update.CURRENT_SEASON)
                self.assertEqual(asked, ["B", "C"], "the saved stub (B) and the new game (C) are asked for; A isn't")
                saved = dict(conn.execute("SELECT GAME_ID, COUNT(*) FROM game_matchups GROUP BY GAME_ID").fetchall())
                self.assertEqual(saved, {"A": 2, "B": 2}, "B is replaced by its whole reply; C's stub isn't saved")
                update.save_game_matchups(conn, update.CURRENT_SEASON)
                self.assertEqual(asked[-1], "C", "C is tried again next run")


class PastInjuries(unittest.TestCase):
    """#156: past injury reports are only asked for when none is saved near that time, and what's found is saved."""

    def test_only_missing_reports_are_asked_for(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with closing(sqlite3.connect(Path(folder.name) / "test.db")) as conn:
            pd.DataFrame(
                {"GAME_ID": ["A", "B"], "GAME_DATE": ["2026-11-01", "2026-11-02"], "SEASON_ID": NOW, "WL": "W"}
            ).to_sql("team_games", conn, index=False)
            saved = {"report_time": "2026-11-01T17:15:00", "player": "Someone", "game_date": "11/01/2026"}
            pd.DataFrame([saved]).to_sql("injuries", conn, index=False)
            asked = []

            def near(day, target):
                asked.append((day, target))
                return None if target == "11:00" else f"https://example/{day}"

            def read(url):
                return pd.DataFrame([{"report_time": url[-10:] + "T17:00:00", "player": "Someone", "game_date": "x"}])

            with patch.object(injuries, "report_url_near", near), patch.object(injuries, "read_report", read):
                update.save_past_injuries(conn, update.CURRENT_SEASON)
            # Nov 1 already has a report near 5 PM; the morning slot and both of Nov 2's are asked for
            self.assertEqual(asked, [("2026-11-01", "11:00"), ("2026-11-02", "11:00"), ("2026-11-02", "17:00")])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM injuries").fetchone()[0], 2)


class KeepTracking(unittest.TestCase):
    """#157: collecting an old season must not pull tracking or who guarded whom (kept this season and last only)."""

    def test_only_this_season_and_last(self):
        start = int(update.CURRENT_SEASON[:4])
        season = lambda y: f"{y}-{str(y + 1)[2:]}"  # noqa: E731
        self.assertTrue(update.keeps_tracking(season(start)))
        self.assertTrue(update.keeps_tracking(season(start - 1)))
        self.assertFalse(update.keeps_tracking(season(start - 2)))
        self.assertFalse(update.keeps_tracking("2021-22"))


if __name__ == "__main__":
    unittest.main(buffer=True)  # hides the steps' own printing unless a check fails
