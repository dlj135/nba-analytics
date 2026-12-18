"""
update.py - the collector.

Pulls data from NBA.com and saves it into data/nba.db.
Safe to run as often as you like.

What it collects:
  team_games    every team's box score line for every regular-season game
  shots         every field goal attempt (made or missed, with court x/y)
                for the teams in SHOT_TEAMS (all 30 by default, so we get
                league averages and opponents' shots against Boston)
  play_by_play  every event of every game played by the teams in PBP_TEAMS
  play_types    how every team scores and defends by play type (pick-and-roll,
                isolation, spot-up...) from NBA.com's Synergy data.
                Season totals, so this table is REPLACED each run, not added to.
  matchups      who guarded whom, for every matchup involving MATCHUP_TEAM.
                Also season totals, also replaced each run.

Run it:    python update.py
Best time: the morning after games, so nothing is still in progress.
"""
import sqlite3
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
from nba_api.stats.endpoints import (
    leaguegamefinder,
    leagueseasonmatchups,
    playbyplayv3,
    shotchartdetail,
    synergyplaytypes,
)
from nba_api.stats.static import teams

SEASON = "2026-27"
SHOT_TEAMS = "ALL"     # "ALL" for every team, or a list like ["BOS", "NYK"]
PBP_TEAMS = ["BOS"]    # play-by-play is one request per game, so keep this short
MATCHUP_TEAM = "BOS"

PLAY_TYPES = ["Transition", "Isolation", "PRBallHandler", "PRRollman", "Postup",
              "Spotup", "Handoff", "Cut", "OffScreen", "OffRebound", "Misc"]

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


def fetch_play_types(season):
    """Synergy play types: every team offense + defense, every player offense."""
    frames = []
    for who, grouping in [("T", "offensive"), ("T", "defensive"), ("P", "offensive")]:
        for play_type in PLAY_TYPES:
            time.sleep(0.6)
            df = synergyplaytypes.SynergyPlayTypes(
                season=season,
                player_or_team_abbreviation=who,
                play_type_nullable=play_type,
                type_grouping_nullable=grouping,
                per_mode_simple="Totals",
            ).get_data_frames()[0]
            df["LEVEL"] = "team" if who == "T" else "player"
            frames.append(df)
    return pd.concat(frames, ignore_index=True)


def fetch_matchups(team_abbr, season):
    """Season matchups: our players guarding everyone, and everyone guarding our players."""
    team_id = teams.find_team_by_abbreviation(team_abbr)["id"]
    d = leagueseasonmatchups.LeagueSeasonMatchups(season=season, def_team_id_nullable=team_id).get_data_frames()[0]
    time.sleep(0.6)
    o = leagueseasonmatchups.LeagueSeasonMatchups(season=season, off_team_id_nullable=team_id).get_data_frames()[0]
    d["SIDE"] = "defense"  # our players guarding opponents
    o["SIDE"] = "offense"  # opponents guarding our players
    return pd.concat([d, o], ignore_index=True)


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


def replace_table(conn, df, table):
    """For season-total data: throw out the old copy, save the new one."""
    df.assign(PULLED_AT=datetime.now().isoformat(timespec="seconds")).to_sql(
        table, conn, if_exists="replace", index=False
    )
    return len(df)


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
    conn.commit()


def step(name, func):
    """Run one collection step. If NBA.com hiccups, say so and keep going."""
    try:
        func()
    except Exception as e:
        print(f"[{name}] FAILED ({type(e).__name__}: {e}). Skipping, will try again next run.")


# ---------- The run ----------

def main():
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    try:
        def games():
            print(f"[games] Fetching {SEASON} games for all teams...")
            added = append_new(conn, fetch_team_games(SEASON), "team_games", ["GAME_ID", "TEAM_ID"])
            log_run(conn, "team_games", added)
            print(f"[games] {added} new rows")

        def shots():
            if SHOT_TEAMS == "ALL":
                abbrs = sorted(t["abbreviation"] for t in teams.get_teams())
            else:
                abbrs = SHOT_TEAMS
            total = 0
            for i, abbr in enumerate(abbrs, start=1):
                time.sleep(0.8)  # be polite to NBA.com between requests
                try:
                    added = append_new(conn, fetch_shots(abbr, SEASON), "shots", ["GAME_ID", "GAME_EVENT_ID"])
                except Exception as e:
                    print(f"[shots] {abbr} failed ({type(e).__name__}), will retry next run")
                    continue
                conn.commit()
                total += added
                print(f"[shots] {i}/{len(abbrs)} {abbr}: {added} new")
            log_run(conn, "shots", total)

        def pbp():
            missing = games_missing_pbp(conn, PBP_TEAMS)
            print(f"[pbp] {len(missing)} games need play-by-play")
            total = 0
            for i, game_id in enumerate(missing, start=1):
                time.sleep(0.6)
                try:
                    df = fetch_play_by_play(game_id)
                except Exception as e:  # one flaky game shouldn't kill the whole run
                    print(f"[pbp] {game_id} failed ({type(e).__name__}), will retry next run")
                    continue
                total += append_new(conn, df, "play_by_play", ["gameId", "actionNumber"])
                conn.commit()
                print(f"[pbp] {i}/{len(missing)} {game_id}: {len(df)} events")
            log_run(conn, "play_by_play", total)

        def play_types():
            print("[play_types] Fetching Synergy play types (33 requests, about 30 seconds)...")
            n = replace_table(conn, fetch_play_types(SEASON), "play_types")
            log_run(conn, "play_types", n)
            print(f"[play_types] {n} rows")

        def matchups():
            print(f"[matchups] Fetching who-guarded-whom for {MATCHUP_TEAM}...")
            n = replace_table(conn, fetch_matchups(MATCHUP_TEAM, SEASON), "matchups")
            log_run(conn, "matchups", n)
            print(f"[matchups] {n} rows")

        step("games", games)
        step("shots", shots)
        step("pbp", pbp)
        step("play_types", play_types)
        step("matchups", matchups)

        print("\nDatabase now holds:")
        for table in ["team_games", "shots", "play_by_play", "play_types", "matchups"]:
            try:
                n = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except sqlite3.OperationalError:
                n = 0
            print(f"  {table:<13} {n:>7} rows")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
