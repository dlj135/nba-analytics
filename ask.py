"""
ask.py - ask a basketball question in plain English.

A free AI model runs on this computer through Ollama (ollama.com), so nothing is sent
anywhere and nothing costs money. Small models make things up, so the model never gets to
answer from memory:

  1. names()    finds the players and teams in the question ("jokic" -> Nikola Jokić)
  2. the model  turns the question into one database lookup (SQL) on the simple tables in views()
  3. check()    sends back lookups that would run but quietly give a wrong answer
     run()      runs it on a read-only connection that can't change anything
  4. the model  puts the result in a sentence, which is dropped if it has a number (or a
                player) that isn't in the result

The app always shows the table and the lookup, so every answer can be checked.

Run it:    python ask.py who leads the league in blocks
Test it:   python ask_test.py       how often it's right, on questions with known answers
"""

import json
import re
import sqlite3
import sys
import time
from datetime import date
from functools import lru_cache

import pandas as pd
import requests
from sqlglot import exp, parse_one
from sqlglot.errors import SqlglotError

import db
from injuries import TEAM_CODES, plain

MODEL = "qwen3.5:9b"  # picked by ask_test.py
OLLAMA = "http://127.0.0.1:11434"
MAX_ROWS = 200
MAX_SECONDS = 15  # a lookup that takes longer than this is stopped
MAX_VALUE = 1_000_000  # no single value in a lookup can be bigger than this (1 MB), so one can't eat the memory
TRIES = 3  # if a lookup fails, the model sees the error and tries again

SEASON = "(substr({c}, 2) || '-' || substr(CAST(substr({c}, 2) AS INTEGER) + 1, 3))"
SEASON_OF_GAME = "('20' || substr({c}, 4, 2) || '-' || printf('%02d', CAST(substr({c}, 4, 2) AS INTEGER) + 1))"
ZONES = {
    "Restricted Area": "rim",
    "In The Paint (Non-RA)": "paint",
    "Mid-Range": "mid-range",
    "Left Corner 3": "left corner 3",
    "Right Corner 3": "right corner 3",
    "Above the Break 3": "above the break 3",
    "Backcourt": "backcourt",
}
PLAYS = {
    "prballhandler": "pick and roll ball handler",
    "prrollman": "pick and roll roll man",
    "postup": "post up",
    "spotup": "spot up",
    "offscreen": "off screen",
    "offrebound": "putback",
}

# What the model is told about each table. The columns are simple on purpose.
TABLES = """
player_seasons: one row per player per season, already averaged. USE THIS for season averages and leaders.
  season, player, team (latest team code), games, minutes, points, rebounds, assists, steals, blocks, turnovers,
  threes_made, threes_attempted, fgm, fga, ftm, fta (all per game), fg_pct, three_pct, ft_pct, true_shooting (0 to 1),
  total_points, total_rebounds, total_assists, total_steals, total_blocks, total_threes, total_threes_attempted,
  double_doubles, triple_doubles
player_games: one row per player per game (box scores).
  season, date ('2026-12-18'), player, team, opponent, location ('home' or 'away'), result ('W' or 'L'), minutes,
  points, rebounds, offensive_rebounds, assists, steals, blocks, turnovers, fouls, fgm, fga, threes_made,
  threes_attempted, ftm, fta, plus_minus, game_id
team_seasons: one row per team per season.
  season, team, team_name, conference ('East' or 'West'), games, wins, losses, win_pct, points, points_allowed,
  margin (points per game minus allowed), offense, defense (points per 100 possessions: LOW defense is GOOD),
  net_rating, pace, fg_pct, three_pct, threes_made, threes_attempted, rebounds, assists, turnovers (per game)
team_games: one row per team per game.
  season, date, team, opponent, location, result, points, opponent_points, margin, rebounds, offensive_rebounds,
  assists, steals, blocks, turnovers, fgm, fga, threes_made, threes_attempted, ftm, fta, game_id
shots: one row per shot. Points from shots = SUM(made * value), which leaves out free throws.
  season, date, player, team, opponent, quarter (5+ = overtime), zone ('rim', 'paint', 'mid-range', 'left corner 3',
  'right corner 3', 'above the break 3', 'backcourt'), distance (feet), value (2 or 3), made (1 or 0), shot_type
play_types: how teams and players score or defend, one row per play type per season.
  season, level ('team' or 'player'), side ('offense' or 'defense'; players only have offense), team, player,
  play_type ('transition', 'isolation', 'pick and roll ball handler', 'pick and roll roll man', 'post up', 'spot up',
  'handoff', 'cut', 'off screen', 'putback', 'misc'), games, possessions, frequency (0 to 1),
  points_per_possession, percentile (0 to 1)
matchups: who guarded whom, one row per pair per season. possessions = how much they guarded them.
  season, scorer, defender, defender_team, games, possessions, points, assists, turnovers, fgm, fga
upcoming_games: date, tip_time, home, away (games not played yet)
injuries: newest official report. player, team, status ('Out', 'Doubtful', 'Questionable', 'Probable'), reason, date
outlook: the app's own season forecast. team, conference, wins, losses, projected_wins, playoff_odds, one_seed_odds (0 to 1)
"""


def _case(column, mapping, otherwise):
    whens = " ".join("WHEN '{}' THEN '{}'".format(k, v.replace("'", "''")) for k, v in mapping.items())
    return f"CASE {column} {whens} ELSE {otherwise} END"


def views(codes):
    """The simple tables, built on the real ones. codes = NBA team id -> team code."""
    opp = "CASE WHEN substr(MATCHUP, 1, 3) = TEAM_ABBREVIATION THEN substr(MATCHUP, -3) ELSE substr(MATCHUP, 1, 3) END"
    home = (
        "CASE WHEN (substr(MATCHUP, 1, 3) = TEAM_ABBREVIATION) = (instr(MATCHUP, '@') = 0) THEN 'home' ELSE 'away' END"
    )
    season, game_season = SEASON.format(c="SEASON_ID"), SEASON_OF_GAME.format(c="GAME_ID")
    team_code = _case("TEAM_ID", codes, "NULL") if codes else "NULL"
    east = "'ATL','BOS','BKN','CHA','CHI','CLE','DET','IND','MIA','MIL','NYK','ORL','PHI','TOR','WAS'"
    tens = " + ".join(f"({c} >= 10)" for c in ["points", "rebounds", "assists", "steals", "blocks"])
    box = (
        "REB AS rebounds, OREB AS offensive_rebounds, AST AS assists, STL AS steals, BLK AS blocks, TOV AS turnovers, "
        "FGM AS fgm, FGA AS fga, FG3M AS threes_made, FG3A AS threes_attempted, FTM AS ftm, FTA AS fta"
    )
    per_game = ", ".join(
        f"ROUND(AVG({c}), 1) AS {c}"
        for c in "minutes points rebounds assists steals blocks turnovers threes_made threes_attempted "
        "fgm fga ftm fta".split()
    )
    poss = "SUM(t.fga - t.offensive_rebounds + t.turnovers + 0.44 * t.fta)"
    opp_poss = "SUM(o.fga - o.offensive_rebounds + o.turnovers + 0.44 * o.fta)"
    return {
        "player_games": f"""SELECT {season} AS season, GAME_DATE AS date, PLAYER_NAME AS player,
            TEAM_ABBREVIATION AS team, {opp} AS opponent, {home} AS location, WL AS result, MIN AS minutes,
            PTS AS points, {box}, PF AS fouls, PLUS_MINUS AS plus_minus, GAME_ID AS game_id, PLAYER_ID AS player_id
            FROM main.player_games WHERE WL IS NOT NULL AND MIN > 0""",
        "team_games": f"""SELECT {season} AS season, GAME_DATE AS date, TEAM_ABBREVIATION AS team, {opp} AS opponent,
            {home} AS location, WL AS result, PTS AS points, CAST(PTS - PLUS_MINUS AS INTEGER) AS opponent_points,
            CAST(PLUS_MINUS AS INTEGER) AS margin, {box}, GAME_ID AS game_id, TEAM_NAME AS team_name
            FROM main.team_games WHERE WL IS NOT NULL""",
        # with a single MAX(), SQLite fills player and team from that same row: his latest game
        "player_seasons": f"""SELECT season, player, team, MAX(date) AS last_game, COUNT(*) AS games, {per_game},
            ROUND(1.0 * SUM(fgm) / NULLIF(SUM(fga), 0), 3) AS fg_pct,
            ROUND(1.0 * SUM(threes_made) / NULLIF(SUM(threes_attempted), 0), 3) AS three_pct,
            ROUND(1.0 * SUM(ftm) / NULLIF(SUM(fta), 0), 3) AS ft_pct,
            ROUND(SUM(points) / NULLIF(2.0 * (SUM(fga) + 0.44 * SUM(fta)), 0), 3) AS true_shooting,
            SUM(points) AS total_points, SUM(rebounds) AS total_rebounds, SUM(assists) AS total_assists,
            SUM(steals) AS total_steals, SUM(blocks) AS total_blocks, SUM(threes_made) AS total_threes,
            SUM(threes_attempted) AS total_threes_attempted,
            SUM(({tens}) >= 2) AS double_doubles, SUM(({tens}) >= 3) AS triple_doubles
            FROM temp.player_games GROUP BY player_id, season""",
        "team_seasons": f"""SELECT t.season, t.team, MAX(t.team_name) AS team_name,
            CASE WHEN t.team IN ({east}) THEN 'East' ELSE 'West' END AS conference, COUNT(*) AS games,
            SUM(t.result = 'W') AS wins, SUM(t.result = 'L') AS losses, ROUND(AVG(t.result = 'W'), 3) AS win_pct,
            ROUND(AVG(t.points), 1) AS points, ROUND(AVG(t.opponent_points), 1) AS points_allowed,
            ROUND(AVG(t.margin), 1) AS margin, ROUND(100.0 * SUM(t.points) / {poss}, 1) AS offense,
            ROUND(100.0 * SUM(o.points) / {opp_poss}, 1) AS defense,
            ROUND(100.0 * SUM(t.points) / {poss} - 100.0 * SUM(o.points) / {opp_poss}, 1) AS net_rating,
            ROUND(({poss} + {opp_poss}) / 2.0 / COUNT(*), 1) AS pace,
            ROUND(1.0 * SUM(t.fgm) / SUM(t.fga), 3) AS fg_pct,
            ROUND(1.0 * SUM(t.threes_made) / SUM(t.threes_attempted), 3) AS three_pct,
            ROUND(AVG(t.threes_made), 1) AS threes_made, ROUND(AVG(t.threes_attempted), 1) AS threes_attempted,
            ROUND(AVG(t.rebounds), 1) AS rebounds, ROUND(AVG(t.assists), 1) AS assists,
            ROUND(AVG(t.turnovers), 1) AS turnovers
            FROM temp.team_games t JOIN temp.team_games o ON o.game_id = t.game_id AND o.team <> t.team
            GROUP BY t.season, t.team""",
        "shots": f"""SELECT {game_season} AS season,
            substr(GAME_DATE, 1, 4) || '-' || substr(GAME_DATE, 5, 2) || '-' || substr(GAME_DATE, 7, 2) AS date,
            PLAYER_NAME AS player, {team_code} AS team, CASE WHEN HTM = {team_code} THEN VTM ELSE HTM END AS opponent,
            PERIOD AS quarter, {_case("SHOT_ZONE_BASIC", ZONES, "SHOT_ZONE_BASIC")} AS zone,
            SHOT_DISTANCE AS distance, CAST(substr(SHOT_TYPE, 1, 1) AS INTEGER) AS value, SHOT_MADE_FLAG AS made,
            ACTION_TYPE AS shot_type, GAME_ID AS game_id FROM main.shots""",
        "play_types": f"""SELECT {season} AS season, LEVEL AS level,
            CASE TYPE_GROUPING WHEN 'Offensive' THEN 'offense' ELSE 'defense' END AS side, TEAM_ABBREVIATION AS team,
            PLAYER_NAME AS player, {_case("lower(PLAY_TYPE)", PLAYS, "lower(PLAY_TYPE)")} AS play_type, GP AS games,
            POSS AS possessions, POSS_PCT AS frequency, PPP AS points_per_possession, PERCENTILE AS percentile
            FROM main.play_types""",
        "matchups": f"""SELECT {season} AS season, OFF_PLAYER_NAME AS scorer, DEF_PLAYER_NAME AS defender,
            DEF_TEAM AS defender_team, GP AS games, PARTIAL_POSS AS possessions, PLAYER_PTS AS points,
            MATCHUP_AST AS assists, MATCHUP_TOV AS turnovers, MATCHUP_FGM AS fgm, MATCHUP_FGA AS fga
            FROM main.matchups""",
        "upcoming_games": """SELECT substr(gameDateEst, 1, 10) AS date, gameStatusText AS tip_time,
            homeTeam_teamTricode AS home, awayTeam_teamTricode AS away
            FROM main.schedule WHERE gameStatus = 1 AND gameId LIKE '002%'""",
        "injuries": f"""SELECT player, {_case("team", TEAM_CODES, "team")} AS team, status, reason, game_date AS date
            FROM main.injuries WHERE report_time = (SELECT MAX(report_time) FROM main.injuries)""",
        "outlook": """SELECT "TEAM" AS team, "Conf" AS conference, "W" AS wins, "L" AS losses,
            ROUND("Proj W", 1) AS projected_wins, ROUND("Playoffs", 3) AS playoff_odds,
            ROUND("1 seed", 3) AS one_seed_odds
            FROM main.season_log WHERE made_at = (SELECT MAX(made_at) FROM main.season_log)""",
    }


# ---------- the safe connection ----------


OFF_LIMITS = {"contracts"}  # Basketball-Reference's terms: their data can't be given to an AI


def _only_reading(action, arg1, arg2, _db, _source):
    """SQLite asks this before every step of a lookup. Reading is fine, everything else isn't."""
    if action == sqlite3.SQLITE_READ and str(arg1).lower() in OFF_LIMITS:
        return sqlite3.SQLITE_DENY
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_RECURSIVE):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and str(arg2).lower() != "load_extension":
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def connect():
    """Read-only, with the simple tables laid over the real ones."""
    conn = sqlite3.connect(f"{db.DB_PATH.resolve().as_uri()}?mode=ro", uri=True)
    have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    codes = {}
    if "team_games" in have:
        codes = dict(conn.execute("SELECT DISTINCT TEAM_ID, TEAM_ABBREVIATION FROM team_games").fetchall())
    for name, sql in views(codes).items():
        if set(re.findall(r"main\.(\w+)", sql)) <= have:  # a new setup may not have every table yet
            conn.execute(f"CREATE TEMP VIEW {name} AS {sql}")
    conn.set_authorizer(_only_reading)
    conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_VALUE)
    return conn


def run(sql):
    """Run one lookup. Raises an error with a useful message if it's broken, unsafe or too slow."""
    conn = connect()
    stop_at = time.monotonic() + MAX_SECONDS
    conn.set_progress_handler(lambda: time.monotonic() > stop_at, 10_000)
    try:
        cur = conn.execute(sql.strip().rstrip(";"))
        if cur.description is None:
            raise ValueError("that isn't a lookup")
        return pd.DataFrame(cur.fetchmany(MAX_ROWS), columns=[c[0] for c in cur.description])
    finally:
        conn.close()


def check(sql):
    """
    Mistakes SQLite doesn't complain about: it just returns a wrong number. Returns what to fix, or "".
    These are the ones small models really make.
    """
    try:
        tree = parse_one(sql, read="sqlite")
    except SqlglotError:
        return ""  # run() gives the better error
    for select in tree.find_all(exp.Select):

        def here(node, kind, select=select):
            """Parts of this SELECT itself, not of a query inside it."""
            return [n for n in node.find_all(kind) if n.find_ancestor(exp.Select) is select]

        where, order = select.args.get("where"), select.args.get("order")
        totals = [a for e in select.expressions for a in here(e, exp.AggFunc) if not a.find_ancestor(exp.Window)]
        if totals and not select.args.get("group"):
            loose = [
                c.name
                for e in select.expressions
                for c in here(e, exp.Column)
                if not c.find_ancestor(exp.AggFunc, exp.Window)
            ]
            if loose:
                return (
                    f"{loose[0]} is selected next to SUM, AVG or COUNT without GROUP BY, so everything is mixed into one "
                    "row. If the table already has one row per player or team, don't use SUM or AVG at all. "
                    "Otherwise add GROUP BY"
                )
            if order and select.args.get("limit"):
                return (
                    "SUM, AVG and COUNT run before ORDER BY and LIMIT, so this used every row. Pick the rows in a subquery "
                    "first: SELECT AVG(x) FROM (SELECT * FROM ... ORDER BY date DESC LIMIT n)"
                )
        source = select.find(exp.Table)
        if order and source is not None and source.name == "player_seasons":
            used = {c.name for c in where.find_all(exp.Column)} if where else set()
            for c in order.expressions[0].find_all(exp.Column):
                needs = SAMPLE.get(c.name)
                if needs and "player" not in used and not ("games" in used and used & {needs, f"total_{needs}"}):
                    return f"ranking by {c.name} needs a fair sample: add games >= 10 AND {needs} >= {MINIMUM[needs]}"
    return ""


SAMPLE = {"three_pct": "threes_attempted", "ft_pct": "fta", "fg_pct": "fga", "true_shooting": "fga"}
MINIMUM = {"threes_attempted": 3, "fta": 3, "fga": 8}


# ---------- names ----------

# first or last names that are usually just words in a question
NOT_NAMES = set(
    "will best love long may price day king small point high low post top three two one four five six seven "
    "eight nine ten home early rose".split()
)
NICKNAMES = {"PHI": "sixers", "MIN": "wolves", "DAL": "mavs", "CLE": "cavs", "POR": "blazers", "OKC": "thunder"}
SUFFIX = re.compile(r" (jr|sr|ii|iii|iv)$")


def _words(text):
    """Lowercase, no accents or punctuation, so "Jokić's" and "jokic" match."""
    text = plain(text).replace("'s ", " ").replace("'", "").replace(".", "")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\- ]", " ", text)).strip()


@lru_cache(maxsize=2)
def _people(_stamp):
    """Everyone in the database, most minutes first. _stamp makes it reload after an update."""
    df = db.read("SELECT PLAYER_NAME, SUM(MIN) AS M FROM player_games GROUP BY PLAYER_ID ORDER BY M DESC")
    return [(n, _words(n)) for n in df["PLAYER_NAME"]] if len(df) else []


def names(question):
    """
    What the question's names are called in the database. Returns hint lines for the model.
    A full name is certain. One name alone lists who it could be, most minutes first.
    """
    q = f" {_words(question + ' ')} "
    people = _people(db.last_update())
    full = [(n, w) for n, w in people if f" {w} " in q or f" {SUFFIX.sub('', w)} " in q]
    hints = [f"'{n}' is a player" for n, _ in full]
    rest = q
    for _, w in full:
        rest = rest.replace(f" {w} ", " ").replace(f" {SUFFIX.sub('', w)} ", " ")
    could_be = {}
    for n, w in people:
        parts = SUFFIX.sub("", w).split()
        for word in {parts[0], parts[-1]}:
            if len(word) > 2 and word not in NOT_NAMES and f" {word} " in rest:
                could_be.setdefault(word, []).append(n)
    for word, who in could_be.items():
        hints.append(f"'{word}' could be the player " + " or ".join(f"'{n}'" for n in who[:3]))
    for team, code in TEAM_CODES.items():
        city, nick = _words(team).rsplit(" ", 1)
        if any(f" {w} " in q for w in {city, nick, NICKNAMES.get(code, nick)}):
            hints.append(f"{team} = team '{code}'")
    return hints


# ---------- the model ----------


def status():
    """'ready', 'no model' (Ollama is there, the model isn't) or 'off'."""
    try:
        have = requests.get(f"{OLLAMA}/api/tags", timeout=2).json()["models"]
    except (requests.RequestException, ValueError, KeyError):
        return "off"
    return "ready" if any(m["name"] == MODEL for m in have) else "no model"


def chat(messages, schema, model=None):
    """One reply from the model, in the exact shape asked for."""
    body = {
        "model": model or MODEL,
        "messages": messages,
        "stream": False,
        "think": False,  # thinking out loud first takes far longer
        "format": schema,
        "options": {"temperature": 0, "num_ctx": 6144, "num_predict": 700},
    }
    r = requests.post(f"{OLLAMA}/api/chat", json=body, timeout=180)
    if r.status_code == 400 and "think" in r.text:  # some models don't have that option
        body.pop("think")
        r = requests.post(f"{OLLAMA}/api/chat", json=body, timeout=180)
    r.raise_for_status()
    return json.loads(r.json()["message"]["content"])


LOOKUP = {
    "type": "object",
    "properties": {
        "can_answer": {"type": "boolean"},
        "meaning": {"type": "string"},
        "sql": {"type": "string"},
    },
    "required": ["can_answer", "meaning", "sql"],
}
SENTENCE = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}


def instructions(season=None):
    seasons = db.seasons()
    now = season or seasons[0]
    before = f"{int(now[:4]) - 1}-{now[2:4]}"
    return f"""You turn NBA questions into ONE SQLite query. Today is {date.today():%A, %Y-%m-%d}.
Seasons in the database: {", ".join(seasons)}. "This season" is '{now}'. Regular season only.

TABLES
{TABLES}
RULES
- Use only these tables and columns. Every table except upcoming_games, injuries and outlook has a season column:
  filter it to '{now}' unless the question names another season or asks across seasons.
- Teams are 3-letter codes. Players are full names, spelled exactly as in the hints.
- Select the name and the number(s) that answer the question. For "who" or "which", ORDER BY and LIMIT 10.
- For any percentage or per-something leader, require a fair sample: player_seasons games >= 10 and
  threes_attempted >= 3 (or fga >= 8, fta >= 3); from shots, HAVING COUNT(*) >= 25.
- Make a percentage from shots with ROUND(AVG(made), 3) and also select COUNT(*) AS shots.
- "Last 5 games" means: take the 5 latest rows by date in a subquery first, then average them. Use season <= '{now}'
  there, because the 5 games can reach back into the season before.
- "Last season" means '{before}'.
- Shoots, takes or attempts = the attempted columns. Makes or hits = the made columns.
- Every game has one row per team. For one team's record or numbers, filter team to that team only.
- Leading the league, best, top or average = the per game columns. "Has the most" or "how many this season" = total_.
- Give columns short plain names.
- meaning = one short plain-English sentence saying what you looked up, including the season and any minimum.
- If these tables can't answer it (salaries, drafts, playoffs, history before {seasons[-1]}, opinions, anything that
  isn't basketball), set can_answer to false, say why in meaning, and leave sql empty.

EXAMPLES
Q: who leads the league in scoring
sql: SELECT player, team, points, games FROM player_seasons WHERE season = '{now}' AND games >= 10 ORDER BY points DESC LIMIT 10
Q: best three point shooters from the right corner
sql: SELECT player, team, ROUND(AVG(made), 3) AS pct, COUNT(*) AS shots FROM shots WHERE season = '{now}' AND zone = 'right corner 3' GROUP BY player HAVING COUNT(*) >= 25 ORDER BY pct DESC LIMIT 10
Q: how has Tyrese Maxey done in his last 3 games
sql: SELECT ROUND(AVG(points), 1) AS points, ROUND(AVG(rebounds), 1) AS rebounds, ROUND(AVG(assists), 1) AS assists, COUNT(*) AS games FROM (SELECT * FROM player_games WHERE player = 'Tyrese Maxey' AND season <= '{now}' ORDER BY date DESC LIMIT 3)
Q: what is the Heat's record on the road
sql: SELECT SUM(result = 'W') AS wins, SUM(result = 'L') AS losses FROM team_games WHERE team = 'MIA' AND location = 'away' AND season = '{now}'
Q: who has scored the most in the 1st quarter for the Bulls
sql: SELECT player, SUM(made * value) AS points, COUNT(*) AS shots FROM shots WHERE season = '{now}' AND team = 'CHI' AND quarter = 1 GROUP BY player ORDER BY points DESC LIMIT 10
Q: which team is worst at defending isolation
sql: SELECT team, points_per_possession, possessions FROM play_types WHERE season = '{now}' AND level = 'team' AND side = 'defense' AND play_type = 'isolation' ORDER BY points_per_possession DESC LIMIT 10"""


def ask(question, model=None, season=None):
    """
    Answer one question. season = what "this season" means (the newest if left out). Returns a dict: ok, answer (a sentence, or ""), meaning, sql, table.
    When ok is False, meaning says why.
    """
    question = question.strip()[:300]
    hints = names(question)
    prompt = question + ("\nHints: " + "; ".join(hints) if hints else "")
    messages = [{"role": "system", "content": instructions(season)}, {"role": "user", "content": prompt}]
    problem = ""
    for _ in range(TRIES):
        reply = chat(messages, LOOKUP, model)
        sql = reply["sql"].strip()
        if not reply["can_answer"] or not sql:
            return {"ok": False, "answer": "", "meaning": reply["meaning"], "sql": "", "table": pd.DataFrame()}
        try:
            problem = check(sql)
            if problem:
                raise ValueError(problem)
            table = run(sql)
            problem = "" if len(table) and not table.isna().all(axis=None) else "it found nothing"
        except (sqlite3.Error, ValueError) as e:
            table, problem = pd.DataFrame(), str(e)
        if not problem:
            break
        messages += [
            {"role": "assistant", "content": json.dumps(reply)},
            {
                "role": "user",
                "content": f"That query didn't work: {problem}. Check names, columns and filters. Fix it.",
            },
        ]
    out = {"ok": not problem, "answer": "", "meaning": reply["meaning"], "sql": sql, "table": table}
    if problem:
        out["meaning"] = "I couldn't find that in the data. Try naming the player, team or stat in other words."
        return out
    out["answer"] = sentence(question, reply["meaning"], table, model)
    return out


def sentence(question, meaning, table, model=None):
    """The result in one sentence, or "" if the model put something in it that isn't in the result."""
    top = table.head(10)
    prompt = (
        f"Question: {question}\nLooked up: {meaning}\nResult:\n{top.to_csv(index=False)}\n"
        "Answer the question in one short sentence using only this result. Copy numbers exactly as they are, "
        "but write a share like 0.412 as 41.2%. Don't add facts, opinions or causes."
    )
    said = chat([{"role": "user", "content": prompt}], SENTENCE, model)["answer"].strip()
    return said if supported(said, f"{question} {meaning}", top) else ""


def supported(said, context, table):
    """Is every number and every player in the sentence really in the result (or in the question)?"""
    number = r"\d[\d,]*(?:\.\d+)?"
    text = context + " " + " ".join(str(v) for v in table.select_dtypes(exclude="number").to_numpy().ravel())
    allowed = {float(n.replace(",", "")) for n in re.findall(number, text)} | {float(len(table))}
    for v in table.select_dtypes("number").to_numpy().ravel():
        if pd.notna(v):
            allowed |= {round(abs(float(v)) * k, d) for k in (1, 100) for d in (0, 1, 2, 3)}
    for n in re.findall(number, said):
        if not any(abs(float(n.replace(",", "")) - a) < 1e-6 for a in allowed):
            return False
    said_words, known = f" {_words(said + ' ')} ", f" {_words(text)} "
    return all(f" {w} " in known for _, w in _people(db.last_update()) if f" {w} " in said_words)


if __name__ == "__main__":
    if status() != "ready":
        sys.exit(f"Needs Ollama (https://ollama.com) running, and the model: ollama pull {MODEL}")
    result = ask(" ".join(sys.argv[1:]) or "who leads the league in scoring")
    print(result["answer"] or result["meaning"])
    if result["ok"]:
        print(f"\n{result['table'].head(10).to_string(index=False)}\n\n{result['meaning']}\n{result['sql']}")
