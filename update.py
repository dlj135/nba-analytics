"""
update.py - the collector.

Pulls data from NBA.com and saves it into data/nba.db.
Safe to run as often as you like: it only adds what's new.

Run it:
    python update.py                       # current season, everything
    python update.py --season 2025-26      # backfill a past season (one time, ~20+ min)
    python update.py --season 2024-25 --skip-pbp   # past season without play-by-play (fast)

What it collects (per season):
  team_games    every team's box score line for every regular-season game
  shots         every field goal attempt for all 30 teams (made or missed, with court x/y)
  play_by_play  every event of every game (one request per game, only new games)
  play_types    Synergy play types: every team's offense + defense, every player's offense
  matchups      who guarded whom, for every defender in the league
  player_games  every player's box score line for every game (one request per season)
  schedule      the whole season's schedule, played and upcoming (one request per season)
  players       everyone who ever played in the NBA: first season, draft pick, size (one request)
  draft         every draft pick since 1947 (one request)
  career_totals  regular season career totals for everyone who ever played (one request)
  season_totals  every player's totals per season since 1996-97 (older seasons once, then one request)
  player_roles  games started, plus minutes in the NBA Cup final (two requests per season)
  tracking      camera-tracking stats per player per game: passes, touches, time on the ball, drives
                (three requests per game day, only new days)
  game_matchups  who guarded whom in every game, and how the scorer did (one request per game, only new games;
                skipped with --skip-pbp)

Current season only, on top of that:
  injuries      the league's newest official injury report (one PDF per run)
  projections_log  each run's player projections for upcoming games (to grade later)
  predictions_log  each run's game picks for the next 2 days (to grade later)
  season_log       each run's season outlook (projected wins, playoff odds) per team
  api_usage        Odds API credits left after each pull
  lines         sportsbook lines + player points props from The Odds API, only if you've
                put a free key in .env (see odds.py). About 11 of 500 free credits a day.
  transactions  every trade, signing and waiver since July 2015, from NBA.com (one request)
  prospects     the next draft class, ranked, from Ultimate Big Board (one request, at most every 3 days)
  prospect_stats  their college numbers, only if you've put a free CollegeBasketballData key in .env
                (one of 1,000 free requests a month per run, see prospects.py)
  contracts     player salaries from Basketball-Reference (30 requests, at most once a week)

play_types, matchups and schedule are season snapshots, so each run swaps out that
season's rows for fresh ones instead of adding to them.

Best time to run: the morning after games, so nothing is still in progress.
"""

import argparse
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pandas as pd
from filelock import FileLock, Timeout
from nba_api.stats.endpoints import (
    boxscoretraditionalv3,
    drafthistory,
    leaguedashplayerstats,
    leaguedashptstats,
    leaguegamefinder,
    leaguegamelog,
    leagueleaders,
    leagueseasonmatchups,
    playbyplayv3,
    playerindex,
    scheduleleaguev2,
    shotchartdetail,
    synergyplaytypes,
)
from nba_api.stats.library.http import NBAStatsHTTP
from nba_api.stats.static import teams

CURRENT_SEASON = "2026-27"

PLAY_TYPES = [
    "Transition",
    "Isolation",
    "PRBallHandler",
    "PRRollman",
    "Postup",
    "Spotup",
    "Handoff",
    "Cut",
    "OffScreen",
    "OffRebound",
    "Misc",
]

FIRST_TOTALS = 1996  # season totals start here (1996-97)
TOTALS = [
    "SEASON_ID",
    "PLAYER_ID",
    "PLAYER_NAME",
    "TEAM_ABBREVIATION",
    "AGE",
    "GP",
    "MIN",
    "FGM",
    "FGA",
    "FG3M",
    "FG3A",
]
TOTALS += ["FTM", "FTA", "OREB", "DREB", "REB", "AST", "STL", "BLK", "TOV", "PF", "PTS"]

PROJECT_DIR = Path(__file__).parent
DB_PATH = PROJECT_DIR / "data" / "nba.db"
STAMP = PROJECT_DIR / "data" / "last_update.txt"  # when the last update finished
ALL_TEAMS = sorted(teams.get_teams(), key=lambda t: t["abbreviation"])


def season_id(season):
    """'2026-27' -> '22026' (how NBA.com labels a regular season)."""
    return "2" + season[:4]


def game_prefix(season):
    """'2026-27' -> '00226' (every regular-season game ID that season starts with this)."""
    return "002" + season[2:4]


# ---------- Fetching from NBA.com ----------


def fetch_team_games(season):
    """One request = every team's box score line for every FINISHED game that season."""
    df = leaguegamefinder.LeagueGameFinder(
        player_or_team_abbreviation="T",
        season_nullable=season,
        season_type_nullable="Regular Season",
        league_id_nullable="00",  # 00 = NBA
    ).get_data_frames()[0]
    # NBA.com lists games while they're still being played (no W/L yet, partial stats).
    # Saving those would freeze a half-finished box score forever, so skip them.
    return df[df["WL"].notna()]


def fetch_shots(team_id, season):
    """Every shot one team took that season. player_id=0 means all players."""
    return shotchartdetail.ShotChartDetail(
        team_id=team_id,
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


def fetch_player_games(season):
    """One request = every player's box score line for every FINISHED game that season."""
    df = leaguegamelog.LeagueGameLog(
        player_or_team_abbreviation="P",
        season=season,
        season_type_all_star="Regular Season",
    ).get_data_frames()[0]
    return df[df["WL"].notna()]  # skip games still in progress (see fetch_team_games)


def fetch_schedule(season):
    """The full season schedule: finished games and upcoming ones."""
    df = scheduleleaguev2.ScheduleLeagueV2(season=season).get_data_frames()[0]
    df["SEASON_ID"] = season_id(season)
    return df


def fetch_players():
    """Everyone who ever played in the NBA: first and last season, draft pick, size, college. One request."""
    return playerindex.PlayerIndex(season=CURRENT_SEASON, historical_nullable="1").get_data_frames()[0]


def fetch_draft():
    """Every NBA draft pick since 1947. One request."""
    return drafthistory.DraftHistory(league_id="00").get_data_frames()[0]


def fetch_careers():
    """
    Career totals for everyone who ever played (regular season, this season included). One request.
    nba_api calls this one deprecated. It still works, and nothing else gives whole careers without asking player by player.
    """
    df = leagueleaders.LeagueLeaders(
        season="All Time", per_mode48="Totals", season_type_all_star="Regular Season"
    ).get_data_frames()[0]
    return df[[c for c in df.columns if not c.endswith("_RANK")]]


def fetch_season_totals(season):
    """Every player's totals for one regular season. NBA.com has these back to 1996-97."""
    df = leaguedashplayerstats.LeagueDashPlayerStats(season=season, per_mode_detailed="Totals").get_data_frames()[0]
    df["SEASON_ID"] = season_id(season)
    return df[TOTALS]


def fetch_roles(season, cup_final=None):
    """
    Games started, per player. cup_final = the NBA Cup final's game ID: its stats don't count, but the
    game does toward the 65-game awards rule, so the minutes played in it are kept too.
    """
    df = leaguedashplayerstats.LeagueDashPlayerStats(
        season=season, starter_bench_nullable="Starters", per_mode_detailed="Totals"
    ).get_data_frames()[0]
    df = df[["PLAYER_ID", "PLAYER_NAME", "GP"]].rename(columns={"GP": "STARTS"})
    cup = pd.DataFrame(columns=["PLAYER_ID", "CUP_FINAL_MIN"])
    if cup_final:
        time.sleep(0.8)
        box = boxscoretraditionalv3.BoxScoreTraditionalV3(game_id=cup_final).get_data_frames()[0]
        played = box[box["minutes"].astype(str).str.contains(":")]
        cup = pd.DataFrame(
            {
                "PLAYER_ID": played["personId"],
                "PLAYER_NAME": played["firstName"] + " " + played["familyName"],
                "CUP_FINAL_MIN": played["minutes"].str.split(":").str[0].astype(int),
            }
        )
    both = df.merge(cup.drop(columns="PLAYER_NAME", errors="ignore"), on="PLAYER_ID", how="left")
    if len(cup):  # bench players in the final who never started a game
        both = pd.concat([both, cup[~cup["PLAYER_ID"].isin(df["PLAYER_ID"])].assign(STARTS=0)], ignore_index=True)
    both["SEASON_ID"] = season_id(season)
    return both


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
    out = pd.concat(frames, ignore_index=True)
    out["SEASON_ID"] = season_id(season)
    return out


TRACKING = ("Passing", "Possessions", "Drives")  # NBA.com's camera-tracking measures: one request each per game day
TRACKING_GIVE_UP = 7  # days: after this, save a day even if a game is missing (its cameras may have failed)


def fetch_tracking(season, day):
    """
    Camera-tracking stats for every player who played on one day ('2026-12-18'): passes, touches, drives.
    One day at a time, so each row is one game and a model can use only the games before the one it predicts.
    """
    when = pd.Timestamp(day).strftime("%m/%d/%Y")
    out = None
    for measure in TRACKING:
        time.sleep(0.6)
        df = leaguedashptstats.LeagueDashPtStats(
            season=season,
            pt_measure_type=measure,
            player_or_team="Player",
            per_mode_simple="Totals",
            date_from_nullable=when,
            date_to_nullable=when,
        ).get_data_frames()[0]
        # keep the counts: shares and per-touch rates can be worked out from them, and names, MIN and points are in
        # player_games already
        drop = {"PLAYER_NAME", "TEAM_ABBREVIATION", "GP", "W", "L", "MIN", "POINTS"}
        df = df[[c for c in df.columns if c not in drop and "_PCT" not in c and not c.startswith(("AVG_", "PTS_PER_"))]]
        out = df if out is None else out.merge(df, on=["PLAYER_ID", "TEAM_ID"], how="outer")
    return out.assign(GAME_DATE=day)


def tracking_days_missing(conn, season):
    """Game days this season, before today, with no tracking saved yet."""
    days = [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT GAME_DATE FROM player_games WHERE SEASON_ID = ? AND WL IS NOT NULL AND GAME_DATE < ?",
            (season_id(season), datetime.now().strftime("%Y-%m-%d")),  # today's games may still be going
        )
    ]
    try:
        have = {r[0] for r in conn.execute("SELECT DISTINCT GAME_DATE FROM tracking")}
    except sqlite3.OperationalError:  # table doesn't exist yet
        have = set()
    return sorted(d for d in days if d not in have)


def keeps_tracking(season):
    """Tracking and who guarded whom are kept for this season and last only (owner's rule): older seasons skip them."""
    start = int(CURRENT_SEASON[:4])
    return int(season[:4]) >= start - 1


def save_tracking(conn, season):
    """One game day at a time. A day is saved only once every game that day has tracking (or after a week)."""
    days = tracking_days_missing(conn, season)
    print(
        f"[tracking] {len(days)} game days need tracking stats (about {len(days) * len(TRACKING) * 1.2 / 60:.0f} min)"
    )
    box = pd.read_sql(
        "SELECT GAME_ID, GAME_DATE, PLAYER_ID, TEAM_ID FROM player_games WHERE SEASON_ID = ? AND WL IS NOT NULL",
        conn,
        params=(season_id(season),),
    )
    total, today = 0, pd.Timestamp.now().normalize()
    for day in days:
        try:
            df = fetch_tracking(season, day)
        except Exception as e:  # one flaky day shouldn't stop the rest
            print(f"[tracking] {day} failed ({type(e).__name__}), will retry next run")
            continue
        played = box[box["GAME_DATE"] == day]
        # tracking lists traded players under their team today, even for old games: take the team from the box
        # score, and match on player + day alone (one game a day each), which also adds GAME_ID
        df = df.drop(columns="TEAM_ID").merge(played, on=["GAME_DATE", "PLAYER_ID"])
        have, want = df["GAME_ID"].nunique(), played["GAME_ID"].nunique()
        if have < want and (today - pd.Timestamp(day)).days <= TRACKING_GIVE_UP:
            print(f"[tracking] {day}: {have} of {want} games have tracking so far, will retry next run")
            continue
        total += append_new(conn, df, "tracking", ["GAME_ID", "PLAYER_ID"])
        conn.commit()
    log_run(conn, "tracking", total, season)
    print(f"[tracking] {total} player-games added")


def fetch_game_matchups(game_id):
    """
    Who guarded whom in one game: one row per scorer and defender, with the scorer's numbers against him.
    Read from the raw reply: nba_api's own parser crashes on games not published yet, and its labels mix up which side is
    which. The outer player is the offense (checked: their matchup points add up to their box score points).
    """
    reply = NBAStatsHTTP().send_api_request(
        endpoint="boxscorematchupsv3",
        parameters={"GameID": game_id, "LeagueID": "00", "endPeriod": 0, "endRange": 0, "rangeType": 0}
        | {"startPeriod": 0, "startRange": 0},
    )
    game = next(v for k, v in reply.get_dict().items() if k != "meta")
    rows = []
    for side, other in (("homeTeam", "awayTeam"), ("awayTeam", "homeTeam")):
        for p in game[side]["players"]:
            for m in p["matchups"]:
                stats = {k: v for k, v in m["statistics"].items() if k != "matchupMinutes" and "ercentage" not in k}
                rows.append(
                    {
                        "GAME_ID": game_id,
                        "OFF_PLAYER_ID": p["personId"],
                        "OFF_TEAM_ID": game[side]["teamId"],
                        "DEF_PLAYER_ID": m["personId"],
                        "DEF_TEAM_ID": game[other]["teamId"],
                        **stats,  # matchupMinutesSort is seconds; percentages left out (work them out from the counts)
                    }
                )
    return pd.DataFrame(rows)


MATCHUP_MIN_POSS = 300  # a full game is ~940 guarded possessions; NBA.com sometimes sends a stub of a few (#145)


def matchups_complete(df):
    """True if a game's matchups look whole: both teams named and enough possessions. Stubs name one team as 0."""
    return (
        df["DEF_TEAM_ID"].nunique() == 2
        and 0 not in set(df["DEF_TEAM_ID"])
        and (df["partialPossessions"].sum() >= MATCHUP_MIN_POSS)
    )


def drop_incomplete_matchups(conn):
    """Remove games saved from stub replies before the check above existed, so they're tried again. Returns how many."""
    try:
        saved = pd.read_sql("SELECT GAME_ID, DEF_TEAM_ID, partialPossessions FROM game_matchups", conn)
    except Exception:  # table doesn't exist yet
        return 0
    bad = [g for g, df in saved.groupby("GAME_ID") if not matchups_complete(df)]
    with conn:  # all or nothing
        conn.executemany("DELETE FROM game_matchups WHERE GAME_ID = ?", [(g,) for g in bad])
    return len(bad)


def save_game_matchups(conn, season):
    """Every finished game without whole matchups yet. A game NBA.com hasn't published returns nothing, and a few
    old games only ever return a stub (#145): neither is saved, both are tried again next run (one request each)."""
    dropped = drop_incomplete_matchups(conn)
    if dropped:
        print(f"[game_matchups] removed {dropped} games saved from stub replies; trying them again")
    games = pd.read_sql(
        "SELECT DISTINCT GAME_ID, GAME_DATE FROM team_games WHERE SEASON_ID = ? AND WL IS NOT NULL",
        conn,
        params=(season_id(season),),
    )
    try:
        have = {r[0] for r in conn.execute("SELECT DISTINCT GAME_ID FROM game_matchups")}
    except sqlite3.OperationalError:  # table doesn't exist yet
        have = set()
    missing = games[~games["GAME_ID"].isin(have)].sort_values("GAME_ID")
    print(f"[game_matchups] {len(missing)} games need matchups (about {len(missing) * 1.2 / 60:.0f} min)")
    total, waiting = 0, 0
    for i, (game_id, day) in enumerate(missing.itertuples(index=False), start=1):
        time.sleep(0.6)
        try:
            df = fetch_game_matchups(game_id)
        except Exception as e:  # one flaky game shouldn't stop the rest
            print(f"[game_matchups] {game_id} failed ({type(e).__name__}), will retry next run")
            continue
        if df.empty or not matchups_complete(df):
            waiting += 1  # not published yet (2+ days after the game, #119), or a stub NBA.com never filled in
            continue
        total += append_new(
            conn, df.assign(GAME_DATE=day), "game_matchups", ["GAME_ID", "OFF_PLAYER_ID", "DEF_PLAYER_ID"]
        )
        conn.commit()
        if i % 100 == 0:
            print(f"[game_matchups] {i}/{len(missing)} games done")
    log_run(conn, "game_matchups", total, season)
    print(f"[game_matchups] {total} rows added; {waiting} games not published or incomplete, will retry next run")


def save_past_injuries(conn, season, days_back=None):
    """
    The league's injury reports for past game days of `season` (#156): one late morning, one at 5 PM ET, so a
    backtest can use what was known before each game. Only days without a saved report near that time are asked
    for. days_back: only the last N days (the daily run uses 7; a backfill leaves it None for the whole season).
    """
    import injuries

    days = pd.read_sql(
        "SELECT DISTINCT GAME_DATE FROM team_games WHERE SEASON_ID = ? AND WL IS NOT NULL",
        conn,
        params=(season_id(season),),
    )["GAME_DATE"].str[:10]
    today = pd.Timestamp.now().normalize()
    days = sorted(d for d in days if pd.Timestamp(d) < today)
    if days_back:
        days = [d for d in days if pd.Timestamp(d) >= today - pd.Timedelta(days=days_back)]
    try:
        saved = pd.to_datetime(pd.read_sql("SELECT DISTINCT report_time FROM injuries", conn)["report_time"])
    except Exception:  # table doesn't exist yet
        saved = pd.Series(dtype="datetime64[ns]")
    wanted = [
        (d, t)
        for d in days
        for t in injuries.PAST_TARGETS
        if not ((saved - pd.Timestamp(f"{d} {t}")).abs() <= pd.Timedelta(minutes=75)).any()
    ]
    print(f"[past_injuries] {len(wanted)} reports to look for ({len(days)} game days)")
    added, missing = 0, 0
    for i, (day, target) in enumerate(wanted, start=1):
        url = injuries.report_url_near(day, target)
        if url is None:
            missing += 1
            continue
        try:
            df = injuries.read_report(url)
        except Exception as e:  # one unreadable PDF shouldn't stop the rest
            print(f"[past_injuries] {url} couldn't be read ({type(e).__name__})")
            continue
        if len(df):
            added += append_new(conn, df, "injuries", ["report_time", "player", "game_date"])
            conn.commit()
        if i % 25 == 0:
            print(f"[past_injuries] {i}/{len(wanted)} looked for, {added} rows added")
    log_run(conn, "past_injuries", added, season)
    print(f"[past_injuries] {added} rows added; {missing} reports not found")


def fetch_matchups(season):
    """Who guarded whom, league-wide: one request per defending team."""
    frames = []
    for t in ALL_TEAMS:
        time.sleep(0.6)
        df = leagueseasonmatchups.LeagueSeasonMatchups(season=season, def_team_id_nullable=t["id"]).get_data_frames()[0]
        df["DEF_TEAM"] = t["abbreviation"]
        frames.append(df)
        print(f"[matchups] {t['abbreviation']}: {len(df)} rows")
    out = pd.concat(frames, ignore_index=True)
    out["SEASON_ID"] = season_id(season)
    return out


# ---------- Saving to the database ----------


def _write(conn, df, table):
    """Append rows. If NBA.com added a column we've never seen, widen the table first."""
    have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    for col in df.columns:
        if have and col not in have:
            conn.execute(f'ALTER TABLE {table} ADD COLUMN "{col}"')
    df.to_sql(table, conn, if_exists="append", index=False)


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
        _write(conn, new, table)
    return len(new)


def replace_season(conn, df, table, season):
    """For season-total data: delete this season's old rows, save the fresh ones."""
    df = df.assign(PULLED_AT=datetime.now().isoformat(timespec="seconds"))
    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    old_layout = cols and ("SEASON_ID" not in cols or (table == "matchups" and "DEF_TEAM" not in cols))
    with conn:  # both or neither: if the write fails, the delete is undone and the old rows stay
        if old_layout:  # made by an older version of this script: start over
            conn.execute(f"DELETE FROM {table}")  # not DROP: pandas saves right after remaking a table, so no undo
        elif cols:
            conn.execute(f"DELETE FROM {table} WHERE SEASON_ID = ?", (season_id(season),))
        _write(conn, df, table)
    return len(df)


def replace_all(conn, df, table):
    """For lists that come back whole every time: swap the old rows for the new ones. Returns how many."""
    if df.empty:
        return 0  # an empty reply isn't news: keep what we have
    with conn:  # both or neither, like replace_season()
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone():
            conn.execute(f"DELETE FROM {table}")
        _write(conn, df, table)
    return len(df)


def repair_unfinished(conn):
    """
    Older versions saved games that were still in progress (no W/L, partial stats), and the
    "only add what's new" rule meant they'd never get finished. Delete those games everywhere
    so this run picks them up again, complete.
    """
    try:
        bad = [r[0] for r in conn.execute("SELECT DISTINCT GAME_ID FROM team_games WHERE WL IS NULL")]
    except sqlite3.OperationalError:
        return 0
    if not bad:
        return 0
    marks = ",".join("?" * len(bad))
    for table, col in [
        ("team_games", "GAME_ID"),
        ("player_games", "GAME_ID"),
        ("play_by_play", "gameId"),
        ("shots", "GAME_ID"),
    ]:
        try:
            conn.execute(f"DELETE FROM {table} WHERE {col} IN ({marks})", bad)
        except sqlite3.OperationalError:
            pass  # table doesn't exist yet
    conn.commit()
    return len(bad)


def games_missing_pbp(conn, season):
    """Game IDs from this season that don't have play-by-play saved yet."""
    all_games = [
        r[0] for r in conn.execute("SELECT DISTINCT GAME_ID FROM team_games WHERE SEASON_ID = ?", (season_id(season),))
    ]
    try:
        have = {r[0] for r in conn.execute("SELECT DISTINCT gameId FROM play_by_play")}
    except sqlite3.OperationalError:  # table doesn't exist yet
        have = set()
    return sorted(g for g in all_games if g not in have)


def add_indexes(conn):
    """Indexes = a book's index for the database. Makes 'find this team's shots' instant."""
    for sql in [
        "CREATE INDEX IF NOT EXISTS idx_games_team ON team_games (TEAM_ABBREVIATION, SEASON_ID)",
        "CREATE INDEX IF NOT EXISTS idx_games_game ON team_games (GAME_ID)",
        "CREATE INDEX IF NOT EXISTS idx_shots_game ON shots (GAME_ID)",
        "CREATE INDEX IF NOT EXISTS idx_shots_team ON shots (TEAM_ID, GAME_ID)",
        "CREATE INDEX IF NOT EXISTS idx_shots_player ON shots (PLAYER_ID)",
        "CREATE INDEX IF NOT EXISTS idx_pbp_game ON play_by_play (gameId)",
        "CREATE INDEX IF NOT EXISTS idx_matchups_off ON matchups (OFF_PLAYER_ID)",
        "CREATE INDEX IF NOT EXISTS idx_matchups_def ON matchups (DEF_TEAM, SEASON_ID)",
        "CREATE INDEX IF NOT EXISTS idx_pgames_player ON player_games (PLAYER_ID, SEASON_ID)",
        "CREATE INDEX IF NOT EXISTS idx_pgames_game ON player_games (GAME_ID)",
        "CREATE INDEX IF NOT EXISTS idx_tracking_player ON tracking (PLAYER_ID, GAME_DATE)",
        "CREATE INDEX IF NOT EXISTS idx_gmatch_off ON game_matchups (OFF_PLAYER_ID, GAME_DATE)",
        "CREATE INDEX IF NOT EXISTS idx_gmatch_def ON game_matchups (DEF_PLAYER_ID, GAME_DATE)",
        "CREATE INDEX IF NOT EXISTS idx_gmatch_game ON game_matchups (GAME_ID)",
    ]:
        try:
            conn.execute(sql)
        except sqlite3.OperationalError:
            pass  # that table doesn't exist yet
    conn.commit()


def log_run(conn, table, rows_added, season):
    conn.execute("CREATE TABLE IF NOT EXISTS update_log (ran_at TEXT, season TEXT, rows_added INTEGER, source TEXT)")
    cols = [row[1] for row in conn.execute("PRAGMA table_info(update_log)")]
    if "source" not in cols:  # older versions of this script made the log without it
        conn.execute("ALTER TABLE update_log ADD COLUMN source TEXT")
    conn.execute(
        "INSERT INTO update_log (ran_at, season, rows_added, source) VALUES (?, ?, ?, ?)",
        (datetime.now().isoformat(timespec="seconds"), season, rows_added, table),
    )
    conn.commit()


def step(name, func):
    """Run one collection step. If NBA.com hiccups, say so and keep going."""
    try:
        func()
    except Exception as e:
        print(f"[{name}] FAILED ({type(e).__name__}: {e}). Skipping, will try again next run.")


# ---------- The run ----------


def main(season=CURRENT_SEASON, skip_pbp=False, past_injuries=False):
    """One full update. Returns False (and does nothing) if another update is already running."""
    DB_PATH.parent.mkdir(exist_ok=True)
    # two programs writing nba.db at once can damage it: the daily run, the app's button and
    # a run by hand all go through this lock. Windows lets go of it if the program dies.
    lock = FileLock(DB_PATH.parent / "update.lock")
    try:
        lock.acquire(timeout=0)
    except Timeout:
        print("Another update is already running. Try again when it's done.")
        return False
    try:
        if past_injuries:  # only the injury report backfill (#156), nothing else for that season
            with closing(sqlite3.connect(DB_PATH)) as conn:
                save_past_injuries(conn, season)
            return True
        collect(season, skip_pbp)
        STAMP.write_text(datetime.now().isoformat(timespec="seconds"))  # tells an open app to reload
    finally:
        lock.release()
    return True


def collect(season, skip_pbp):
    conn = sqlite3.connect(DB_PATH)
    start = time.time()
    print(f"=== Collecting {season} ===")
    fixed = repair_unfinished(conn)
    if fixed:
        print(f"[repair] {fixed} games were saved while still in progress; removed so they come back complete")
    try:

        def games():
            added = append_new(conn, fetch_team_games(season), "team_games", ["GAME_ID", "TEAM_ID"])
            log_run(conn, "team_games", added, season)
            print(f"[games] {added} new rows")

        def shots():
            total = 0
            for i, t in enumerate(ALL_TEAMS, start=1):
                time.sleep(0.8)  # be polite to NBA.com between requests
                try:
                    added = append_new(conn, fetch_shots(t["id"], season), "shots", ["GAME_ID", "GAME_EVENT_ID"])
                except Exception as e:
                    print(f"[shots] {t['abbreviation']} failed ({type(e).__name__}), will retry next run")
                    continue
                conn.commit()
                total += added
                print(f"[shots] {i}/30 {t['abbreviation']}: {added} new")
            log_run(conn, "shots", total, season)

        def pbp():
            missing = games_missing_pbp(conn, season)
            print(f"[pbp] {len(missing)} games need play-by-play (about {len(missing) * 1.2 / 60:.0f} min)")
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
                if i % 25 == 0 or i == len(missing):
                    print(f"[pbp] {i}/{len(missing)} games done")
            log_run(conn, "play_by_play", total, season)

        def play_types():
            print("[play_types] 33 requests, about 30 seconds...")
            n = replace_season(conn, fetch_play_types(season), "play_types", season)
            log_run(conn, "play_types", n, season)
            print(f"[play_types] {n} rows")

        def matchups():
            print("[matchups] 30 requests, about 30 seconds...")
            n = replace_season(conn, fetch_matchups(season), "matchups", season)
            log_run(conn, "matchups", n, season)
            print(f"[matchups] {n} rows")

        def player_games():
            added = append_new(conn, fetch_player_games(season), "player_games", ["GAME_ID", "PLAYER_ID"])
            log_run(conn, "player_games", added, season)
            print(f"[player_games] {added} new box score lines")

        def schedule():
            n = replace_season(conn, fetch_schedule(season), "schedule", season)
            log_run(conn, "schedule", n, season)
            print(f"[schedule] {n} games on the schedule")

        def roles():
            def saved(sql, *params):
                try:
                    return [r[0] for r in conn.execute(sql, params)]
                except sqlite3.OperationalError:  # no such table yet
                    return []

            people = fetch_players()
            replace_all(conn, people, "players")
            # this season, plus any older one in the database that doesn't have them yet
            have = set(saved("SELECT DISTINCT SEASON_ID FROM player_roles"))
            older = [s for s in saved("SELECT DISTINCT SEASON_ID FROM player_games") if s not in have]
            for sid in sorted({season_id(season), *older}):
                s = f"{sid[1:]}-{int(sid[3:]) + 1:02d}"
                final = saved(
                    "SELECT gameId FROM schedule WHERE SEASON_ID = ? AND gameId LIKE '006%' AND gameStatus = 3", sid
                )
                time.sleep(0.8)
                n = replace_season(conn, fetch_roles(s, final[0] if final else None), "player_roles", s)
                log_run(conn, "player_roles", n, s)
                print(f"[roles] {s}: {n} players with a start")
            print(f"[players] {len(people)} players, past and present")

        def draft():
            n = replace_all(conn, fetch_draft(), "draft")
            log_run(conn, "draft", n, season)
            print(f"[draft] {n} picks since 1947")

        def careers():
            time.sleep(0.8)
            n = replace_all(conn, fetch_careers(), "career_totals")
            log_run(conn, "career_totals", n, season)
            print(f"[careers] {n} players' career totals")

        def season_totals():
            """This season, plus any older one that isn't saved yet (about a minute, the first time only)."""
            try:
                have = {r[0] for r in conn.execute("SELECT DISTINCT SEASON_ID FROM season_totals")}
            except sqlite3.OperationalError:  # no such table yet
                have = set()
            every = [f"{y}-{str(y + 1)[2:]}" for y in range(FIRST_TOTALS, int(CURRENT_SEASON[:4]) + 1)]
            for s in [s for s in every if s == season or season_id(s) not in have]:
                time.sleep(0.8)
                n = replace_season(conn, fetch_season_totals(s), "season_totals", s)
                log_run(conn, "season_totals", n, s)
                print(f"[season_totals] {s}: {n} players")

        step("games", games)
        step("player_games", player_games)
        step("schedule", schedule)
        step("roles", roles)
        step("draft", draft)
        step("careers", careers)
        step("season_totals", season_totals)
        step("shots", shots)
        if not skip_pbp:
            step("pbp", pbp)
        step("play_types", play_types)
        step("matchups", matchups)
        if keeps_tracking(season):  # owner's rule: tracking and who guarded whom for this season and last only
            step("tracking", lambda: save_tracking(conn, season))
            if not skip_pbp:  # one request per game, like play-by-play
                step("game_matchups", lambda: save_game_matchups(conn, season))
        add_indexes(conn)

        def win_probability():
            import winprob

            print("[winprob] Retraining the win probability model...")
            winprob.train_and_save(verbose=False)
            print("[winprob] Done")

        step("winprob", win_probability)

        if season == CURRENT_SEASON:

            def injury_report():
                import injuries

                df, url = injuries.fetch_report(season)
                if df.empty:
                    print("[injuries] no report found (off day, or the league hasn't posted one yet)")
                    return
                added = append_new(conn, df, "injuries", ["report_time", "player", "game_date"])
                log_run(conn, "injuries", added, season)
                print(f"[injuries] {len(df)} players on the {df['report_time'].iloc[0]} report ({added} new rows)")

            def lines():
                import odds

                key = odds.api_key()
                if not key:
                    print("[lines] skipped: no ODDS_API_KEY in .env (optional, see odds.py)")
                    return
                try:  # don't spend credits twice in a row (e.g. the app's refresh button)
                    last = conn.execute("SELECT MAX(pulled_at) FROM lines").fetchone()[0]
                except sqlite3.OperationalError:
                    last = None
                if last and pd.Timestamp.now(tz="UTC") - pd.Timestamp(last) < pd.Timedelta(hours=3):
                    print(f"[lines] skipped: already pulled at {last} (saves credits; runs again after 3 hours)")
                    return
                df, left = odds.fetch_lines(key)
                if left is not None:  # credit tracker: one row per pull
                    _write(
                        conn,
                        pd.DataFrame(
                            [{"checked_at": datetime.now().isoformat(timespec="seconds"), "credits_left": left}]
                        ),
                        "api_usage",
                    )
                    conn.commit()
                if df.empty:
                    print("[lines] no games on the board")
                    return
                added = append_new(
                    conn, df, "lines", ["pulled_at", "event_id", "bookmaker", "market", "name", "player"]
                )
                log_run(conn, "lines", added, season)
                print(f"[lines] {added} prices saved, {left} credits left this month")

            def props_model():
                import projections

                pg = pd.read_sql("SELECT * FROM player_games WHERE WL IS NOT NULL", conn)
                tg = pd.read_sql("SELECT * FROM team_games WHERE WL IS NOT NULL", conn)
                projections.train(pg, tg)
                # save today's projections, so they can be graded against lines and results later
                sched = pd.read_sql("SELECT * FROM schedule WHERE SEASON_ID = ?", conn, params=(season_id(season),))
                try:
                    inj = pd.read_sql(
                        "SELECT * FROM injuries WHERE report_time = (SELECT MAX(report_time) FROM injuries)", conn
                    )
                except Exception:
                    inj = None
                import predict

                margins = predict.upcoming_margins(tg, pg, sched, season_id(season), inj)  # for the blowout cut
                up = projections.upcoming(pg, tg, projections.next_games(sched), inj, margins=margins)
                if len(up):
                    keep = [
                        "GAME_ID",
                        "DATE",
                        "PLAYER_ID",
                        "PLAYER_NAME",
                        "TEAM_ABBREVIATION",
                        "OPP",
                        "PROJ_MIN",
                        "STATUS",
                    ] + [f"PROJ_{s}" for s in projections.STATS]
                    snap = up[keep].assign(
                        DATE=up["DATE"].astype(str),
                        made_at=datetime.now().isoformat(timespec="seconds"),
                        model=projections.MODEL_VERSION,
                    )
                    _write(conn, snap, "projections_log")
                    conn.commit()
                print(f"[props] Model refreshed, {len(up)} player projections saved for upcoming games")

            def salaries():
                import contracts

                try:
                    last = conn.execute("SELECT MAX(PULLED_AT) FROM contracts").fetchone()[0]
                except sqlite3.OperationalError:  # no such table yet
                    last = None
                if last and pd.Timestamp.now() - pd.Timestamp(last) < pd.Timedelta(days=7):
                    print(f"[contracts] skipped: already pulled at {last} (once a week is plenty)")
                    return
                print("[contracts] 30 requests, about 2 minutes...")
                df = contracts.match(contracts.collect(), pd.read_sql("SELECT * FROM players", conn))
                df["PULLED_AT"] = datetime.now().isoformat(timespec="seconds")
                # the pages list this season and later: swap those out, keep the seasons already over
                with conn:  # both or neither: if the write fails, the delete is undone and the old rows stay
                    if last:
                        conn.execute("DELETE FROM contracts WHERE SEASON_ID >= ?", (df["SEASON_ID"].min(),))
                    _write(conn, df, "contracts")
                log_run(conn, "contracts", len(df), season)
                lost = df[df["PLAYER_ID"].isna()]["BREF_ID"].nunique()
                print(f"[contracts] {df['BREF_ID'].nunique()} players saved, {lost} not matched to an NBA.com player")

            def draft_board():
                import prospects

                try:
                    last = conn.execute("SELECT MAX(PULLED_AT) FROM prospects").fetchone()[0]
                except sqlite3.OperationalError:  # no such table yet
                    last = None
                if last and pd.Timestamp.now() - pd.Timestamp(last) < pd.Timedelta(days=3):
                    print(f"[prospects] skipped: already pulled at {last} (every 3 days is plenty)")
                    return
                df = prospects.fetch(int(season[:4]) + 1)
                added = append_new(conn, df, "prospects", ["DRAFT_YEAR", "BOARD_DATE", "RANK"])
                log_run(conn, "prospects", added, season)
                print(f"[prospects] {len(df)} on the {df['BOARD_DATE'].iloc[0][:10]} board ({added} new rows)")

            def transactions():
                import moves

                n = replace_all(conn, moves.fetch(), "transactions")
                log_run(conn, "transactions", n, season)
                print(f"[transactions] {n} moves since 2015")

            step("transactions", transactions)
            step("contracts", salaries)
            step("prospects", draft_board)

            def college_stats():
                import prospects
                from odds import setting

                if not setting("CBBD_API_KEY"):
                    print("[college] skipped: no CBBD_API_KEY in .env (optional, see prospects.py)")
                    return
                try:
                    last = conn.execute("SELECT MAX(PULLED_AT) FROM prospect_stats").fetchone()[0]
                except sqlite3.OperationalError:  # no such table yet
                    last = None
                if last and pd.Timestamp.now() - pd.Timestamp(last) < pd.Timedelta(hours=12):
                    print(f"[college] skipped: already pulled at {last}")
                    return
                year = int(season[:4]) + 1
                board = pd.read_sql(
                    "SELECT * FROM prospects WHERE BOARD_DATE = (SELECT MAX(BOARD_DATE) FROM prospects WHERE DRAFT_YEAR = ?)",
                    conn,
                    params=(year,),
                )
                stats = prospects.fetch_stats(year)
                df = prospects.match(board, stats) if len(stats) else stats
                if df.empty:
                    print("[college] no stats yet")  # before the season: keep what we have
                    return
                replace_season(conn, df.assign(SEASON_ID=season_id(season)), "prospect_stats", season)
                log_run(conn, "prospect_stats", len(df), season)
                print(f"[college] stats for {len(df)} of {len(board)} prospects")

            step("college", college_stats)
            step("injuries", injury_report)
            step("past_injuries", lambda: save_past_injuries(conn, season, days_back=7))  # last week's, for backtests
            step("lines", lines)

            def self_check():
                """Freeze today's game picks and season outlook, so they can be graded later."""
                import availability
                import predict
                import season as season_sim

                pg = pd.read_sql("SELECT * FROM player_games WHERE WL IS NOT NULL", conn)
                tg = pd.read_sql("SELECT * FROM team_games WHERE WL IS NOT NULL", conn)
                sid = season_id(season)
                sched = pd.read_sql("SELECT * FROM schedule WHERE SEASON_ID = ?", conn, params=(sid,))
                try:
                    inj = pd.read_sql(
                        "SELECT * FROM injuries WHERE report_time = (SELECT MAX(report_time) FROM injuries)", conn
                    )
                except Exception:
                    inj = None
                missing = availability.team_missing(availability.past_absences(pg, tg))
                missing_next = availability.team_missing(availability.upcoming_absences(pg, tg, inj))
                wc, mc, _ = predict.train(tg, missing)
                up = predict.upcoming_rows(sched, tg, sid, missing_next)
                now = datetime.now().isoformat(timespec="seconds")
                n_picks = 0
                if len(up):
                    up = up[up["DATE"] <= up["DATE"].min() + pd.Timedelta(days=1)]  # next 2 days of games
                    try:  # auto-tuning from the live record (off until enough games are graded)
                        log = pd.read_sql("SELECT * FROM predictions_log", conn)
                    except Exception:
                        log = pd.DataFrame()
                    cal = predict.calibration_fit(predict.grade_live(log, tg))
                    picks = predict.log_rows(up, wc, mc, now, cal)
                    _write(conn, picks, "predictions_log")
                    n_picks = len(picks)
                table, _, _ = season_sim.simulate(tg, sched, sid, wc, missing=missing_next)
                snap = table.reset_index().rename(columns={"index": "TEAM"})
                _write(
                    conn,
                    snap[["TEAM", "Conf", "W", "L", "Proj W", "Playoffs", "Top 6", "Play-in", "1 seed"]].assign(
                        made_at=now, SEASON_ID=sid
                    ),
                    "season_log",
                )
                conn.commit()
                print(f"[self-check] saved {n_picks} game picks and today's season outlook")

            step("props", props_model)
            step("self-check", self_check)

            def model_versions():
                import versions

                if not versions.due():
                    return
                print("[versions] Comparing each model with the version before it (a minute or two)...")
                print(f"[versions] {len(versions.run(conn))} comparisons saved")

            step("versions", model_versions)

        print(f"\nDone in {(time.time() - start) / 60:.1f} min. Database now holds:")
        for table in [
            "team_games",
            "player_games",
            "schedule",
            "players",
            "player_roles",
            "draft",
            "career_totals",
            "season_totals",
            "shots",
            "play_by_play",
            "play_types",
            "matchups",
            "injuries",
            "lines",
            "contracts",
            "transactions",
            "prospects",
            "prospect_stats",
            "projections_log",
            "predictions_log",
            "season_log",
        ]:
            try:
                n = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except sqlite3.OperationalError:
                n = 0
            print(f"  {table:<13} {n:>9,} rows")
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Collect NBA data into data/nba.db")
    parser.add_argument("--season", default=CURRENT_SEASON, help='e.g. "2025-26". Default: current season')
    parser.add_argument("--skip-pbp", action="store_true", help="skip play-by-play (much faster, but no lineups)")
    parser.add_argument(
        "--past-injuries", action="store_true", help="only download that season's past injury reports (#156)"
    )
    args = parser.parse_args()
    main(args.season, args.skip_pbp, args.past_injuries)
