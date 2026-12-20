"""
db.py - reading from data/nba.db.

The database holds every team and (eventually) several seasons. Loading all of
it at once would get slow, so these helpers only pull what a page needs:
one team, one season, one player.

Seasons are written like "2026-27". NBA.com's IDs encode them too:
    season_id("2026-27")   -> "22026"   (SEASON_ID column)
    game_prefix("2026-27") -> "00226"   (every game ID that season starts with this)
"""

import sqlite3
from pathlib import Path

import pandas as pd

DB_PATH = Path(__file__).parent / "data" / "nba.db"


def season_id(season):
    return "2" + season[:4]


def game_prefix(season):
    return "002" + season[2:4]


def game_range(season):
    """First and last possible game ID that season. For BETWEEN: it uses the index, and LIKE '00226%' reads every row."""
    return game_prefix(season) + "00000", game_prefix(season) + "99999"


def season_from_id(sid):
    """'22026' -> '2026-27'"""
    year = int(str(sid)[1:])
    return f"{year}-{str(year + 1)[2:]}"


def last_update():
    """When the last update finished ("" if never). update.py writes this file at the very end."""
    stamp = DB_PATH.parent / "last_update.txt"
    return stamp.read_text().strip() if stamp.exists() else ""


def connect():
    return sqlite3.connect(DB_PATH)


def read(sql, params=()):
    """Run a query. Returns an empty table if the table doesn't exist yet."""
    with connect() as conn:
        try:
            return pd.read_sql(sql, conn, params=params)
        except Exception:
            return pd.DataFrame()


def has_table(name):
    with connect() as conn:
        return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def columns(table):
    with connect() as conn:
        return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


# ---------- what's available ----------


def seasons():
    """Seasons in the database, newest first."""
    df = read("SELECT DISTINCT SEASON_ID FROM team_games")
    return sorted((season_from_id(s) for s in df["SEASON_ID"]), reverse=True)


def teams_in(season):
    """abbreviation -> (team id, full name) for every team that played that season."""
    df = read(
        "SELECT DISTINCT TEAM_ABBREVIATION, TEAM_ID, TEAM_NAME FROM team_games WHERE SEASON_ID = ?",
        (season_id(season),),
    )
    return {r.TEAM_ABBREVIATION: (int(r.TEAM_ID), r.TEAM_NAME) for r in df.itertuples()}


# ---------- one season ----------


def all_games(season):
    return read("SELECT * FROM team_games WHERE SEASON_ID = ? AND WL IS NOT NULL", (season_id(season),))


def league_zone_fg(season):
    """League FG% by zone that season (for 'vs League' columns)."""
    df = read(
        "SELECT SHOT_ZONE_BASIC, AVG(SHOT_MADE_FLAG) AS FG FROM shots WHERE GAME_ID BETWEEN ? AND ? GROUP BY SHOT_ZONE_BASIC",
        game_range(season),
    )
    return df.set_index("SHOT_ZONE_BASIC")["FG"] if len(df) else None


def shot_team_count(season):
    df = read("SELECT COUNT(DISTINCT TEAM_ID) AS n FROM shots WHERE GAME_ID BETWEEN ? AND ?", game_range(season))
    return int(df["n"].iloc[0]) if len(df) else 0


def play_types(season):
    return read("SELECT * FROM play_types WHERE SEASON_ID = ?", (season_id(season),))


def matchups(season):
    if "DEF_TEAM" not in columns("matchups"):
        return pd.DataFrame()  # old layout from before the league-wide collector
    return read("SELECT * FROM matchups WHERE SEASON_ID = ?", (season_id(season),))


# ---------- one team ----------


def team_games(team, season):
    return read(
        "SELECT * FROM team_games WHERE TEAM_ABBREVIATION = ? AND SEASON_ID = ? AND WL IS NOT NULL ORDER BY GAME_DATE",
        (team, season_id(season)),
    )


def team_shots(team_id, season):
    return read("SELECT * FROM shots WHERE TEAM_ID = ? AND GAME_ID BETWEEN ? AND ?", (team_id, *game_range(season)))


def opponent_shots(team_id, season):
    """Shots other teams took in this team's games (= this team's defense)."""
    return read(
        """SELECT s.* FROM shots s
           WHERE s.GAME_ID IN (SELECT GAME_ID FROM team_games WHERE TEAM_ID = ? AND SEASON_ID = ?)
             AND s.TEAM_ID != ?""",
        (team_id, season_id(season), team_id),
    )


def team_pbp(team, season):
    return read(
        """SELECT * FROM play_by_play
           WHERE gameId IN (SELECT GAME_ID FROM team_games WHERE TEAM_ABBREVIATION = ? AND SEASON_ID = ?)""",
        (team, season_id(season)),
    )


# ---------- one player ----------


def players_in(season):
    """Every player who took a shot that season: name, id, team id, shots."""
    return read(
        """SELECT PLAYER_NAME, PLAYER_ID, TEAM_ID, TEAM_NAME, COUNT(*) AS SHOTS FROM shots
           WHERE GAME_ID BETWEEN ? AND ? GROUP BY PLAYER_ID, TEAM_ID ORDER BY SHOTS DESC""",
        game_range(season),
    )


def player_shots(player_id, season=None):
    if season:
        return read(
            "SELECT * FROM shots WHERE PLAYER_ID = ? AND GAME_ID BETWEEN ? AND ?", (player_id, *game_range(season))
        )
    return read("SELECT * FROM shots WHERE PLAYER_ID = ?", (player_id,))


def player_matchups(player_id, season):
    if "DEF_TEAM" not in columns("matchups"):
        return pd.DataFrame()
    return read("SELECT * FROM matchups WHERE OFF_PLAYER_ID = ? AND SEASON_ID = ?", (player_id, season_id(season)))


def player_defense(player_id, season):
    if "DEF_TEAM" not in columns("matchups"):
        return pd.DataFrame()
    return read("SELECT * FROM matchups WHERE DEF_PLAYER_ID = ? AND SEASON_ID = ?", (player_id, season_id(season)))


# ---------- box scores and schedule ----------


def player_games(season):
    """Every player's box score line for every game that season (empty if not collected yet)."""
    return read("SELECT * FROM player_games WHERE SEASON_ID = ? AND WL IS NOT NULL", (season_id(season),))


def player_game_log(player_id, season=None):
    if season:
        return read(
            "SELECT * FROM player_games WHERE PLAYER_ID = ? AND SEASON_ID = ? ORDER BY GAME_DATE DESC",
            (player_id, season_id(season)),
        )
    return read("SELECT * FROM player_games WHERE PLAYER_ID = ? ORDER BY GAME_DATE DESC", (player_id,))


def game_box_score(game_id):
    return read("SELECT * FROM player_games WHERE GAME_ID = ?", (game_id,))


def schedule(season):
    return read("SELECT * FROM schedule WHERE SEASON_ID = ?", (season_id(season),))


def injuries_latest():
    """Rows from the newest injury report collected (empty if none yet)."""
    if not has_table("injuries"):
        return pd.DataFrame()
    return read("SELECT * FROM injuries WHERE report_time = (SELECT MAX(report_time) FROM injuries)")


def lines(since_hours=36):
    """Sportsbook prices pulled in the last `since_hours` hours (empty if odds aren't set up)."""
    if not has_table("lines"):
        return pd.DataFrame()
    df = read("SELECT * FROM lines")
    if df.empty:
        return df
    pulled = pd.to_datetime(df["pulled_at"], utc=True)
    return df[pulled >= pulled.max() - pd.Timedelta(hours=since_hours)]


def projections_log():
    """Every projection saved before games, for grading against lines and results."""
    return read("SELECT * FROM projections_log") if has_table("projections_log") else pd.DataFrame()


def predictions_log():
    """Every game pick saved before tip-off (empty until update.py has run with this version)."""
    return read("SELECT * FROM predictions_log") if has_table("predictions_log") else pd.DataFrame()


def season_log():
    """Every saved season outlook: one row per team per run."""
    return read("SELECT * FROM season_log") if has_table("season_log") else pd.DataFrame()


def draft():
    """Every draft pick since 1947, with his career totals and first and last season (empty if he never played)."""
    if not (has_table("draft") and has_table("career_totals")):
        return pd.DataFrame()
    return read("""
        SELECT CAST(d.SEASON AS INTEGER) AS YEAR, d.ROUND_NUMBER, d.OVERALL_PICK, d.PERSON_ID, d.PLAYER_NAME, d.TEAM_ID,
               d.TEAM_ABBREVIATION, d.TEAM_CITY || ' ' || d.TEAM_NAME AS TEAM, d.ORGANIZATION,
               c.GP, c.PTS, c.REB, c.AST, p.FROM_YEAR, p.TO_YEAR
        FROM draft d
        LEFT JOIN career_totals c ON c.PLAYER_ID = d.PERSON_ID
        LEFT JOIN players p ON p.PERSON_ID = d.PERSON_ID
    """)


def careers():
    """Career totals for everyone who ever played (regular season), with first and last season."""
    if not has_table("career_totals"):
        return pd.DataFrame()
    return read("""
        SELECT c.*, CAST(p.FROM_YEAR AS INTEGER) AS FROM_YEAR, CAST(p.TO_YEAR AS INTEGER) AS TO_YEAR
        FROM career_totals c LEFT JOIN players p ON p.PERSON_ID = c.PLAYER_ID
    """)


def season_totals():
    """Every player's totals for every season since 1996-97."""
    return read("SELECT * FROM season_totals") if has_table("season_totals") else pd.DataFrame()


def transactions(season=None):
    """Trades, signings and waivers, newest first. A season runs July to June. No season = everything since 2015."""
    if not has_table("transactions"):
        return pd.DataFrame()
    if season is None:
        return read("SELECT * FROM transactions ORDER BY DATE DESC")
    return read("SELECT * FROM transactions WHERE SEASON_ID = ? ORDER BY DATE DESC", (season_id(season),))


def player_lines():
    """Every box score line in the database, every season: for following a player from team to team."""
    return read("SELECT * FROM player_games WHERE WL IS NOT NULL")


def prospects():
    """The newest saved board of draft prospects, best first, with college totals (empty for players overseas)."""
    if not has_table("prospects"):
        return pd.DataFrame()
    board = read("SELECT * FROM prospects WHERE BOARD_DATE = (SELECT MAX(BOARD_DATE) FROM prospects) ORDER BY RANK")
    if board.empty or not has_table("prospect_stats"):
        return board
    year = int(board["DRAFT_YEAR"].iloc[0])
    stats = read("SELECT * FROM prospect_stats WHERE SEASON_ID = ?", (f"2{year - 1}",))
    stats = stats.drop(columns="SEASON_ID").rename(columns={"PULLED_AT": "STATS_AT"})
    return board.merge(stats, on=["PLAYER_NAME", "SCHOOL"], how="left")


def contracts():
    """Salaries: one row per player, team and season (contracts.py says where they come from)."""
    return read("SELECT * FROM contracts") if has_table("contracts") else pd.DataFrame()


def credits():
    """Odds API credits left after each pull."""
    return read("SELECT * FROM api_usage ORDER BY checked_at") if has_table("api_usage") else pd.DataFrame()


def team_games_all(season):
    """Every team's box score line for one season (all 30 teams)."""
    return read("SELECT * FROM team_games WHERE SEASON_ID = ? AND WL IS NOT NULL", (season_id(season),))
