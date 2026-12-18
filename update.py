"""
update.py - the collector.

Pulls data from NBA.com and saves anything NEW into data/nba.db.
Safe to run as often as you like: rows already in the database get
skipped, so nothing is duplicated.

What it collects:
  team_games    every team's box score line for every regular-season game
  shots         every field goal attempt (made or missed, with court x/y)
                for the teams listed in SHOT_TEAMS
  play_by_play  every event of every game those teams played
                (one request per game, only for games not collected yet)

Run it:    python update.py
Best time: the morning after games, so nothing is still in progress.
"""
import sqlite3
import time
from datetime import datetime
from pathlib import Path

from nba_api.stats.endpoints import leaguegamefinder, playbyplayv3, shotchartdetail
from nba_api.stats.static import teams

SEASON = "2026-27"
SHOT_TEAMS = ["BOS"]  # teams to collect shots + play-by-play for. Add more abbreviations anytime.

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


def fetch_play_by_play(game_id):
    """Every event in one game: shots, assists, fouls, subs, timeouts..."""
    pbp = playbyplayv3.PlayByPlayV3(game_id=game_id).get_data_frames()[0]
    # keep game IDs as 10-character text ("0022600368") so they match the other tables
    pbp["gameId"] = pbp["gameId"].astype(str).str.zfill(10)
    return pbp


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


def games_missing_pbp(conn, team_abbrs):
    """Game IDs for these teams that don't have play-by-play saved yet."""
    marks = ", ".join("?" for _ in team_abbrs)
    all_games = [r[0] for r in conn.execute(
        f"SELECT DISTINCT GAME_ID FROM team_games WHERE TEAM_ABBREVIATION IN ({marks})",
        team_abbrs,
    )]
    try:
        have = {r[0] for r in conn.execute("SELECT DISTINCT gameId FROM play_by_play")}
    except sqlite3.OperationalError:  # table doesn't exist yet
        have = set()
    return sorted(g for g in all_games if g not in have)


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

        missing = games_missing_pbp(conn, SHOT_TEAMS)
        print(f"[pbp] {len(missing)} games need play-by-play")
        added_total = 0
        for i, game_id in enumerate(missing, start=1):
            time.sleep(0.6)
            try:
                pbp = fetch_play_by_play(game_id)
            except Exception as e:  # one flaky game shouldn't kill the whole run
                print(f"[pbp] {game_id} failed ({type(e).__name__}), will retry next run")
                continue
            added_total += append_new(conn, pbp, "play_by_play", ["gameId", "actionNumber"])
            conn.commit()
            print(f"[pbp] {i}/{len(missing)} {game_id}: {len(pbp)} events")
        log_run(conn, "play_by_play", added_total)
        conn.commit()

        print("\nDatabase now holds:")
        for table in ["team_games", "shots", "play_by_play"]:
            try:
                n = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except sqlite3.OperationalError:
                n = 0
            print(f"  {table:<13} {n:>7} rows")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
