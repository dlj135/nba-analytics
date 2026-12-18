"""
update.py - the collector.

Pulls data from NBA.com and saves anything NEW into data/nba.db.
Safe to run as often as you like: rows already in the database get
skipped, so nothing is duplicated.

What it collects:
  team_games  every team's box score line for every regular-season game
  shots       every field goal attempt (made or missed, with court x/y)
              for the teams listed in SHOT_TEAMS

Run it:    python update.py
Best time: the morning after games, so nothing is still in progress.
"""
import sqlite3
import time
from datetime import datetime
from pathlib import Path

from nba_api.stats.endpoints import leaguegamefinder, shotchartdetail
from nba_api.stats.static import teams

SEASON = "2026-27"
SHOT_TEAMS = ["BOS"]  # add more abbreviations to collect their shots too

PROJECT_DIR = Path(__file__).parent
DB_PATH = PROJECT_DIR / "data" / "nba.db"


# ---------- Fetching from NBA.com ----------

def fetch_team_games(season):
    """One request = every team's box score line for every game this season."""
    return leaguegamefinder.LeagueGameFinder(
        player_or_team_abbreviation="T",
        season_nullable=season,
        season_type_nullable="Regular Season",
        league_id_nullable="00",  # 00 = NBA
    ).get_data_frames()[0]


def fetch_shots(team_abbr, season):
    """Every shot one team took this season. player_id=0 means all players."""
    team = teams.find_team_by_abbreviation(team_abbr)
    return shotchartdetail.ShotChartDetail(
        team_id=team["id"],
        player_id=0,
        season_nullable=season,
        season_type_all_star="Regular Season",
        context_measure_simple="FGA",  # FGA = all attempts. The default (PTS) skips misses.
    ).get_data_frames()[0]


# ---------- Saving to the database ----------

def append_new(conn, df, table, key_cols):
    """Add only the rows whose key isn't in the table yet. Returns how many were added."""
    try:
        cols = ", ".join(key_cols)
        seen = set(conn.execute(f"SELECT {cols} FROM {table}").fetchall())
    except sqlite3.OperationalError:  # table doesn't exist yet (first run)
        seen = set()

    keys = zip(*(df[c] for c in key_cols))
    new = df[[k not in seen for k in keys]]
    if not new.empty:
        new.to_sql(table, conn, if_exists="append", index=False)
    return len(new)


def log_run(conn, table, rows_added):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS update_log "
        "(ran_at TEXT, season TEXT, rows_added INTEGER, source TEXT)"
    )
    # older versions of this script made the log without a source column
    cols = [row[1] for row in conn.execute("PRAGMA table_info(update_log)")]
    if "source" not in cols:
        conn.execute("ALTER TABLE update_log ADD COLUMN source TEXT")
    conn.execute(
        "INSERT INTO update_log (ran_at, season, rows_added, source) VALUES (?, ?, ?, ?)",
        (datetime.now().isoformat(timespec="seconds"), SEASON, rows_added, table),
    )


# ---------- The run ----------

def main():
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    try:
        print(f"[games] Fetching {SEASON} games for all teams...")
        games = fetch_team_games(SEASON)
        added = append_new(conn, games, "team_games", ["GAME_ID", "TEAM_ID"])
        log_run(conn, "team_games", added)
        conn.commit()
        print(f"[games] {added} new rows")

        for abbr in SHOT_TEAMS:
            time.sleep(1)  # be polite to NBA.com between requests
            print(f"[shots] Fetching {abbr} shots...")
            shots = fetch_shots(abbr, SEASON)
            added = append_new(conn, shots, "shots", ["GAME_ID", "GAME_EVENT_ID"])
            log_run(conn, "shots", added)
            conn.commit()
            print(f"[shots] {abbr}: {added} new shots")

        print("\nDatabase now holds:")
        for table in ["team_games", "shots"]:
            n = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            print(f"  {table:<11} {n:>6} rows")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
