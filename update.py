"""
update.py - the collector.

Pulls every regular-season game of the season (all 30 teams) from NBA.com
and saves any NEW ones into data/nba.db. Safe to run as often as you like:
games already in the database get skipped, so nothing is duplicated.

Run it:   python update.py
Best time: the morning after games, so nothing is still in progress.
"""
import sqlite3
from datetime import datetime
from pathlib import Path

from nba_api.stats.endpoints import leaguegamefinder

SEASON = "2026-27"
PROJECT_DIR = Path(__file__).parent
DB_PATH = PROJECT_DIR / "data" / "nba.db"


def fetch_games(season):
    """One request = every team's box score line for every game this season."""
    finder = leaguegamefinder.LeagueGameFinder(
        player_or_team_abbreviation="T",
        season_nullable=season,
        season_type_nullable="Regular Season",
        league_id_nullable="00",  # 00 = NBA
    )
    return finder.get_data_frames()[0]


def existing_keys(conn):
    """Which (game, team) rows do we already have? Empty set on the first run."""
    try:
        rows = conn.execute("SELECT GAME_ID, TEAM_ID FROM team_games").fetchall()
    except sqlite3.OperationalError:  # table doesn't exist yet
        return set()
    return set(rows)


def main():
    DB_PATH.parent.mkdir(exist_ok=True)

    print(f"Fetching {SEASON} regular season games from NBA.com...")
    games = fetch_games(SEASON)
    print(f"  NBA.com returned {len(games)} team-game rows")

    conn = sqlite3.connect(DB_PATH)
    try:
        seen = existing_keys(conn)
        is_new = [
            (game_id, team_id) not in seen
            for game_id, team_id in zip(games["GAME_ID"], games["TEAM_ID"])
        ]
        new = games[is_new]

        if new.empty:
            print("  Nothing new. Database is already up to date.")
        else:
            new.to_sql("team_games", conn, if_exists="append", index=False)
            print(f"  Added {len(new)} rows ({new['GAME_ID'].nunique()} games)")

        # Keep a little history of every run
        conn.execute(
            "CREATE TABLE IF NOT EXISTS update_log "
            "(ran_at TEXT, season TEXT, rows_added INTEGER)"
        )
        conn.execute(
            "INSERT INTO update_log VALUES (?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), SEASON, len(new)),
        )
        conn.commit()

        total = conn.execute("SELECT COUNT(*) FROM team_games").fetchone()[0]
    finally:
        conn.close()

    print(f"Done. {total} total rows in {DB_PATH.relative_to(PROJECT_DIR)}")


if __name__ == "__main__":
    main()
