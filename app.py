"""
app.py - NBA Lab, the dashboard.

Any team, any season in the database, plus a page for every player.
Point and click: pick filters, everything updates.

Run it:   streamlit run app.py
Stop it:  Ctrl+C in Terminal
"""

import json
import math
import re
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st
from plotly.subplots import make_subplots


def forget_old_code():
    """
    A copy of the app that runs for days (the phone's) keeps the project's files in memory, and Streamlit only
    notices a changed file while a page is open. So after a git pull, drop the old ones: the imports below reload them.
    """
    here = Path(__file__).parent
    files = {f.stem: f.stat().st_mtime_ns for f in here.glob("*.py") if f.stem != "app"}
    loaded = {n: m for n, m in list(sys.modules.items()) if n in files and getattr(m, "__file__", None)}
    if any(getattr(m, "_file_time", None) != files[n] for n, m in loaded.items()):
        for name in loaded:
            sys.modules.pop(name, None)
    return files


FILE_TIMES = forget_old_code()

import ask
import availability
import awards
import contracts
import db
import draft_value
import fantasy
import moves
import predict
import projections
import season as season_sim
import ui
import versions
import winprob
from injuries import plain
from lineups import build_lineups
from metrics import (
    ALL_TIME,
    all_time,
    game_flow,
    lineup_stats,
    luck,
    on_off,
    on_off_all,
    play_context,
    player_ranks,
    season_factors,
    shot_defense,
)
from video import NBA_CLIPS
from video import OUT as VIDEO_OUT

for _name, _time in FILE_TIMES.items():  # remember which version of each file is loaded
    if _name in sys.modules:
        sys.modules[_name]._file_time = _time

GREEN, RED, INK, GOLD = "#3fb68b", "#e5636f", "#e9edf1", "#e0b36a"  # tuned for the dark theme
BLUE, MUTED = "#6cb4ee", "#6b7785"

# Each team's accent, picked to stay visible on the dark background (a team's darkest
# official color, like Denver navy, would vanish, so some use a secondary color).
TEAM_COLORS = {
    "ATL": "#E03A3E",
    "BOS": "#2f9e5b",
    "BKN": "#9aa5b1",
    "CHA": "#1d8ea0",
    "CHI": "#CE1141",
    "CLE": "#a8294d",
    "DAL": "#1f6fb8",
    "DEN": "#FEC524",
    "DET": "#C8102E",
    "GSW": "#FFC72C",
    "HOU": "#CE1141",
    "IND": "#FDBB30",
    "LAC": "#3b6fd1",
    "LAL": "#7b5cc4",
    "MEM": "#5D76A9",
    "MIA": "#c8414b",
    "MIL": "#2e7d4f",
    "MIN": "#3d8bd4",
    "NOP": "#B4975A",
    "NYK": "#e07b2e",
    "OKC": "#007AC1",
    "ORL": "#0077C0",
    "PHI": "#2a7fd4",
    "PHX": "#E56020",
    "POR": "#E03A3E",
    "SAC": "#7a5bb5",
    "SAS": "#9aa5b1",
    "TOR": "#CE1141",
    "UTA": "#753BBD",
    "WAS": "#E31837",
}
CONFERENCE = {
    **{
        t: "East"
        for t in [
            "ATL",
            "BOS",
            "BKN",
            "CHA",
            "CHI",
            "CLE",
            "DET",
            "IND",
            "MIA",
            "MIL",
            "NYK",
            "ORL",
            "PHI",
            "TOR",
            "WAS",
        ]
    },
    **{
        t: "West"
        for t in [
            "DAL",
            "DEN",
            "GSW",
            "HOU",
            "LAC",
            "LAL",
            "MEM",
            "MIN",
            "NOP",
            "OKC",
            "PHX",
            "POR",
            "SAC",
            "SAS",
            "UTA",
        ]
    },
}
BOX_COLS = [
    "MIN",
    "PTS",
    "REB",
    "AST",
    "STL",
    "BLK",
    "TOV",
    "FGM",
    "FGA",
    "FG3M",
    "FG3A",
    "FTM",
    "FTA",
    "PF",
    "PLUS_MINUS",
]
DEFAULT_TEAM = "BOS"  # the team the app opens on. Change to any abbreviation.

PLAY_TYPE_NAMES = {  # keys lowercase: NBA.com isn't consistent ("PRRollMan" vs "PRRollman")
    "transition": "Transition",
    "isolation": "Isolation",
    "prballhandler": "Pick & roll: ball handler",
    "prrollman": "Pick & roll: roll man",
    "postup": "Post-up",
    "spotup": "Spot-up",
    "handoff": "Handoff",
    "cut": "Cut",
    "offscreen": "Off screen",
    "offrebound": "Putbacks",
    "misc": "Misc",
}

st.set_page_config(page_title="NBA Lab", page_icon="🏀", layout="wide")

# A phone's browser says so. Layout that CSS can't change (chart heights, column order) checks this.
PHONE = "Mobi" in (st.context.headers.get("User-Agent") or "")

# One look for every chart: dark background that matches the page, soft grid, Inter font.
pio.templates["nbalab"] = go.layout.Template(
    layout=dict(
        paper_bgcolor="#0f1318",
        plot_bgcolor="#0f1318",
        font=dict(family="Inter, system-ui, sans-serif", color="#c9d2db", size=13),
        title=dict(font=dict(family="Space Grotesk, Inter, sans-serif", color="#e9edf1", size=17)),
        xaxis=dict(gridcolor="#222a33", zerolinecolor="#2b343e", linecolor="#2b343e"),
        yaxis=dict(gridcolor="#222a33", zerolinecolor="#2b343e", linecolor="#2b343e"),
        colorway=["#6cb4ee", "#e0b36a", "#3fb68b", "#e5636f", "#b79cf2", "#9aa5b1"],
        hoverlabel=dict(bgcolor="#171d24", bordercolor="#2b343e", font=dict(color="#e9edf1")),
        legend=dict(bgcolor="rgba(0,0,0,0)"),
        margin=dict(l=10, r=10),  # the axis labels still get the room they need
    )
)
pio.templates.default = "plotly_dark+nbalab"

# Page styling: fonts, cards, the sidebar menu. Colors live in .streamlit/config.toml.
st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Space+Grotesk:wght@500;600;700&display=swap');
html, body, [class*="css"], .stMarkdown, .stText, input, textarea, button { font-family: Inter, system-ui, sans-serif; }
h1, h2, h3, h4 { font-family: 'Space Grotesk', Inter, sans-serif !important; letter-spacing: -0.01em; }
.block-container { padding-top: 3.2rem; max-width: 1280px; }
[data-testid="stMetric"] { background: #171d24; border: 1px solid #222a33; border-radius: 14px; padding: 14px 16px; }
[data-testid="stMetricValue"] { font-family: 'Space Grotesk', Inter, sans-serif; font-size: 25px; }
[data-testid="stMetricLabel"] p { color: #a3adb8; }
[data-testid="stSidebar"] { border-right: 1px solid #222a33; }
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] { gap: 0.2rem; }
[data-testid="stSidebar"] .stButton button { justify-content: flex-start; min-height: 36px; padding: 0 10px; border-radius: 8px; }
[data-testid="stSidebar"] .stButton button > div { justify-content: flex-start; width: 100%; }
[data-testid="stSidebar"] .stButton button p { text-align: left; font-size: 14px; }
[data-testid="stSidebar"] .stSelectbox { margin-bottom: 6px; }
[data-testid="stSidebar"] .stButton button[kind="tertiary"] { color: #c9d2db; }
[data-testid="stSidebar"] .stButton button[kind="primary"] { background: #1f2730; color: #ffffff; border: 0; }
.nav-group { font-size: 11px; font-weight: 600; letter-spacing: 0.08em; text-transform: uppercase; color: #8b96a2; margin: 16px 0 14px 6px; }
[data-testid="stExpander"] details, [data-testid="stVerticalBlockBorderWrapper"] { border-color: #222a33 !important; border-radius: 14px; }
hr { border-color: #222a33; }
/* the blocks that only hold styles shouldn't push the page down */
[data-testid="stElementContainer"]:has(> [data-testid="stMarkdown"] style) { display: none; }
@media (max-width: 640px) {
  .block-container { padding: 3.4rem 1rem 3rem; }
  h1 { font-size: 30px !important; }
  h2, h3 { font-size: 23px !important; }
  /* rows of stat boxes and the Home cards: two across instead of one long stack */
  [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"] > [data-testid="stMetric"]),
  [data-testid="stHorizontalBlock"]:has([class*="st-key-path_"]) { gap: 10px; }
  [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"] > [data-testid="stMetric"]) > [data-testid="stColumn"],
  [data-testid="stHorizontalBlock"]:has([class*="st-key-path_"]) > [data-testid="stColumn"] {
    min-width: calc(50% - 5px); flex: 1 1 calc(50% - 5px); }
  [data-testid="stElementToolbar"] { display: none; }  /* always on with touch, and it covers the headings */
  [data-testid="stMetric"] { padding: 12px 14px; }
  [data-testid="stMetricValue"] { font-size: 21px; }
  [class*="st-key-path_"] button { padding: 14px; }
}
/* the "what are you here for?" buttons on Home look like cards */
[class*="st-key-path_"] button { background: #171d24; border: 1px solid #222a33; border-radius: 14px; padding: 16px;
  min-height: 112px; align-items: flex-start; justify-content: flex-start; }
[class*="st-key-path_"] button * { text-align: left; justify-content: flex-start; white-space: normal; overflow: visible; }
[class*="st-key-path_"] button > div { width: 100%; }
[class*="st-key-path_"] button p { font-size: 13px; line-height: 1.5; color: #a3adb8; }
[class*="st-key-path_"] button strong { font-size: 15px; color: #e9edf1; }
</style>
""",
    unsafe_allow_html=True,
)
st.markdown(ui.CSS, unsafe_allow_html=True)


def play_name(series):
    return series.str.lower().map(PLAY_TYPE_NAMES).fillna(series)


# ---------------------------------------------------------------------------
# Loading data. Cached: each team/season is only loaded once, then it's instant.
# ---------------------------------------------------------------------------


def _prep_shots(df):
    df = df.copy()
    if df.empty:
        return df
    df["VALUE"] = df["SHOT_TYPE"].str[0].astype(int)  # "3PT Field Goal" -> 3
    df["DATE"] = pd.to_datetime(df["GAME_DATE"], format="%Y%m%d")
    return df


@st.cache_data(show_spinner="Training the win probability model (one time)...")
def wp_model():
    return winprob.load_model()


def win_probability(pbp, team, season):
    """Win probability for `team` after every play of its games."""
    model = wp_model()
    states = winprob.game_states(pbp, db.all_games(season))
    if states.empty:
        return None
    p_home = winprob.predict(states, model["coef"])
    we_home = (states["HOME_TEAM"] == team).to_numpy()
    out = states[["gameId", "actionId", "period", "SECS_LEFT", "description"]].copy()
    out["WP"] = np.where(we_home, p_home, 1 - p_home)
    out["US"] = states["scoreHome"].where(we_home, states["scoreAway"])
    out["THEM"] = states["scoreAway"].where(we_home, states["scoreHome"])
    elapsed = (2880 - states["SECS_LEFT"]).where(
        states["period"] <= 4, 2880 + (states["period"] - 5) * 300 + (300 - states["SECS_LEFT"])
    )
    out["MIN"] = elapsed / 60
    out["SWING"] = out.groupby("gameId")["WP"].diff().fillna(0)
    return out


@st.cache_data(show_spinner="Loading team...")
def load_team(team, season):
    teams = db.teams_in(season)
    team_id, team_name = teams[team]
    games = db.team_games(team, season)
    games["HOME"] = winprob.is_home(games)
    games["OPP"] = games["MATCHUP"].str[-3:]

    shots = _prep_shots(db.team_shots(team_id, season))
    opp_shots = _prep_shots(db.opponent_shots(team_id, season))
    pbp = db.team_pbp(team, season)

    has_pbp = len(pbp) > 0 and pbp["gameId"].nunique() >= max(1, len(games) * 0.9)
    lineups = flow = lu_season = lu_clutch = wp = None
    if len(pbp):
        lineups = build_lineups(pbp, team_id)
        fg = pbp[pbp["isFieldGoal"] == 1].copy()
        clock = fg["clock"].str.extract(r"PT(\d+)M(\d+)")
        fg["MIN_LEFT"] = clock[0].astype(int)
        fg["SEC_LEFT"] = clock[1].astype(int)
        ctx = play_context(pbp, team)
        shots = (
            shots.merge(
                fg[["gameId", "period", "personId", "MIN_LEFT", "SEC_LEFT", "actionId", "description"]],
                left_on=["GAME_ID", "PERIOD", "PLAYER_ID", "MINUTES_REMAINING", "SECONDS_REMAINING"],
                right_on=["gameId", "period", "personId", "MIN_LEFT", "SEC_LEFT"],
                how="left",
            )
            .merge(lineups[["gameId", "actionId", "LINEUP_IDS", "LINEUP"]], on=["gameId", "actionId"], how="left")
            .merge(ctx[["gameId", "actionId", "CLUTCH"]], on=["gameId", "actionId"], how="left")
            .drop_duplicates(["GAME_ID", "GAME_EVENT_ID"])
        )
        shots["ASSISTER"] = shots["description"].str.extract(r"\(([^()]+?) \d+ AST\)")[0]
        flow = game_flow(pbp, team)
        lu_season = lineup_stats(pbp, lineups, team)
        lu_clutch = lineup_stats(pbp, lineups, team, clutch_only=True)
        wp = win_probability(pbp, team, season)
    else:
        shots["ASSISTER"] = None
        shots["LINEUP"] = None
        shots["CLUTCH"] = False
    shots["LINEUP_IDS"] = shots.get("LINEUP_IDS", pd.Series(index=shots.index, dtype=object)).apply(
        lambda x: x if isinstance(x, tuple) else ()
    )
    shots["CLUTCH"] = shots["CLUTCH"].fillna(False).astype(bool)
    shots["HOME"] = shots["HTM"] == team
    return dict(
        team_id=team_id,
        team_name=team_name,
        games=games,
        shots=shots,
        opp_shots=opp_shots,
        pbp=pbp,
        has_pbp=has_pbp,
        lineups=lineups,
        flow=flow,
        lu_season=lu_season,
        lu_clutch=lu_clutch,
        wp=wp,
    )


@st.cache_data(show_spinner="Loading league...")
def load_league(season):
    ag = db.all_games(season)
    ag["POSS"] = ag["FGA"] - ag["OREB"] + ag["TOV"] + 0.44 * ag["FTA"]
    opp = ag[["GAME_ID", "TEAM_ID", "PTS", "POSS"]].rename(
        columns={"TEAM_ID": "OPP_ID", "PTS": "OPP_PTS", "POSS": "OPP_POSS"}
    )
    m = ag.merge(opp, on="GAME_ID")
    m = m[m["TEAM_ID"] != m["OPP_ID"]]
    r = m.groupby("TEAM_ABBREVIATION").agg(
        TEAM=("TEAM_NAME", "first"),
        GP=("GAME_ID", "nunique"),
        W=("WL", lambda s: (s == "W").sum()),
        PTS=("PTS", "sum"),
        OPP_PTS=("OPP_PTS", "sum"),
        POSS=("POSS", "sum"),
        OPP_POSS=("OPP_POSS", "sum"),
    )
    r["ORTG"] = r["PTS"] / r["POSS"] * 100
    r["DRTG"] = r["OPP_PTS"] / r["OPP_POSS"] * 100
    r["NET"] = r["ORTG"] - r["DRTG"]
    r["PACE"] = (r["POSS"] + r["OPP_POSS"]) / 2 / r["GP"]
    for col, asc in [("ORTG", False), ("DRTG", True), ("NET", False), ("PACE", False)]:
        r[col + "_RANK"] = r[col].rank(ascending=asc, method="min").astype(int)

    players = db.players_in(season)
    # player shooting for league percentiles (players with 150+ shots)
    ps = db.read(
        """SELECT PLAYER_ID, COUNT(*) AS FGA, SUM(SHOT_MADE_FLAG) AS FGM,
                  SUM(CASE WHEN SHOT_TYPE LIKE '3PT%' THEN SHOT_MADE_FLAG ELSE 0 END) AS FG3M,
                  SUM(CASE WHEN SHOT_TYPE LIKE '3PT%' THEN 1 ELSE 0 END) AS FG3A
           FROM shots WHERE GAME_ID BETWEEN ? AND ? GROUP BY PLAYER_ID""",
        db.game_range(season),
    )
    ps["EFG"] = (ps["FGM"] + 0.5 * ps["FG3M"]) / ps["FGA"]
    pg = db.player_games(season)
    sched = db.schedule(season)
    return dict(
        ratings=r,
        player_ranks=player_ranks(pg) if len(pg) else pd.DataFrame(),
        league_zone=db.league_zone_fg(season),
        play_types=db.play_types(season),
        players=players,
        player_shooting=ps,
        shot_teams=db.shot_team_count(season),
        all_games=ag,
        player_games=pg,
        schedule=sched,
    )


@st.cache_data(show_spinner="Loading matchups...")
def load_matchups(season):
    """Who guarded whom. Apart from load_league() because it's big and one page uses it."""
    return db.matchups(season)


@st.cache_data(show_spinner="Building predictions...")
def load_predictions(season):
    """Pregame models trained on every finished game, the walk-forward track record, and upcoming games."""
    tg_all = db.read("SELECT * FROM team_games WHERE WL IS NOT NULL")
    pg_all = (
        db.read("SELECT * FROM player_games WHERE WL IS NOT NULL") if db.has_table("player_games") else pd.DataFrame()
    )
    # who was missing in past games (to learn how much it matters) and who's out next (injury report)
    missing = availability.team_missing(availability.past_absences(pg_all, tg_all)) if len(pg_all) else None
    missing_next = (
        availability.team_missing(availability.upcoming_absences(pg_all, tg_all, db.injuries_latest()))
        if len(pg_all)
        else None
    )
    wc, mc, _ = predict.train(tg_all, missing)
    bt = predict.backtest(tg_all, missing=missing)
    sid = db.season_id(season)
    sched = db.schedule(season)
    up = predict.upcoming_rows(sched, tg_all, sid, missing_next)
    live = predict.grade_live(db.predictions_log(), tg_all)
    cal = predict.calibration_fit(live)  # None until 200 live games are graded
    if len(up):
        up["P_RAW"] = predict.win_chance(up, wc)
        up["P_HOME"] = predict.apply_calibration(up["P_RAW"], cal)
        up["PRED_MARGIN"] = predict.margin(up, mc)
        up["PROJ_HOME"], up["PROJ_AWAY"] = predict.projected_scores(up, up["PRED_MARGIN"])
    outlook, wins, teams = (None, None, None)
    if len(sched) and (tg_all["SEASON_ID"] == sid).any():
        outlook, wins, teams = season_sim.simulate(tg_all, sched, sid, wc, missing=missing_next)
    return dict(
        win=wc,
        margin=mc,
        backtest=bt,
        summary=predict.summarize(bt),
        upcoming=up,
        outlook=outlook,
        sim_wins=wins,
        sim_teams=teams,
        live=live,
        cal=cal,
        season_log=db.season_log(),
    )


@st.cache_data(show_spinner="Projecting player stat lines...")
def load_props(season):
    """Prop projections for upcoming games, the walk-forward track record, injuries and market lines."""
    if not db.has_table("player_games"):
        return None
    # props only ever look at the latest season, so only load that (the full history is slow and unneeded)
    latest = db.seasons()[0]
    pg_all = db.player_games(latest)
    tg_all = db.team_games_all(latest)
    if pg_all.empty:
        return None
    spread = projections.load_spread()
    # the season-long test is run by update.py and saved; re-running it here made Props slow to open
    summary, n_tested, trained_at = projections.load_report()
    inj = db.injuries_latest()
    games = projections.next_games(db.schedule(season))
    # each game's newest saved pick (update.py writes them), for the blowout cut; none saved yet = no cut
    log = db.predictions_log()
    margins = (
        log.sort_values("made_at").drop_duplicates("GAME_ID", keep="last").set_index("GAME_ID")["PRED_MARGIN"]
        if len(log)
        else None
    )
    up = projections.upcoming(pg_all, tg_all, games, inj, margins=margins) if len(games) else pd.DataFrame()
    lines_ = db.lines()
    cmp_ = pd.DataFrame()
    if len(lines_) and len(up):
        import odds

        cmp_ = projections.compare_to_lines(up, odds.latest_props(lines_), spread)
    graded = projections.grade_vs_market(
        db.projections_log(),
        db.read("SELECT * FROM lines") if db.has_table("lines") else pd.DataFrame(),
        pg_all,
        spread,
    )
    return dict(
        n_tested=n_tested,
        trained_at=trained_at,
        summary=summary,
        spread=spread,
        injuries=inj,
        games=games,
        upcoming=up,
        lines=lines_,
        compare=cmp_,
        player_games=pg_all,
        graded=graded,
    )


def standings(ag, ratings):
    """W-L, games back, net rating, last 10 and streak for every team."""
    rows = []
    for t, g in ag.sort_values("GAME_DATE").groupby("TEAM_ABBREVIATION"):
        wl = g["WL"].tolist()
        streak_len = 1
        while streak_len < len(wl) and wl[-streak_len - 1] == wl[-1]:
            streak_len += 1
        last10 = wl[-10:]
        rows.append(
            {
                "Team": t,
                "Conf": CONFERENCE.get(t, "?"),
                "W": wl.count("W"),
                "L": wl.count("L"),
                "Last 10": f"{last10.count('W')}-{last10.count('L')}",
                "Streak": f"{wl[-1]}{streak_len}" if wl else "-",
                "Net": ratings.loc[t, "NET"] if t in ratings.index else None,
            }
        )
    st_ = pd.DataFrame(rows)
    st_["PCT"] = st_["W"] / (st_["W"] + st_["L"])
    out = []
    for _conf, c in st_.groupby("Conf"):
        c = c.sort_values(["PCT", "W"], ascending=False).copy()
        lead = c.iloc[0]
        c["GB"] = ((lead["W"] - c["W"]) + (c["L"] - lead["L"])) / 2
        c.insert(0, "#", range(1, len(c) + 1))
        out.append(c)
    return pd.concat(out)


@st.cache_data(show_spinner="Working out who drives the team...")
def team_on_off(team, season):
    T_ = load_team(team, season)
    if T_["pbp"] is None or not len(T_["pbp"]) or T_["lineups"] is None:
        return pd.DataFrame()
    return on_off_all(T_["pbp"], T_["lineups"], team)


def roster_now(team, season):
    """Who's on the team today (player ids), or None for a past season."""
    if season != db.seasons()[0] or not db.has_table("players"):
        return None
    return set(db.read("SELECT PERSON_ID FROM players WHERE TEAM_ABBREVIATION = ?", (team,))["PERSON_ID"]) or None


def lineups_used(team, season, now, n=6):
    """A team's most used lineups. `now` (from roster_now) leaves out the ones with a player who's gone."""
    T_ = load_team(team, season)
    if T_["lu_season"] is None:
        return pd.DataFrame()
    five = T_["lineups"].drop_duplicates("LINEUP")
    five = five[five["complete"]]  # the play-by-play doesn't always show all five
    if now:
        five = five[five["LINEUP_IDS"].map(now.issuperset)]
    lu = T_["lu_season"]
    lu = lu[lu["LINEUP"].isin(five["LINEUP"])]
    return lu.sort_values("MIN", ascending=False).head(n)[["LINEUP", "MIN", "POSS", "OFF_RTG", "DEF_RTG", "NET_RTG"]]


def go_to_plays(pt, team, now, n=8):
    """One row per main player: the three plays they finish most, as 'Spot up 38% (1.08)'."""
    ppl = pt[pt["LEVEL"] == "player"]
    ppl = ppl[ppl["PLAYER_ID"].isin(now) if now else ppl["TEAM_ABBREVIATION"] == team]
    if ppl.empty:
        return pd.DataFrame()
    ppl = ppl.assign(PLAY=play_name(ppl["PLAY_TYPE"]), ALL=ppl["POSS"] / ppl["POSS_PCT"])
    # a player traded during the season has a row per team: add them up
    every = ppl.sort_values("POSS").groupby(["PLAYER_ID", "TEAM_ABBREVIATION"])["ALL"].last().groupby("PLAYER_ID").sum()
    rows = []
    for pid in every.sort_values(ascending=False).head(n).index:
        mine = ppl[ppl["PLAYER_ID"] == pid]
        top = mine.groupby("PLAY")[["POSS", "PTS"]].sum().sort_values("POSS", ascending=False).head(3)
        plays = [f"{p} {r.POSS / every[pid]:.0%} ({r.PTS / r.POSS:.2f})" for p, r in top.iterrows()]
        plays += ["-"] * (3 - len(plays))
        rows.append([mine["PLAYER_NAME"].iloc[0], round(every[pid]), *plays])
    return pd.DataFrame(rows, columns=["Player", "Poss.", "Most", "Second", "Third"])


def game_net_ratings(all_games, team):
    """One row per game for `team`: points per 100 possessions scored minus allowed."""
    ag = all_games.copy()
    ag["POSS"] = ag["FGA"] - ag["OREB"] + ag["TOV"] + 0.44 * ag["FTA"]
    opp = ag[["GAME_ID", "TEAM_ID", "PTS", "POSS"]].rename(columns={"TEAM_ID": "OID", "PTS": "OPTS", "POSS": "OPOSS"})
    m = ag[ag["TEAM_ABBREVIATION"] == team].merge(opp, on="GAME_ID")
    m = m[m["TEAM_ID"] != m["OID"]].sort_values("GAME_DATE")
    return m


def schedule_strength(all_games, ratings, sched, team):
    """Average net rating of opponents faced so far and still to play, with ranks (1 = toughest)."""
    net = ratings["NET"]
    ag = all_games.copy()
    ag["OPP"] = np.where(
        ag["MATCHUP"].str[:3] == ag["TEAM_ABBREVIATION"], ag["MATCHUP"].str[-3:], ag["MATCHUP"].str[:3]
    )
    played = ag.assign(OPP_NET=ag["OPP"].map(net)).groupby("TEAM_ABBREVIATION")["OPP_NET"].mean()
    left = pd.Series(dtype=float)
    if sched is not None and len(sched) and "homeTeam_teamTricode" in sched:
        up = sched[
            sched["gameId"].astype(str).str.startswith("002")
            & ~sched["gameId"].astype(str).isin(set(all_games["GAME_ID"].astype(str)))
        ]
        long = pd.concat(  # empty once the season is over
            [
                up[["homeTeam_teamTricode", "awayTeam_teamTricode"]].set_axis(["T", "O"], axis=1),
                up[["awayTeam_teamTricode", "homeTeam_teamTricode"]].set_axis(["T", "O"], axis=1),
            ]
        )
        if len(long):
            left = long.assign(OPP_NET=long["O"].map(net)).groupby("T")["OPP_NET"].mean()
    return {
        "played": played.get(team, np.nan),
        "played_rank": int(played.rank(ascending=False).get(team, 0)),
        "left": left.get(team, np.nan),
        "left_rank": int(left.rank(ascending=False).get(team, 0)) if len(left) else 0,
        "n_teams": len(played),
    }


def rank_words(rank, n):
    """#3 of 30 -> '3rd toughest'; #28 of 30 -> '3rd easiest'. Easier to read than '#28 toughest'."""
    k, word = (rank, "toughest") if rank <= n / 2 else (n - rank + 1, "easiest")
    suffix = "th" if 10 <= k % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(k % 10, "th")
    return f"{k}{suffix} {word}" if k > 1 else word


def four_factors(row, opp):
    """Dean Oliver's Four Factors for one team-game (row) against its opponent's row."""
    poss = row["FGA"] - row["OREB"] + row["TOV"] + 0.44 * row["FTA"]
    return {
        "Shooting (eFG%)": (row["FGM"] + 0.5 * row["FG3M"]) / row["FGA"],
        "Turnovers (per 100 poss.)": row["TOV"] / poss * 100,
        "Offensive rebound %": row["OREB"] / (row["OREB"] + opp["DREB"]),
        "Free throws (FTM per FGA)": row["FTM"] / row["FGA"],
    }


def shot_quality(shots, league_zone):
    """Points expected from where the shots came from (league FG% by zone) vs. points actually scored."""
    if shots is None or shots.empty or league_zone is None:
        return None
    exp = (shots["SHOT_ZONE_BASIC"].map(league_zone).fillna(shots["SHOT_MADE_FLAG"].mean()) * shots["VALUE"]).sum()
    act = (shots["SHOT_MADE_FLAG"] * shots["VALUE"]).sum()
    return {"expected": float(exp), "actual": float(act), "shots": len(shots)}


def games_left(sched):
    """Are there regular-season games still to play?"""
    if sched.empty or "gameStatus" not in sched:
        return False
    return bool(((sched["gameStatus"].astype(int) == 1) & sched["gameId"].astype(str).str.startswith("002")).any())


def injury_note(r):
    """Regulars on the injury report (out, doubtful or questionable) who'd be a real loss, for one upcoming game."""
    sides = [(r["AWAY_TEAM"], r["AWAY_OUT"], r["AWAY_MISSING"]), (r["HOME_TEAM"], r["HOME_OUT"], r["HOME_MISSING"])]
    return ". ".join(f"{t} injuries: {names}" for t, names, value in sides if names and value >= 3)


@st.cache_data(show_spinner=False, ttl=3600)
def load_careers():
    return db.careers()


@st.cache_data(show_spinner=False, ttl=3600)
def load_all_time(stat):
    """The all-time list for one stat (metrics.all_time), always with the newest season's pace."""
    return all_time(load_careers(), db.player_games(SEASONS[0]), stat)


def career_years(df):
    """'2003-27' for each player: first season's start to last season's end."""
    start, end = df["FROM_YEAR"], df["TO_YEAR"] + 1
    text = start.map("{:.0f}".format) + "-" + (end % 100).map("{:02.0f}".format)
    return text.where(start.notna() & end.notna(), "")


def career_table(careers, ids):
    """Careers side by side: averages first, then totals with the all-time place."""
    rows, c = {}, careers.set_index("PLAYER_ID").loc[ids]
    games = c["GP"]
    rows["Years"] = career_years(c)
    per_game = {
        "PTS": "Points",
        "REB": "Rebounds",
        "AST": "Assists",
        "STL": "Steals",
        "BLK": "Blocks",
        "FG3M": "Threes",
    }
    for stat, label in per_game.items():
        rows[f"{label} a game"] = (c[stat] / games).map(lambda v: "-" if pd.isna(v) else f"{v:.1f}")
    rows["True shooting"] = c["TS_PCT"].map(lambda v: "-" if pd.isna(v) else f"{v:.1%}")
    for stat, label in ALL_TIME.items():
        place = load_all_time(stat).set_index("PLAYER_ID")["PLACE"]
        rows[f"{label}, total"] = [
            "-" if pd.isna(v) else f"{v:,.0f}" + (f" ({ui.ordinal(int(place[i]))})" if i in place.index else "")
            for i, v in c[stat].items()
        ]
    return pd.DataFrame({k: list(v) for k, v in rows.items()}, index=c["PLAYER_NAME"]).T.rename_axis("")


def short_date(d):
    """'2026-12-18' -> 'Dec 18'"""
    return f"{pd.to_datetime(d):%b %d}"


def friendly_day(d):
    """Tonight / Tomorrow / Sun Dec 20: how people talk about game days."""
    today = date.today()
    if d == today:
        return "Tonight"
    if (d - today).days == 1:
        return "Tomorrow"
    return f"{d:%a %b} {d.day}"


def per_game(pg):
    """Per-game averages from box score lines."""
    g = (
        pg.groupby(["PLAYER_ID", "PLAYER_NAME"])
        .agg(
            TEAM=("TEAM_ABBREVIATION", "last"),
            GP=("GAME_ID", "nunique"),
            **{c: (c, "mean") for c in ["MIN", "PTS", "REB", "AST", "STL", "BLK", "TOV", "FG3M"]},
            FGM=("FGM", "sum"),
            FGA=("FGA", "sum"),
            FG3M_T=("FG3M", "sum"),
            FG3A=("FG3A", "sum"),
            FTM=("FTM", "sum"),
            FTA=("FTA", "sum"),
        )
        .reset_index()
    )
    g["FG%"] = g["FGM"] / g["FGA"].replace(0, float("nan"))
    g["3P%"] = g["FG3M_T"] / g["FG3A"].replace(0, float("nan"))
    g["FT%"] = g["FTM"] / g["FTA"].replace(0, float("nan"))
    g["TS%"] = (g["PTS"] * g["GP"]) / (2 * (g["FGA"] + 0.44 * g["FTA"])).replace(0, float("nan"))
    return g


@st.cache_data(show_spinner="Loading player...")
def load_player_history(player_id):
    s = _prep_shots(db.player_shots(player_id))
    if s.empty:
        return s
    s["SEASON"] = s["GAME_ID"].str[3:5].map(lambda y: f"20{y}-{int(y) + 1:02d}")
    return s


def refresh_data():
    """Run the collector for the current season, then reload everything. False = one was already running."""
    import update

    finished = update.main()
    st.cache_data.clear()
    return finished


@st.cache_resource
def loaded_version():
    """Remembers which update the cached numbers came from (shared by every open window)."""
    return {"stamp": db.last_update()}


def reload_if_updated():
    """The morning update runs outside the app. When it finishes, drop the old numbers."""
    seen, now = loaded_version(), db.last_update()
    if seen["stamp"] != now:
        st.cache_data.clear()
        seen["stamp"] = now


# ---------------------------------------------------------------------------
# Court + tables
# ---------------------------------------------------------------------------


def _arc(cx, cy, r, start_deg, end_deg, steps=60):
    pts = []
    for i in range(steps + 1):
        a = math.radians(start_deg + (end_deg - start_deg) * i / steps)
        pts.append(f"{cx + r * math.cos(a):.1f},{cy + r * math.sin(a):.1f}")
    return "M " + " L ".join(pts)


def court_shapes(xref="x", yref="y"):
    line = dict(color="#5b6775", width=1.5)
    shapes = [
        dict(type="rect", x0=-250, y0=-47.5, x1=250, y1=422.5, line=line),  # boundary
        dict(type="rect", x0=-80, y0=-47.5, x1=80, y1=142.5, line=line),  # paint
        dict(type="rect", x0=-60, y0=-47.5, x1=60, y1=142.5, line=line),  # inner paint
        dict(type="line", x0=-30, y0=-7.5, x1=30, y1=-7.5, line=line),  # backboard
        dict(type="circle", x0=-7.5, y0=-7.5, x1=7.5, y1=7.5, line=line),  # hoop
        dict(type="line", x0=-220, y0=-47.5, x1=-220, y1=92.5, line=line),  # corner three
        dict(type="line", x0=220, y0=-47.5, x1=220, y1=92.5, line=line),  # corner three
        dict(type="path", path=_arc(0, 0, 237.5, 22, 158), line=line),  # three-point arc
        dict(type="path", path=_arc(0, 0, 40, 0, 180), line=line),  # restricted area
        dict(type="path", path=_arc(0, 142.5, 60, 0, 180), line=line),  # free throw circle
        dict(type="path", path=_arc(0, 422.5, 60, 180, 360), line=line),  # center circle
    ]
    return [dict(sh, xref=xref, yref=yref) for sh in shapes]


def court_figure(height=620):
    shapes = court_shapes()
    fig = go.Figure()
    fig.update_layout(
        shapes=shapes,
        height=height,
        margin=dict(l=10, r=10, t=10, b=10),
        xaxis=dict(range=[-255, 255], visible=False),
        yaxis=dict(range=[-52, 427], visible=False, scaleanchor="x"),
        plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", y=1.02, x=0),
    )
    return fig


def shot_chart(df, height=620):
    fig = court_figure(height)
    df = df.copy()
    if "ASSISTER" not in df:
        df["ASSISTER"] = None
    for made, name, color, symbol in [(0, "Miss", RED, "x"), (1, "Make", GREEN, "circle")]:
        part = df[df["SHOT_MADE_FLAG"] == made]
        fig.add_trace(
            go.Scatter(
                x=part["LOC_X"],
                y=part["LOC_Y"],
                mode="markers",
                name=name,
                marker=dict(color=color, symbol=symbol, size=7, opacity=0.65),
                customdata=part[
                    ["PLAYER_NAME", "ACTION_TYPE", "SHOT_DISTANCE", "GAME_DATE", "PERIOD", "ASSISTER"]
                ].fillna("-"),
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>%{customdata[1]}, %{customdata[2]} ft<br>"
                    "%{customdata[3]}, Q%{customdata[4]}<br>Assist: %{customdata[5]}<extra></extra>"
                ),
            )
        )
    return fig


HEX = 20  # distance between hexagon centers, in tenths of a foot


def hex_bins(df, league_zone):
    """Group shots into hexagons: center, makes, attempts, and makes expected from a league-average shooter."""
    x, y = df["LOC_X"].to_numpy(float), df["LOC_Y"].to_numpy(float)
    tall = HEX * math.sqrt(3)
    # a hexagon grid is two square-cornered grids, the second shifted by half a step: take the nearer center
    grids = [
        (np.round((x - dx) / HEX) * HEX + dx, np.round((y - dy) / tall) * tall + dy)
        for dx, dy in [(0, 0), (HEX / 2, tall / 2)]
    ]
    away = [(x - gx) ** 2 + (y - gy) ** 2 for gx, gy in grids]
    second = away[1] < away[0]
    return (
        pd.DataFrame(
            {
                "X": np.where(second, grids[1][0], grids[0][0]).round(3),
                "Y": np.where(second, grids[1][1], grids[0][1]).round(3),
                "MADE": df["SHOT_MADE_FLAG"].to_numpy(float),
                "EXPECTED": df["SHOT_ZONE_BASIC"].map(league_zone).to_numpy(float),
            }
        )
        .groupby(["X", "Y"])
        .agg(ATT=("MADE", "size"), MADE=("MADE", "sum"), EXPECTED=("EXPECTED", "sum"))
        .reset_index()
    )


def heat_map(df, league_zone, height=620, defense=False):
    """Bigger hexagon = more shots from there. Color = FG% against the league's from the same zone."""
    fig = court_figure(height)
    h = hex_bins(df, league_zone)
    h = h[h["Y"] <= 422.5]  # heaves from the other half
    # one hexagon is a handful of shots, mostly luck: blend in the ones around it (near ones count most), and
    # + 15 average shots, so a few makes can't light up a quiet spot
    far = (h["X"].to_numpy()[:, None] - h["X"].to_numpy()) ** 2 + (h["Y"].to_numpy()[:, None] - h["Y"].to_numpy()) ** 2
    near = np.exp(-far / (2 * (1.5 * HEX) ** 2))
    diff = near @ (h["MADE"] - h["EXPECTED"]).to_numpy() / (near @ h["ATT"].to_numpy() + 15)
    full = max(h["ATT"].quantile(0.95), 3) if len(h) else 1  # this many shots fill the hexagon
    size = HEX * (0.3 + 0.7 * np.sqrt((h["ATT"] / full).clip(upper=1)))
    bad, good = (GREEN, RED) if defense else (RED, GREEN)
    fig.add_trace(
        go.Scatter(
            x=h["X"],
            y=h["Y"],
            mode="markers",
            showlegend=False,
            marker=dict(
                symbol="hexagon",
                size=size * (0.7 if PHONE else 1.05),  # the court is about this many pixels per unit
                color=diff,
                cmin=-0.12,
                cmax=0.12,
                colorscale=[[0, bad], [0.5, "#4b5664"], [1, good]],
                line=dict(width=0),
            ),
            customdata=np.column_stack([h["MADE"], h["ATT"], h["MADE"] / h["ATT"], h["EXPECTED"] / h["ATT"]]),
            hovertemplate=(
                "<b>%{customdata[0]:.0f} of %{customdata[1]:.0f}</b> (%{customdata[2]:.0%})<br>"
                "League from this zone: %{customdata[3]:.0%}<extra></extra>"
            ),
        )
    )
    return fig


def shots_view(df, league_zone, key, height=620, defense=False):
    """The shot chart, with a switch to the heat map when there are league numbers to compare with."""
    look = "Every shot"
    if league_zone is not None:
        look = st.segmented_control(
            "Chart",
            ["Every shot", "Heat map"],
            default=look,
            required=True,
            key=f"{key}_look",
            label_visibility="collapsed",
        )
    if look == "Every shot":
        show(shot_chart(df, height), key)
        return
    show(heat_map(df, league_zone, height, defense), f"{key}_heat")
    better = "opponents shooting worse" if defense else "better"
    st.caption(
        f"Bigger = more shots from that spot. Green = {better} than the league from that zone, red = the opposite. "
        "Color blends in the shots right around each spot, and stays gray where there are few."
    )


BRAND = "NBA Lab · github.com/dlj135/nba-analytics"


def show(fig, key, filename=None, brand=True):
    """Show a chart with a branded, high-res PNG download (the camera icon in its toolbar)."""
    if brand:
        fig.add_annotation(
            text="NBA Lab",
            xref="paper",
            yref="paper",
            x=1,
            y=1.0,
            xanchor="right",
            yanchor="bottom",
            showarrow=False,
            font=dict(size=10, color="#999"),
        )
    top = fig.layout.margin.t if fig.layout.margin and fig.layout.margin.t is not None else 30
    fig.update_layout(margin=dict(t=max(top, 30)))
    if PHONE:
        # a finger on a chart should scroll the page, not zoom the chart
        fig.update_layout(dragmode=False, title_font_size=15)
        fig.update_xaxes(fixedrange=True)
        fig.update_yaxes(fixedrange=True)
        if fig.layout.yaxis.scaleanchor:  # a court: its height follows the width, so don't leave empty space
            fig.update_layout(height=390)
        elif fig.layout.legend.orientation is None:
            fig.update_layout(legend=dict(orientation="h", y=-0.2))
    name = filename or f"nba-lab_{key}"
    st.plotly_chart(
        fig,
        width="stretch",
        key=key,
        theme=None,  # use our chart template, not Streamlit's
        config={
            "displaylogo": False,
            "displayModeBar": False if PHONE else "hover",
            "toImageButtonOptions": {"format": "png", "scale": 2, "filename": re.sub(r"[^A-Za-z0-9_-]+", "_", name)},
        },
    )


def zone_table(df, league_zone=None, defense=False):
    """Shots by zone. With league numbers: league FG% and the difference."""
    z = df.groupby("SHOT_ZONE_BASIC").agg(
        att=("SHOT_MADE_FLAG", "size"),
        made=("SHOT_MADE_FLAG", "sum"),
        value=("VALUE", "first"),
    )
    z["FG%"] = z["made"] / z["att"]
    z["Pts/shot"] = z["FG%"] * z["value"]
    z["Share"] = z["att"] / z["att"].sum()
    fmt = {"FG%": "{:.1%}", "Pts/shot": "{:.2f}", "Share": "{:.1%}"}
    if league_zone is not None:
        z["League FG%"] = league_zone
        z["vs League"] = z["FG%"] - z["League FG%"]
        fmt |= {"League FG%": "{:.1%}", "vs League": "{:+.1%}"}
    z = z.drop(columns=["value", "made"]).sort_values("att", ascending=False)
    z = z.rename(columns={"att": "Shots"}, index=ui.ZONE_NAMES).rename_axis("Zone")
    # most useful first: these tables sit beside a chart, and narrow screens cut off the last columns
    order = ["Shots", "FG%", "vs League", "Pts/shot", "Share", "League FG%"]
    z = z[[c for c in order if c in z]]
    cmap = ui.DIVERGE_R if defense else ui.DIVERGE
    styled = z.style.format(fmt, na_rep="-").background_gradient(subset=["Pts/shot"], cmap=cmap, vmin=0.7, vmax=1.4)
    if "vs League" in z:
        styled = styled.background_gradient(subset=["vs League"], cmap=cmap, vmin=-0.08, vmax=0.08)
    return styled


def shooting_line(df):
    threes = df[df["VALUE"] == 3]
    efg = (df["SHOT_MADE_FLAG"].sum() + 0.5 * threes["SHOT_MADE_FLAG"].sum()) / max(len(df), 1)
    return dict(
        FGA=len(df),
        FG=df["SHOT_MADE_FLAG"].mean() if len(df) else float("nan"),
        FG3A=len(threes),
        FG3=threes["SHOT_MADE_FLAG"].mean() if len(threes) else float("nan"),
        EFG=efg,
        PPS=(df["SHOT_MADE_FLAG"] * df["VALUE"]).mean() if len(df) else float("nan"),
    )


def player_card(df, name, team_name, season, sl, pct, league_zone):
    """One shareable image: shot chart on the left, zone efficiency vs. league on the right."""
    fig = make_subplots(
        rows=1,
        cols=2,
        column_widths=[0.56, 0.44],
        horizontal_spacing=0.08,
        subplot_titles=("Every shot", "FG% by zone vs. league"),
    )
    for made, label, color, symbol in [(0, "Miss", RED, "x"), (1, "Make", GREEN, "circle")]:
        part = df[df["SHOT_MADE_FLAG"] == made]
        fig.add_trace(
            go.Scatter(
                x=part["LOC_X"],
                y=part["LOC_Y"],
                mode="markers",
                name=label,
                marker=dict(color=color, symbol=symbol, size=6, opacity=0.6),
                hoverinfo="skip",
            ),
            row=1,
            col=1,
        )
    fig.update_layout(shapes=court_shapes("x", "y"))
    fig.update_xaxes(range=[-255, 255], visible=False, row=1, col=1)
    fig.update_yaxes(range=[-52, 427], visible=False, scaleanchor="x", row=1, col=1)

    order = [
        "Restricted Area",
        "In The Paint (Non-RA)",
        "Mid-Range",
        "Left Corner 3",
        "Right Corner 3",
        "Above the Break 3",
    ]
    z = df.groupby("SHOT_ZONE_BASIC")["SHOT_MADE_FLAG"].agg(["size", "mean"]).reindex(order).dropna()
    lg = league_zone.reindex(z.index) if league_zone is not None else None
    colors = [GREEN if lg is None or m >= lz else RED for m, lz in zip(z["mean"], lg if lg is not None else z["mean"])]
    fig.add_trace(
        go.Bar(
            y=z.index,
            x=z["mean"],
            orientation="h",
            marker_color=colors,
            showlegend=False,
            text=[f"{m:.0%} ({int(n)} shots)" for m, n in zip(z["mean"], z["size"])],
            textposition="inside",
            insidetextanchor="start",
            textfont=dict(color="white", size=13),
            hoverinfo="skip",
        ),
        row=1,
        col=2,
    )
    if lg is not None:
        fig.add_trace(
            go.Scatter(
                y=z.index,
                x=lg,
                mode="markers",
                name="League avg",
                marker=dict(symbol="line-ns", size=16, line=dict(width=3, color=INK)),
                hoverinfo="skip",
            ),
            row=1,
            col=2,
        )
    fig.update_xaxes(range=[0, 0.9], tickformat=".0%", row=1, col=2)
    fig.update_yaxes(autorange="reversed", row=1, col=2)

    pct_txt = f" · eFG% better than {pct:.0%} of high-volume shooters" if pct is not None else ""
    fig.update_layout(
        title=dict(
            text=f"<b>{name}</b> · {team_name} · {season}<br>"
            f"<span style='font-size:14px'>{sl['FGA']} shots · {sl['FG']:.1%} FG · "
            f"{sl['FG3']:.1%} 3P · {sl['EFG']:.1%} eFG · {sl['PPS']:.2f} pts/shot{pct_txt}</span>",
            x=0.01,
            font=dict(size=22),
        ),
        height=620,
        margin=dict(t=110, l=20, r=40, b=40),
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="#0f1318",
        legend=dict(orientation="h", y=-0.03, x=0.0),
    )
    fig.add_annotation(
        text=BRAND,
        xref="paper",
        yref="paper",
        x=1,
        y=-0.06,
        xanchor="right",
        yanchor="top",
        showarrow=False,
        font=dict(size=11, color="#999"),
    )
    return fig


def recap(game, flow, gpbp, team, games_season, lineup_game, gwp=None):
    """Plain-English bullets about one game, built from the numbers."""
    lines = []
    opp_pts = int(game["PTS"] - game["PLUS_MINUS"])
    opp = game["OPP"]
    won = game["WL"] == "W"
    lines.append(f"**{'Won' if won else 'Lost'} {game['PTS']}-{opp_pts}** {'vs.' if game['HOME'] else 'at'} {opp}.")

    # comeback / blown lead
    low, high = flow["MARGIN"].min(), flow["MARGIN"].max()
    lowest_wp = gwp["WP"].min() if gwp is not None and len(gwp) else None
    highest_wp = gwp["WP"].max() if gwp is not None and len(gwp) else None
    if won and (low <= -8 or (lowest_wp is not None and lowest_wp < 0.2)):
        extra = f", with only a {lowest_wp:.0%} chance to win at their low point" if lowest_wp is not None else ""
        lines.append(f"🔄 **Comeback:** came back from down {abs(low):.0f}{extra}.")
    if not won and (high >= 8 or (highest_wp is not None and highest_wp > 0.8)):
        extra = f", with a {highest_wp:.0%} chance to win at their high point" if highest_wp is not None else ""
        lines.append(f"😬 **Blown lead:** were up {max(high, 0):.0f}{extra}.")
    signs = flow["MARGIN"].apply(lambda m: (m > 0) - (m < 0))
    signs = signs[signs != 0]
    changes = int((signs != signs.shift()).sum() - 1) if len(signs) else 0
    if changes >= 8:
        lines.append(f"🎢 **Back and forth:** {changes} lead changes.")

    # biggest run
    best = (0, 0, None, None)  # (pts, allowed, who, period)
    run_us = run_them = 0
    start_period = None
    prev_us = prev_them = 0
    for r in flow.itertuples():
        d_us, d_them = r.US - prev_us, r.THEM - prev_them
        prev_us, prev_them = r.US, r.THEM
        if d_us > 0 and d_them == 0:
            if run_us == 0:
                start_period = r.period
            run_us += d_us
            run_them = 0
            if run_us > best[0]:
                best = (run_us, 0, team, start_period)
        elif d_them > 0 and d_us == 0:
            if run_them == 0:
                start_period = r.period
            run_them += d_them
            run_us = 0
            if run_them > best[0]:
                best = (run_them, 0, opp, start_period)
    if best[0] >= 8:
        lines.append(f"🔥 **Biggest run:** {best[2]} went on a {best[0]:.0f}-0 run in Q{best[3]}.")

    # top scorers (from the running point totals in play-by-play descriptions)
    pts = gpbp.assign(P=gpbp["description"].str.extract(r"\((\d+) PTS\)")[0].astype(float))
    pts = pts.dropna(subset=["P"]).groupby(["teamTricode", "playerName"])["P"].max().reset_index()
    ours = pts[pts["teamTricode"] == team].sort_values("P", ascending=False).head(3)
    theirs = pts[pts["teamTricode"] != team].sort_values("P", ascending=False).head(1)
    if len(ours):
        lines.append(
            "🏀 **Leading scorers:** "
            + ", ".join(f"{r.playerName} {r.P:.0f}" for r in ours.itertuples())
            + (f". {opp}'s best: {theirs.iloc[0]['playerName']} {theirs.iloc[0]['P']:.0f}." if len(theirs) else ".")
        )

    # stat of the night: which team stat was furthest from the season norm
    best_stat, best_z = None, 0
    for col, label, fmt, good_high in [
        ("FG3_PCT", "3-point shooting", "{:.1%}", True),
        ("FG_PCT", "FG%", "{:.1%}", True),
        ("TOV", "turnovers", "{:.0f}", False),
        ("AST", "assists", "{:.0f}", True),
        ("REB", "rebounds", "{:.0f}", True),
        ("FG3A", "3-point attempts", "{:.0f}", True),
    ]:
        mu, sd = games_season[col].mean(), games_season[col].std()
        if sd and sd > 0:
            z = (game[col] - mu) / sd
            if abs(z) > abs(best_z):
                best_z, best_stat = z, (label, fmt.format(game[col]), fmt.format(mu), z, good_high)
    if best_stat and abs(best_z) >= 1:
        label, val, avg, z, good_high = best_stat
        direction = "way above" if z > 0 else "way below"
        lines.append(f"📊 **Stat of the night:** {label}: {val}, {direction} their season average of {avg}.")

    # best lineup stint
    if lineup_game is not None and len(lineup_game):
        lg_ = lineup_game[lineup_game["MIN"] >= 3].sort_values("PLUS_MINUS", ascending=False)
        if len(lg_) and lg_.iloc[0]["PLUS_MINUS"] > 0:
            b = lg_.iloc[0]
            lines.append(f"👥 **Best lineup:** {b['LINEUP']}: {b['PLUS_MINUS']:+.0f} in {b['MIN']:.0f} minutes.")
    return lines


def small_sample(n, limit=100):
    if n < limit:
        st.caption(f"Only {n} shots: small sample, don't read too much into it.")


def need_pbp(T):
    if not T["has_pbp"]:
        st.info(
            "This needs play-by-play for this team and season. Run `python update.py` "
            "(or `python update.py --season YYYY-YY` for a past season) to pull it."
        )
        return True
    return False


# ---------------------------------------------------------------------------
# Sidebar: season, team, situation
# ---------------------------------------------------------------------------

if not db.DB_PATH.exists():
    st.error("No database yet. Run `python update.py` in Terminal first.")
    st.stop()

reload_if_updated()

# ---------- Navigation: grouped menu in the sidebar ----------
# Only the open page runs, so the app stays fast as pages get added.
PAGES = {
    "League": [
        ("home", "Home"),
        ("ask", "Ask a question"),
        ("pred", "Games & picks"),
        ("props", "Props"),
        ("race", "Playoff race"),
        ("awards", "Awards"),
        ("salaries", "Salaries"),
        ("draft", "Draft"),
        ("moves", "Transactions"),
        ("fantasy", "Fantasy"),
    ],
    "Teams": [
        ("season", "Overview"),
        ("game", "Game recaps"),
        ("shots", "Shots"),
        ("lineups", "Lineups"),
        ("schemes", "Schemes"),
        ("scout", "Scouting"),
        ("defense", "Defense"),
        ("roster", "Roster"),
    ],
    "Players": [("player", "Player pages"), ("compare", "Compare"), ("alltime", "All-time")],
    "Learn": [("record", "Track record"), ("glossary", "Glossary")],
}
TEAM_PAGES = [k for k, _ in PAGES["Teams"]]  # the only pages with a team picker
CLUTCH_PAGES = ["shots", "lineups", "roster"]
# not in the menu, but open by address (?page=video): video stays behind the scenes, this is for checking the tracker
HIDDEN_PAGES = {"video": "Video lab"}
PAGE_NAMES = {k: v for items in PAGES.values() for k, v in items} | HIDDEN_PAGES
if "page" not in st.session_state:
    st.session_state.page = st.query_params.get("page", "home")
if st.session_state.page not in PAGE_NAMES:
    st.session_state.page = "home"


def go_to(page):
    st.session_state.page = page
    st.session_state.nav = st.session_state.get("nav", 0) + 1


def team_picker(key, label="Team"):
    """
    Choose a team, on the page itself. The choice is remembered in st.session_state.team, so
    every team page opens on the same one (Streamlit forgets a box once its page is closed).
    """

    def remember():
        st.session_state.team = st.session_state[key]

    names = {abbr: name for abbr, (_, name) in TEAMS.items()}
    st.session_state[key] = st.session_state.team
    return st.selectbox(
        label,
        sorted(names, key=names.get),
        format_func=names.get,
        key=key,
        on_change=remember,
        label_visibility="collapsed",
    )


def team_filter(key):
    """For league pages: narrow a list to one team. None = all teams."""
    names = {abbr: name for abbr, (_, name) in TEAMS.items()}
    return st.selectbox(
        "Team",
        sorted(names, key=names.get),
        index=None,
        format_func=names.get,
        key=key,
        placeholder="All teams",
        label_visibility="collapsed",
    )


@st.cache_data
def search_options(season):
    """What the search box knows: every team, then every player (most shots first)."""
    out = {("team", abbr): name for abbr, (_, name) in sorted(db.teams_in(season).items(), key=lambda t: t[1][1])}
    for r in db.players_in(season).drop_duplicates("PLAYER_ID").itertuples():
        out["player", r.PLAYER_ID] = f"{r.PLAYER_NAME} · {r.TEAM_NAME}"
    return out


def open_result():
    """Jump to whatever was picked in the search box, then empty the box."""
    pick = st.session_state.search
    st.session_state.search = None
    if pick is None:
        return
    kind, which = pick
    if kind == "team":
        st.session_state.team = which
        go_to("season")
    else:
        st.session_state.player = which
        go_to("player")


with st.sidebar:
    st.markdown(
        "<div style='font-family:Space Grotesk,Inter,sans-serif;font-size:24px;font-weight:700;"
        "letter-spacing:-0.02em;margin-bottom:6px'>NBA Lab</div>",
        unsafe_allow_html=True,
    )
    SEASONS = db.seasons()
    search_spot = st.container()  # shown first, but it needs the season picked below
    season = st.selectbox(
        "Season", SEASONS, label_visibility="collapsed", format_func=lambda s: f"{s} season", key="season_pick"
    )
    found_ = search_options(season)
    search_spot.selectbox(
        "Search",
        list(found_),
        index=None,
        format_func=lambda k: found_.get(k, ""),
        placeholder="Search players and teams",
        label_visibility="collapsed",
        key="search",
        on_change=open_result,
    )
    TEAMS = db.teams_in(season)
    if st.session_state.get("team") not in TEAMS:  # first visit: the team in the link, if there is one
        asked = st.query_params.get("team")
        st.session_state.team = next((t for t in [asked, DEFAULT_TEAM] if t in TEAMS), sorted(TEAMS)[0])
    PAGE = st.session_state.page
    for group, items in PAGES.items():
        st.markdown(f"<div class='nav-group'>{group}</div>", unsafe_allow_html=True)
        for key, label in items:
            st.button(
                label,
                key=f"nav_{key}",
                on_click=go_to,
                args=(key,),
                type="primary" if PAGE == key else "tertiary",
                width="stretch",
            )
    st.query_params["page"] = PAGE

# Switching pages starts you at the top of the new page (Streamlit keeps the old scroll spot otherwise).
# On a phone the menu covers the page, so close it too.
nav_ = (PAGE, st.session_state.get("nav", 0))
if st.session_state.get("_last_nav") != nav_:
    st.session_state["_last_nav"] = nav_
    import streamlit.components.v1 as components  # st.html can't reach the page scroll; this can

    components.html(
        f"""<script>/* {nav_} */
        const up = () => window.parent.document
          .querySelectorAll('[data-testid="stMain"], [data-testid="stAppViewContainer"], section.main')
          .forEach((el) => el.scrollTo(0, 0));
        [0, 150, 500].forEach((t) => setTimeout(up, t));
        // "Add to Home Screen" on an iPhone: our icon and name, and no Safari bars
        const head = window.parent.document.head;
        if (!head.querySelector('link[rel="apple-touch-icon"]')) {{
          const add = (tag, attrs) => head.append(Object.assign(window.parent.document.createElement(tag), attrs));
          add("link", {{ rel: "apple-touch-icon", href: "/app/static/apple-touch-icon.png" }});
          add("meta", {{ name: "apple-mobile-web-app-title", content: "NBA Lab" }});
          add("meta", {{ name: "apple-mobile-web-app-capable", content: "yes" }});
          add("meta", {{ name: "apple-mobile-web-app-status-bar-style", content: "black" }});
        }}
        if (window.parent.innerWidth < 768) window.parent.document
          .querySelector('[data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] button')  // only there when open
          ?.click();
        </script>""",
        height=0,
    )

L = load_league(season)
league_zone = L["league_zone"] if L["shot_teams"] > 2 else None

with st.sidebar:
    st.divider()
    cr_ = db.credits()
    if len(cr_):
        cr_["T"] = pd.to_datetime(cr_["checked_at"])
        month_ = cr_[cr_["T"].dt.to_period("M") == cr_["T"].max().to_period("M")]
        left_ = int(month_["credits_left"].iloc[-1])
        days_ = max((month_["T"].max() - month_["T"].min()).days, 1)
        pace_ = (month_["credits_left"].max() - left_) / days_ if len(month_) > 1 else None
        st.caption(
            f"Odds API: **{left_}** credits left this month"
            + (f" · about {pace_:.0f} a day" if pace_ else "")
            + ". Resets on the 1st."
        )
    log = db.read("SELECT * FROM update_log ORDER BY ran_at DESC LIMIT 1")
    st.caption(f"Data last updated: {log['ran_at'].iloc[0] if len(log) else 'never'}")
    if st.button("🔄 Pull latest games", width="stretch", help="Runs update.py for the current season"):
        with st.spinner("Talking to NBA.com... (a few minutes)"):
            finished_ = refresh_data()
        if finished_:
            st.rerun()
        st.warning("An update is already running. Give it a few minutes.")

# ---------- Team pages: the picker, that team's data, and the header ----------
team = st.session_state.team
CLUTCH = False
if PAGE in TEAM_PAGES:
    pick_col, clutch_col = st.columns([2, 3], vertical_alignment="center")
    with pick_col:
        team = team_picker("team_pick")
    st.query_params["team"] = team
    T = load_team(team, season)
    games, shots_all = T["games"], T["shots"]
    team_name, team_id = T["team_name"], T["team_id"]
    players = shots_all["PLAYER_NAME"].value_counts().index.tolist()
    name_to_id = shots_all.drop_duplicates("PLAYER_NAME").set_index("PLAYER_NAME")["PLAYER_ID"].to_dict()
    rk = L["ratings"].loc[team] if team in L["ratings"].index else None
    if PAGE in CLUTCH_PAGES:
        CLUTCH = clutch_col.toggle(
            "Clutch only",
            key="clutch",
            disabled=not T["has_pbp"],
            help="Last 5 minutes of the 4th quarter or overtime, score within 5.",
        )
    shots = shots_all[shots_all["CLUTCH"]] if CLUTCH else shots_all

    ACCENT = TEAM_COLORS.get(team, BLUE)
    _rec = f"{(games['WL'] == 'W').sum()}-{(games['WL'] == 'L').sum()}"
    _net = f" · net rating {rk['NET']:+.1f} (#{rk['NET_RANK']})" if rk is not None else ""
    st.html(
        f"""<div style="padding:18px 22px;border-radius:16px;margin-bottom:4px;
        background:color-mix(in srgb, {ACCENT} 16%, #141a20);border:1px solid color-mix(in srgb, {ACCENT} 35%, #222a33)">
        <div class="nl-kicker">{ui.esc(team_name)}</div>
        <div class="nl-big" style="font-size:30px;line-height:1.35;color:#fff">{PAGE_NAMES[PAGE]}</div>
        <div style="font-size:14px;color:#c9d2db">{season} · {_rec}{_net}</div></div>"""
    )
    if CLUTCH:
        st.info(
            f"🔥 **Clutch only:** last 5 minutes of close games "
            f"({shots['GAME_ID'].nunique()} games, {len(shots)} shots). Small samples: a lead, not a verdict."
        )
elif "team" in st.query_params:
    del st.query_params["team"]

SALARY_CREDIT = "Salaries: [Basketball-Reference](https://www.basketball-reference.com/contracts/)."

# ---------- Predictions ----------
if PAGE == "pred":
    P = load_predictions(season)
    st.markdown("### Who wins next")
    st.caption(
        "The model's pick for every upcoming game, how sure it is, and why. For fun and analysis, not betting "
        "advice. How often it's right is further down."
    )

    s_ = P["summary"]

    up = P["upcoming"]
    if up is None or len(up) == 0:
        if games_left(L["schedule"]):
            st.info("No upcoming games yet. Run `python update.py`: it now pulls the schedule.")
        else:
            st.info(f"The {season} season is over: no games left to pick. Past results are on the Track record page.")
    else:
        pick_col, _ = st.columns([2, 3])
        with pick_col:
            only_ = team_filter("pred_team")
        if only_:  # one team: its next games, whatever the day
            view_ = up[(up["HOME_TEAM"] == only_) | (up["AWAY_TEAM"] == only_)].sort_values("DATE").head(10)
        else:
            days = sorted(up["DATE"].dt.date.unique())[:7]
            day_label = {d: friendly_day(d) for d in days}
            pick_day = (
                st.segmented_control(
                    "Day",
                    days,
                    default=days[0],
                    format_func=day_label.get,
                    key="pred_day",
                    label_visibility="collapsed",
                )
                if len(days) > 1
                else days[0]
            ) or days[0]
            view_ = up[up["DATE"].dt.date == pick_day].sort_values("DATE", kind="stable")

        def row_(r):
            fav_home = r["P_HOME"] >= 0.5
            fav = r["HOME_TEAM"] if fav_home else r["AWAY_TEAM"]
            spread = abs(r["PRED_MARGIN"])
            notes = []
            for t_, rest_ in [(r["AWAY_TEAM"], r["AWAY_REST"]), (r["HOME_TEAM"], r["HOME_REST"])]:
                if rest_ == 0:
                    notes.append(f"{t_} on a back-to-back")
            if abs(r["HOME_FORM"] - r["AWAY_FORM"]) >= 8:
                hot = r["HOME_TEAM"] if r["HOME_FORM"] > r["AWAY_FORM"] else r["AWAY_TEAM"]
                notes.append(f"{hot} much hotter lately")
            for t_, out_, val_ in [
                (r["AWAY_TEAM"], r.get("AWAY_OUT", ""), r.get("AWAY_MISSING", 0)),
                (r["HOME_TEAM"], r.get("HOME_OUT", ""), r.get("HOME_MISSING", 0)),
            ]:
                if out_ and val_ >= 3:
                    notes.append(f"{t_} without {out_}")
            return ({"Date": short_date(r["DATE"])} if only_ else {}) | {
                "Tip": r["TIP"],
                "Matchup": f"{r['AWAY_TEAM']} @ {r['HOME_TEAM']}",
                "Pick": fav,
                "Win chance": r["P_HOME"] if fav_home else 1 - r["P_HOME"],
                "Projected score": f"{r['AWAY_TEAM']} {r['PROJ_AWAY']:.0f} - {r['HOME_TEAM']} {r['PROJ_HOME']:.0f}",
                "Spread": f"{fav} -{round(spread * 2) / 2:.1f}" if spread >= 0.5 else "Pick'em",
                "Notes": ", ".join(notes),
            }

        st.markdown("#### Upcoming games")
        tbl = pd.DataFrame([row_(r) for _, r in view_.iterrows()])
        st.dataframe(
            tbl.style.format({"Win chance": "{:.0%}"}).background_gradient(
                subset=["Win chance"], cmap=ui.GOOD, vmin=0.5, vmax=0.9
            ),
            hide_index=True,
            width="stretch",
        )

        # ---- one game, explained ----
        st.markdown("#### Break down a game")
        labels = {f"{r['DATE']:%a %b %d}: {r['AWAY_TEAM']} @ {r['HOME_TEAM']}": i for i, r in view_.iterrows()}
        pick_ = st.selectbox("Game", list(labels), key="pred_game")
        r = view_.loc[labels[pick_]]
        h_, a_ = r["HOME_TEAM"], r["AWAY_TEAM"]
        c1, c2, c3 = st.columns(3)
        c1.metric(f"{h_} win chance (home)", f"{r['P_HOME']:.0%}")
        c2.metric(f"{a_} win chance", f"{1 - r['P_HOME']:.0%}")
        c3.metric("Projected score", f"{h_} {r['PROJ_HOME']:.0f} - {r['PROJ_AWAY']:.0f} {a_}")

        contrib = predict.explain(r, P["win"])
        cdf = pd.Series(contrib).sort_values()
        fig = go.Figure(
            go.Bar(
                x=cdf.values,
                y=cdf.index,
                orientation="h",
                marker_color=[GREEN if v > 0 else RED for v in cdf.values],
                hovertemplate="%{y}: %{x:+.2f}<extra></extra>",
            )
        )
        fig.add_vline(x=0, line=dict(color="#888"))
        fig.update_layout(
            height=300,
            margin=dict(t=30, l=10),
            title=f"Green helps {h_}, red helps {a_}",
            xaxis_title="Push on the prediction",
        )
        show(fig, "pred_factors")

        rt = L["ratings"]

        def side_info(t_, rest_, form_):
            rr = rt.loc[t_] if t_ in rt.index else None
            return {
                "Record": f"{rr['W']}-{rr['GP'] - rr['W']}" if rr is not None else "-",
                "Net rating": f"{rr['NET']:+.1f} (#{rr['NET_RANK']})" if rr is not None else "-",
                "Offense": f"{rr['ORTG']:.1f} (#{rr['ORTG_RANK']})" if rr is not None else "-",
                "Defense": f"{rr['DRTG']:.1f} (#{rr['DRTG_RANK']})" if rr is not None else "-",
                "Last 10 margin": f"{form_:+.1f}",
                "Days of rest": "back-to-back" if rest_ == 0 else f"{rest_:.0f}+" if rest_ >= 3 else f"{rest_:.0f}",
            }

        st.dataframe(
            pd.DataFrame(
                {a_: side_info(a_, r["AWAY_REST"], r["AWAY_FORM"]), h_: side_info(h_, r["HOME_REST"], r["HOME_FORM"])}
            ),
            width="stretch",
        )
        ag_p = L["all_games"]
        h2h_ = ag_p[(ag_p["TEAM_ABBREVIATION"] == h_) & (ag_p["MATCHUP"].str.contains(a_))].sort_values("GAME_DATE")
        if len(h2h_):
            st.markdown(
                f"**Already played this season ({h_}'s side):** "
                + ", ".join(
                    f"{pd.to_datetime(x.GAME_DATE):%b %d} {x.WL} {x.PTS}-{int(x.PTS - x.PLUS_MINUS)}"
                    for x in h2h_.itertuples()
                )
            )
        st.caption("For a deeper look at how these two match up action by action, use the Scouting page.")

    # ---- one line on the track record; the full report card is its own page ----
    if s_:
        live_ = predict.live_summary(P["live"])
        line_ = (
            f"**Track record:** right {s_['accuracy']:.0%} in a test on {s_['games']} past games "
            f"(always picking home: {s_['home_baseline']:.0%})"
        )
        if live_:
            line_ += f" · live: {int(round(live_['accuracy'] * live_['games']))} of {live_['games']} right"
        c1_, c2_ = st.columns([4, 1])
        c1_.markdown(line_ + ".")
        c2_.button("Full track record", on_click=go_to, args=("record",), key="to_record_pred", width="stretch")

# ---------- Props ----------
if PAGE == "props":
    st.markdown("### Player props")
    st.caption(
        "Projected stat lines for upcoming games, for analysis and fun. **Not betting advice.** "
        "Sportsbooks know about injuries, lineups and sharp money before this does, and they keep a cut "
        "on every bet: beating them long-term is rare."
    )
    PR = load_props(season)
    if PR is None:
        st.info("Needs player box scores. Run `python update.py` (it collects them now), then `python projections.py`.")
    else:
        STAT_LABEL = projections.STATS
        c1_, c2_ = st.columns([4, 1])
        c1_.caption(
            "Roughly as accurate as a season average overall; the edge is in context (who's out, minutes, opponent). "
            "The real test is against sportsbook lines."
        )
        c2_.button("Track record", on_click=go_to, args=("record",), key="to_record_props", width="stretch")
        with st.expander("How the projections work"):
            st.markdown(
                "`projections.py` builds each stat line from pieces you can check:\n"
                "- **Minutes:** 60% last 5 games, 40% season average.\n"
                "- **Per-minute production:** 70% season rate, 30% last 10 games.\n"
                "- **Opponent:** how much of that stat they allow vs. league average (softened).\n"
                "- **Pace:** both teams' possessions per game vs. league average.\n"
                "- **Home/away:** a small bump at home.\n"
                "- **Teammates out:** players listed Out or Doubtful on the league's official report are removed. "
                "Their minutes go to the healthy rotation (about 40%, learned from past games where regulars "
                "sat; the rest goes to deep-bench guys), plus a per-minute production bump if past games "
                "show one. Someone who's been out a while is already baked into teammates' recent numbers, so "
                "only the newly missing part counts.\n\n"
                "**Over/under chances** come from the real shape of past misses, not a bell curve: stat lines are "
                "lopsided (a 20 ppg scorer's typical night is a bit under 20, with the occasional 35 pulling the "
                "average up), so the over hits less often than you'd think.\n\n"
                "Not in it yet: blowout risk, matchups with specific defenders, coaching changes."
            )

        inj_ = PR["injuries"]
        games_ = PR["games"]
        up_ = PR["upcoming"]
        if len(games_) == 0 or len(up_) == 0:
            if games_left(L["schedule"]):
                st.info("No upcoming games found. Run `python update.py` to pull the latest schedule.")
            else:
                st.info(f"The {season} season is over: props are only for upcoming games.")
        else:
            labels_ = {"All games": None}
            for g in games_.itertuples():
                labels_[f"{g.DATE:%a %b %d}: {g.AWAY_TEAM} @ {g.HOME_TEAM}"] = g.GAME_ID
            c1, c2 = st.columns([3, 1])
            gpick = c1.selectbox("Game", list(labels_), key="props_game")
            c2.write("")  # line the switch up with the dropdown
            bench_ = c2.toggle(
                "Show bench players",
                key="props_bench",
                help="Off: only players projected for 15+ minutes. Deep-bench projections are mostly noise.",
            )
            stat_ = (
                st.segmented_control(
                    "Stat",
                    list(STAT_LABEL),
                    default="PTS",
                    format_func=STAT_LABEL.get,
                    key="props_stat",
                    label_visibility="collapsed",
                )
                or "PTS"  # clicking the selected pill again clears it
            )
            min_min = 8 if bench_ else 15
            view = up_ if labels_[gpick] is None else up_[up_["GAME_ID"] == labels_[gpick]]
            view = view[view["PROJ_MIN"] >= min_min].sort_values(f"PROJ_{stat_}", ascending=False)

            # ---- model vs. the market ----
            cmp_ = PR["compare"]
            if len(cmp_) and labels_[gpick] is not None:
                cmp_ = cmp_[cmp_["GAME_ID"] == labels_[gpick]]
            st.markdown("#### Our projection vs. the books")
            how_, rec_ = st.columns([5, 3])
            how_.html(
                "<div class='nl-card'><b>How to read a row:</b> the grey tick is the sportsbook line, the blue dot is "
                "our projection. Model and Books are each side's chance of the over, with the books' cut removed. "
                "A big gap usually means news the model hasn't caught, not free money.</div>"
            )
            ms_ = projections.market_summary(PR["graded"])
            if not ms_:
                verdict_ = "Starts filling in after a few days of games."
            else:
                ahead_ = "Books" if ms_["market_brier"] <= ms_["model_brier"] else "Model"
                few_ = " Too few to mean much yet." if ms_["props"] < 500 else ""
                verdict_ = f"{ms_['props']:,} props graded. {ahead_} more accurate so far.{few_}"
            rec_.html(
                f"<div class='nl-card nl-tint' style='--accent:{BLUE}'><b>Track record vs. the books</b><br>{verdict_}"
                " Analysis, not betting advice.</div>"
            )
            c_ = cmp_[cmp_["STAT"] == stat_].sort_values("EDGE", key=abs, ascending=False) if len(cmp_) else cmp_
            if len(PR["lines"]) == 0:
                st.info(
                    "No sportsbook lines yet. Optional setup: get a free key at the-odds-api.com, put "
                    "`ODDS_API_KEY=your_key` in a file named `.env` in the project folder, then run "
                    "`python update.py`. The key stays on your computer (`.env` is never committed)."
                )
            elif len(c_) == 0:
                st.caption(
                    f"No {STAT_LABEL[stat_].lower()} lines for this pick yet (books post props closer to tip-off, and "
                    "the daily credit budget covers the earliest games first)."
                )
            else:
                first_ = 8
                all_ = len(c_) > first_ and st.toggle(f"Show all {len(c_)} lines", key="props_all_lines")

                def prop_note(r):
                    bits = []
                    if r["STATUS"]:
                        bits.append(f"Listed {r['STATUS']}" + (f" ({r['REASON']})" if r["REASON"] else ""))
                    if r["TEAMMATES_OUT"]:
                        extra_ = f": about {r['MIN_BOOST']:.0f} more minutes" if r["MIN_BOOST"] >= 1 else ""
                        bits.append(f"{r['TEAMMATES_OUT']} out{extra_}")
                    return ". ".join(bits)

                st.html(
                    ui.PROP_HEAD
                    + "".join(
                        ui.prop_row(
                            r["PLAYER_NAME"],
                            f"{r['TEAM_ABBREVIATION']} {'vs' if r['HOME'] else 'at'} {r['OPP']} · "
                            f"{r['books']:.0f} book{'s' if r['books'] != 1 else ''}",
                            r["line"],
                            r["PROJ"],
                            r["MODEL_OVER"],
                            r["fair_over"],
                            prop_note(r),
                        )
                        for _, r in (c_ if all_ else c_.head(first_)).iterrows()
                    )
                )
                st.caption("Biggest gaps first. Books = the middle price across sportsbooks.")

            tbl = pd.DataFrame(
                {
                    "Player": view["PLAYER_NAME"],
                    "Team": view["TEAM_ABBREVIATION"],
                    "Opp": np.where(view["HOME"], "vs " + view["OPP"], "@ " + view["OPP"]),
                    "Min": view["PROJ_MIN"],
                    f"Proj {STAT_LABEL[stat_].lower()}": view[f"PROJ_{stat_}"],
                    "Season avg": view[f"AVG_{stat_}"],
                    "Last 10": view[f"L10_{stat_}"],
                    "Opp factor": view[f"OPP_F_{stat_}"],
                    "Status": view["STATUS"].replace("", "-"),
                    "Teammates out": view["TEAMMATES_OUT"].replace("", "-"),
                }
            )
            if PHONE:  # the projection is the point: don't leave it off screen
                proj_col = f"Proj {STAT_LABEL[stat_].lower()}"
                tbl = tbl[["Player", proj_col, "Opp", *[c for c in tbl if c not in ("Player", proj_col, "Opp")]]]
            st.markdown(f"#### Projected {STAT_LABEL[stat_].lower()}")
            st.dataframe(
                tbl.style.format(
                    {
                        "Min": "{:.0f}",
                        f"Proj {STAT_LABEL[stat_].lower()}": "{:.1f}",
                        "Season avg": "{:.1f}",
                        "Last 10": "{:.1f}",
                        "Opp factor": "{:.2f}",
                    }
                ).background_gradient(subset=["Opp factor"], cmap=ui.DIVERGE, vmin=0.85, vmax=1.15),
                hide_index=True,
                width="stretch",
                height=420,
            )
            st.caption(
                "Opp factor: above 1 = this opponent gives up more of this stat than average. "
                "Minutes include any boost from teammates ruled out."
            )

            # ---- one player, any line ----
            st.markdown("#### Check a line")
            names_ = view["PLAYER_NAME"].tolist() or up_["PLAYER_NAME"].tolist()
            c1, c2, c3 = st.columns([2, 1, 1])
            who = c1.selectbox("Player", names_, key=f"props_player_{gpick}")
            match_ = up_[up_["PLAYER_NAME"] == who]
            prow = match_.iloc[0] if len(match_) else up_.iloc[0]
            proj_ = float(prow[f"PROJ_{stat_}"])
            mkt = cmp_[(cmp_["PLAYER_NAME"] == who) & (cmp_["STAT"] == stat_)] if len(cmp_) else pd.DataFrame()
            default_line = float(mkt["line"].iloc[0]) if len(mkt) else math.floor(proj_) + 0.5
            # keyed by player + stat, so switching either resets the line to the right default
            line_ = c2.number_input(
                "Line", value=default_line, step=1.0, format="%.1f", key=f"props_line_{prow['PLAYER_ID']}_{stat_}"
            )
            p_over = float(projections.prob_over(proj_, line_, stat_, PR["spread"]))
            c3.metric("Model: chance of over", f"{p_over:.0%}", help=f"Projection {proj_:.1f}")

            log_ = PR["player_games"]
            log_ = log_[
                (log_["PLAYER_ID"] == prow["PLAYER_ID"]) & (log_["SEASON_ID"] == log_["SEASON_ID"].max())
            ].sort_values("GAME_DATE")
            vals = log_[stat_].astype(float)
            hits = [(n, (vals.tail(n) > line_).mean(), len(vals.tail(n))) for n in (5, 10, len(vals))]
            m_ = st.columns(4)
            m_[0].metric("Projection", f"{proj_:.1f}", f"{proj_ - line_:+.1f} vs line", delta_color="off")
            for i, (n, rate, k) in enumerate(hits):
                m_[i + 1].metric(
                    "Season" if n == len(vals) else f"Last {n}",
                    f"{rate:.0%} over" if k else "-",
                    f"{int(round(rate * k))} of {k} games",
                    delta_color="off",
                )
            recent_ = log_.tail(20)
            fig = go.Figure(
                go.Bar(
                    x=pd.to_datetime(recent_["GAME_DATE"]).dt.strftime("%b %d") + " " + recent_["MATCHUP"].str[-5:],
                    y=recent_[stat_],
                    marker_color=[GREEN if v > line_ else RED for v in recent_[stat_]],
                    hovertemplate="%{x}: %{y}<extra></extra>",
                )
            )
            fig.add_hline(
                y=line_,
                line=dict(color="#888", dash="dash"),
                annotation_text=f"Line {line_:.1f}",
                annotation_position="top left",
            )
            fig.add_hline(
                y=proj_,
                line=dict(color=BLUE, dash="dot"),
                annotation_text=f"Projection {proj_:.1f}",
                annotation_position="bottom right",
            )
            fig.update_layout(
                height=340,
                margin=dict(t=40, b=10),
                title=f"{who}: {STAT_LABEL[stat_].lower()}, last {len(recent_)} games",
                yaxis_title=STAT_LABEL[stat_],
            )
            show(fig, "props_chart", f"nba-lab_{who}_{stat_}")
            notes_ = []
            if prow["MIN_BOOST"] > 0.5:
                notes_.append(f"+{prow['MIN_BOOST']:.1f} projected minutes with {prow['TEAMMATES_OUT']} out")
            if prow.get("USG_SHARE_OUT", 0) >= 0.05:
                notes_.append(f"{prow['USG_SHARE_OUT']:.0%} of the healthy rotation's usage is out")
            if prow["STATUS"]:
                notes_.append(f"listed **{prow['STATUS']}** ({prow['REASON']})")
            if abs(prow[f"OPP_F_{stat_}"] - 1) >= 0.05:
                notes_.append(
                    f"{prow['OPP']} allows {abs(prow[f'OPP_F_{stat_}'] - 1):.0%} "
                    f"{'more' if prow[f'OPP_F_{stat_}'] > 1 else 'less'} of this stat than average"
                )
            if notes_:
                st.markdown("**Context:** " + "; ".join(notes_) + ".")

        st.markdown("#### Injury report")
        if len(inj_) == 0:
            st.caption(
                "No injury report collected yet. `python update.py` grabs the league's newest one each run "
                "(needs `pip install pdfplumber`)."
            )
        else:
            show_inj = inj_[inj_["status"] != "Available"]
            teams_up = set(games_["HOME_TEAM"]) | set(games_["AWAY_TEAM"]) if len(games_) else set()
            label_inj = "Only teams playing next"
            picked_game = labels_.get(gpick) if len(games_) and len(up_) else None
            if picked_game is not None:  # one game picked above: just those two teams
                g_ = games_[games_["GAME_ID"] == picked_game].iloc[0]
                teams_up = {g_["HOME_TEAM"], g_["AWAY_TEAM"]}
                label_inj = f"Only {g_['AWAY_TEAM']} and {g_['HOME_TEAM']}"
            only = st.toggle(label_inj, value=bool(teams_up), key="inj_only")
            if only and teams_up:
                show_inj = show_inj[show_inj["team"].isin(teams_up)]
            st.caption(f"Official NBA report from {pd.to_datetime(inj_['report_time'].iloc[0]):%b %d, %I:%M %p} ET.")
            if show_inj.empty:
                st.caption(
                    "Nobody listed for these teams yet. Teams report the day before a game, and again on game day."
                )
            else:
                st.dataframe(
                    show_inj[["team", "player", "status", "reason", "matchup"]]
                    .rename(columns=str.title)
                    .sort_values(["Team", "Status"]),
                    hide_index=True,
                    width="stretch",
                    height=320,
                )

# ---------- Track record: where the app grades itself ----------
if PAGE == "record":
    st.markdown("### Track record")
    st.caption(
        "Every model here gets checked against what actually happened. Tests on past games replay history "
        "fairly (each pick made with only what was known before); the live record is picks locked in before "
        "tip-off. Small samples are flagged."
    )
    P = load_predictions(season)
    PR = load_props(season)
    s_ = P["summary"]
    # ---- the two live records, side by side so they can't be mistaken for each other ----
    games_, props_ = st.columns(2)
    with games_.container(border=True, height="stretch"):
        st.markdown("**Game picks: which team wins**")
        live_ = predict.live_summary(P["live"])
        if live_:
            st.markdown(
                f"### {round(live_['accuracy'] * live_['games'])} of {live_['games']} right ({live_['accuracy']:.0%})"
            )
            st.caption(
                "One pick per game, saved before tip-off."
                + (" Too few games to judge yet." if live_["games"] < 100 else "")
            )
        else:
            st.caption("Fills in once games with a saved pick are final.")
    with props_.container(border=True, height="stretch"):
        st.markdown("**Player props: over or under**")
        rec_ = projections.props_record(PR["graded"] if PR else None)
        if len(rec_):
            r_, days_ = rec_.iloc[0], PR["graded"]["DAY"].nunique()
            st.markdown(f"### {r_['Right']:.0f} of {r_['Props']:,.0f} right ({r_['Hit rate']:.0%})")
            st.caption(
                f"Every prop with a sportsbook line, over {days_} day{'s' if days_ != 1 else ''}. Break-even at standard "
                f"prices is {projections.BREAK_EVEN:.1%}." + (" Too few nights to judge yet." if days_ < 14 else "")
            )
        else:
            st.caption("Fills in once games with sportsbook lines are final.")
    st.markdown("## Game picks")
    # ---- how much to trust these picks: plain words first, stats for the curious ----
    st.markdown("#### How much to trust the picks")
    if s_:
        right_ = int(round(s_["accuracy"] * s_["games"]))
        with st.container(border=True):
            c1_, c2_ = st.columns([1, 1])
            c1_.markdown(
                f"**Right {s_['accuracy']:.0%} of the time** in a test on **{s_['games']} games already played**: "
                f"{right_} of {s_['games']}. Each game was picked using only what the model knew before it "
                f"started, the same way it picks tonight's games.\n\n"
                f"For comparison, picking the home team every time gets **{s_['home_baseline']:.0%}**. "
                f"Projected margins miss the final score by about **{s_['margin_error']:.0f} points** on average: "
                "basketball is noisy, and even sportsbook spreads miss by around 9 to 10."
            )
            cal_bt = predict.calibration_table(P["backtest"])
            if len(cal_bt):
                cal_bt.index = [f"{iv.left:.0%} to {iv.right:.0%}" for iv in cal_bt.index]
                c2_.markdown("**Are the percentages honest?**")
                c2_.dataframe(
                    cal_bt.rename(columns={"Said": "Avg. chance given", "Happened": "Favorites won"})
                    .rename_axis("Favorite's chance")
                    .style.format({"Avg. chance given": "{:.0%}", "Favorites won": "{:.0%}"}),
                    width="stretch",
                )
                c2_.caption("If the model is honest, the two right-hand columns match.")
            if s_["games"] < 500:
                st.caption(
                    f"{s_['games']} games is a small test. More seasons in the database make the model sharper "
                    "and this number more trustworthy."
                )

    live_ = predict.live_summary(P["live"])
    with st.container(border=True):
        st.markdown(
            "**Live record: game picks (which team wins)** · picks locked in before tip-off, checked after the final buzzer"
        )
        if not live_:
            st.caption(
                "The test above replays the past. This is the real thing: every `update.py` run locks in the next "
                "two days of picks, and they show up here once the games are final."
            )
        else:
            right_l = int(round(live_["accuracy"] * live_["games"]))
            st.markdown(
                f"**{right_l} of {live_['games']} right ({live_['accuracy']:.0%})** since "
                f"{pd.to_datetime(live_['since']):%B} {pd.to_datetime(live_['since']).day}. Margins missed by **{live_['margin_error']:.0f} points** "
                "on average."
            )
            if s_:
                diff_ = live_["accuracy"] - s_["accuracy"]
                st.caption(
                    f"That's {abs(diff_):.0%} {'better' if diff_ >= 0 else 'worse'} than the test on past games. "
                    + ("Too few games to read much into yet." if live_["games"] < 100 else "")
                )
            cal_ = predict.calibration_table(P["live"])
            if len(cal_) and live_["games"] >= 30:
                cal_.index = [f"{iv.left:.0%} to {iv.right:.0%}" for iv in cal_.index]
                st.dataframe(
                    cal_.rename(columns={"Said": "Avg. chance given", "Happened": "Favorites won"})
                    .rename_axis("Favorite's chance")
                    .style.format({"Avg. chance given": "{:.0%}", "Favorites won": "{:.0%}"}),
                    width="stretch",
                )

    cal_ = P["cal"]
    n_live = len(P["live"]) if P["live"] is not None else 0
    if cal_ is None:
        st.markdown(
            f"**Auto-tuning:** waiting for {predict.CALIBRATE_AFTER} live games ({n_live} graded so far). After that, "
            "every update checks whether the model's percentages have been too sure or too timid and corrects "
            "them automatically."
        )
    else:
        lean = (
            "it's been a bit too sure of itself, so its percentages are pulled toward 50%"
            if cal_["a"] < 0.97
            else "it's been a bit too timid, so its percentages are pushed out"
            if cal_["a"] > 1.03
            else "its percentages have been about right, so it changes very little"
        )
        st.markdown(f"**Auto-tuning: on.** Based on {cal_['games']} live games, {lean}. Re-checked every update.")
    with st.expander("For the stats-minded: Brier scores and model weights"):
        if s_:
            st.markdown(
                f"- **Brier score** (test): {s_['brier']:.3f}. Measures how good the percentages are, not just "
                "right/wrong: 0 is perfect, 0.250 is a coin flip."
                + (f"\n- **Brier score** (live): {live_['brier']:.3f}" if live_ else "")
            )
        st.markdown(
            "Two models trained on every finished game in the database (`predict.py`):\n"
            "- **Win chance:** logistic regression → the home team's chance to win.\n"
            "- **Projected margin:** linear regression → points, like a point spread.\n\n"
            "They look at **season strength** (average margin so far), **recent form** (last 10 games), "
            "**rest** (days off, back-to-backs), **home court** and **who's out**. Each weight starts from "
            "basketball common sense and the data adjusts it, so a small sample can't teach it nonsense.\n\n"
            "**Who's out:** each missing regular (5+ of the team's last 10 games, 15+ minutes) counts as his "
            "Game Score above what a replacement player gives in those minutes. Past games learn the weight "
            "from who actually sat; upcoming games use the official injury report (Questionable = 30%).\n\n"
            "Not included yet: trades, travel, motivation."
        )
        wtab = pd.DataFrame({"Win model (logit)": P["win"], "Margin model (points)": P["margin"]})
        wtab.index = [
            "Home court",
            "Season strength gap (per point)",
            "Recent form gap (per point)",
            "Rest advantage (per day)",
            "Home team on back-to-back",
            "Away team on back-to-back",
            "Players out (per point of Game Score)",
        ]
        st.dataframe(wtab.style.format("{:+.3f}"), width="stretch")

    # ---- recent track record ----
    bt_ = P["backtest"]
    if len(bt_):
        st.markdown("#### Recent picks")
        recent = (
            bt_[bt_["DATE"] >= bt_["DATE"].max() - pd.Timedelta(days=13)].sort_values("DATE", ascending=False).copy()
        )
        recent["Pick"] = np.where(recent["P_HOME"] >= 0.5, recent["HOME_TEAM"], recent["AWAY_TEAM"])
        recent["Chance"] = np.where(recent["P_HOME"] >= 0.5, recent["P_HOME"], 1 - recent["P_HOME"])
        recent["Winner"] = np.where(recent["HOME_WON"] == 1, recent["HOME_TEAM"], recent["AWAY_TEAM"])
        recent["Right?"] = np.where(recent["Pick"] == recent["Winner"], "✅", "❌")
        recent["Final"] = (
            recent["AWAY_TEAM"]
            + " "
            + recent["AWAY_PTS"].astype(int).astype(str)
            + " - "
            + recent["HOME_TEAM"]
            + " "
            + recent["HOME_PTS"].astype(int).astype(str)
        )
        hit = (recent["Right?"] == "✅").mean()
        st.caption(
            f"Last two weeks: {(recent['Right?'] == '✅').sum()} of {len(recent)} right ({hit:.0%}). "
            "Each pick was made using only games before it."
        )
        st.dataframe(
            recent[["DATE", "Final", "Pick", "Chance", "Right?"]]
            .rename(columns={"DATE": "Date"})
            .style.format({"Chance": "{:.0%}", "Date": lambda d: f"{d:%b %d}"}),
            hide_index=True,
            width="stretch",
            height=360,
        )

    st.markdown("## Player props")
    if PR is None:
        st.caption("Needs player box scores: run `python update.py`.")
    else:
        sm_ = PR["summary"]
        if not len(sm_):
            st.caption("The props report card is built by `python update.py`; it shows up here after the next run.")
        if len(sm_):
            with st.expander("Track record: how good are these projections?", expanded=False):
                st.markdown(
                    f"Every past player-game ({PR['n_tested']:,} of them) was projected using only games before it. "
                    "**Avg miss** = how far off the projection was, on average. **Season-avg miss** = what you'd get "
                    "just using the player's season average. **Leans right** = when the model clearly leaned over or "
                    "under a test line (the player's last-10 average), how often it was right. Test lines are softer "
                    "than real sportsbook lines, so that number flatters the model."
                )
                st.dataframe(
                    sm_.drop(columns=["Projections"]).style.format(
                        {
                            "Avg miss": "{:.2f}",
                            "Season-avg miss": "{:.2f}",
                            "Better by": "{:+.2f}",
                            "Over/under Brier": "{:.3f}",
                            "Leans right": "{:.1%}",
                        }
                    ),
                    hide_index=True,
                    width="stretch",
                )
                st.caption(
                    "Honest read: the projections are about as accurate as a season average for the typical "
                    "player. Where they earn their keep is the context a season average ignores: "
                    "teammates out, minutes trending up or down, tough or soft opponents. The real test "
                    "is against sportsbook lines, which builds up day by day once odds are set up."
                )

        ms_ = projections.market_summary(PR["graded"])
        st.markdown("#### Track record vs. the market")
        if not ms_:
            st.caption(
                "Starts filling in once odds are set up: every run saves the model's projections and the books' "
                "lines, and after the games it grades both. Give it a few weeks before reading anything into it."
            )
        else:
            m_ = st.columns(4)
            m_[0].metric("Props graded", f"{ms_['props']:,}", f"over {ms_['days']} days", delta_color="off")
            m_[1].metric(
                "Model Brier", f"{ms_['model_brier']:.3f}", help="Accuracy of the over chances: lower is better."
            )
            m_[2].metric(
                "Market Brier",
                f"{ms_['market_brier']:.3f}",
                f"{'model better' if ms_['model_brier'] < ms_['market_brier'] else 'market better'}",
                delta_color="off",
            )
            m_[3].metric(
                "Big disagreements: model right",
                f"{ms_['big_gaps_model_right']:.0%}" if ms_["big_gaps"] else "-",
                f"{ms_['big_gaps']} props with a 10%+ gap",
                delta_color="off",
            )
            st.caption(
                "Rule of thumb: beating the market's Brier score over hundreds of props would be genuinely "
                "impressive. Over a few dozen it's noise either way."
            )
            st.markdown("#### Hit rate by gap and by stat")
            for col_, by_, name_ in zip(st.columns(2), ("gap", "stat"), ("Gap (points)", "Stat"), strict=True):
                col_.dataframe(
                    projections.props_record(PR["graded"], by_)
                    .rename_axis(name_)
                    .style.format({"Hit rate": "{:.0%}", "Expected": "{:.0%}"}),
                    width="stretch",
                )
            st.caption(
                "Gap = our chance of the over minus the books' chance, in percentage points. Plus means we take the "
                "over, minus the under. Expected = the average chance we gave our side: a hit rate well under it means we "
                f"were too sure. Break-even is {projections.BREAK_EVEN:.1%}, and it takes about 900 props in one gap "
                "range to tell a true 57% from that, so no gap size counts as a strong pick yet."
            )
            trust_ = projections.gap_trust(PR["graded"])
            st.markdown("#### How much to trust a gap")
            if trust_ is None:
                st.caption("Fills in after 20 games with graded props.")
            else:
                if trust_["low"] > 0:
                    says_ = "Our gaps do add something to the books' number."
                elif trust_["high"] < 0:
                    says_ = "Our gaps have pointed the wrong way so far."
                else:
                    says_ = "No evidence yet that our gaps add anything to the books' number."
                if trust_["high"] < 1:
                    says_ += " Taking them at face value is too much."
                if PR["graded"]["DAY"].nunique() < 14:
                    says_ += " Still early: expect this to move a lot."
                st.markdown(
                    f"**Trust: {trust_['trust']:.2f}** (plausible range {trust_['low']:.2f} to {trust_['high']:.2f}, from "
                    f"{trust_['games']} games). {says_}"
                )
                st.caption(
                    "0 = ignore our gap and go with the books. 1 = believe it fully. At 0.30, a 20-point gap would count as 6. "
                    "Learned from every graded prop at once. For information only: it doesn't change any projection."
                )

    st.markdown("## Did the last change help?")
    table_, made_ = versions.load()
    if table_ is None:
        st.caption("Each model against the version before it, on the same games. Shows up after the next daily update.")
    else:
        st.caption(
            "Each model against the version before it, on the same games. Both learned only from earlier games. Every number "
            f"is a miss of some kind, so lower is better. Last checked {pd.to_datetime(made_):%b %d}."
        )
        for (model_, change_), rows_ in table_.groupby(["Model", "Change"], sort=False):
            st.markdown(f"**{model_}:** {change_[0].lower() + change_[1:]} ({rows_['Versions'].iloc[0]})")
            better_ = 1 - rows_["After"] / rows_["Before"]
            st.dataframe(
                rows_[["Measure", "Before", "After"]]
                .assign(Better=better_, Games=rows_["Games"])
                .style.format({"Before": "{:.4g}", "After": "{:.4g}", "Better": "{:+.1%}", "Games": "{:,}"})
                .background_gradient(subset=["Better"], cmap=ui.DIVERGE, vmin=-0.05, vmax=0.05),
                hide_index=True,
                width="stretch",
            )

# ---------- Playoff race: the season outlook ----------
if PAGE == "race":
    P = load_predictions(season)
    st.markdown("### Playoff race")
    # projected records and playoff odds for every team
    out_ = P["outlook"]
    if out_ is not None:
        st.caption(
            f"The rest of the season played out {season_sim.SIMS:,} times with the game-picks model. "
            "Each run also redraws how good every team really is, since 25 games is an estimate, not the truth."
        )
        fmt_ = {
            "Proj W": "{:.1f}",
            "Proj L": "{:.1f}",
            "Playoffs": "{:.0%}",
            "Top 6": "{:.0%}",
            "Play-in": "{:.0%}",
            "1 seed": "{:.0%}",
        }
        cols_ = st.columns(2)
        for col_, conf_ in zip(cols_, ["East", "West"]):
            t_ = out_[out_["Conf"] == conf_].copy()
            t_.insert(0, "Record", t_["W"].astype(int).astype(str) + "-" + t_["L"].astype(int).astype(str))
            t_["Range"] = t_["W low"].astype(int).astype(str) + "-" + t_["W high"].astype(int).astype(str)
            col_.markdown(f"**{conf_}**")
            col_.dataframe(
                t_[["Record", "Proj W", "Range", "Playoffs", "Top 6", "Play-in", "1 seed"]]
                .style.format(fmt_)
                .background_gradient(subset=["Playoffs"], cmap=ui.GOOD, vmin=0, vmax=1),
                width="stretch",
                height=560,
            )
        st.caption(
            "Range = middle 80% of simulated win totals. Playoffs includes getting in through the play-in. "
            "Ties are broken like the NBA does: head-to-head, division winner, then division and conference record."
        )
        if "No. 1 pick" in out_:
            st.markdown("#### Draft lottery")
            lot_ = out_[out_["In the lottery"] >= 0.01].sort_values("No. 1 pick", ascending=False)
            lot_.insert(0, "Record", lot_["W"].astype(int).astype(str) + "-" + lot_["L"].astype(int).astype(str))
            st.dataframe(
                lot_[["Record", "Proj W", *season_sim.LOTTERY]]
                .style.format({"Proj W": "{:.1f}", **dict.fromkeys(season_sim.LOTTERY, "{:.0%}")})
                .background_gradient(subset=["No. 1 pick"], cmap=ui.GOOD, vmin=0, vmax=0.1),
                width="stretch",
                height=min(38 + 35 * len(lot_), 560),
            )
            st.caption(
                "New rules this year: 16 teams, and the three worst records get fewer balls than the teams just above them, "
                "so losing more doesn't help ([how it works](https://www.nba.com/news/nba-draft-lottery-explainer)). These are "
                "each team's own picks: traded picks aren't counted, and neither is the limit on picking first two years in "
                "a row or top five three years in a row."
            )
        st.markdown("#### One team's outlook")
        pick_col, _ = st.columns([2, 3])
        with pick_col:
            team = team_picker("race_team")
        sl_ = P["season_log"]
        if len(sl_) and (sl_["TEAM"] == team).any():
            hist_ = sl_[sl_["TEAM"] == team].copy()
            hist_["DAY"] = pd.to_datetime(hist_["made_at"]).dt.date
            hist_ = hist_.groupby("DAY").last()
            hist_.index = [short_date(d) for d in hist_.index]
            if len(hist_) >= 2:
                fig = make_subplots(specs=[[{"secondary_y": True}]])
                fig.add_trace(
                    go.Scatter(
                        x=hist_.index,
                        y=hist_["Playoffs"],
                        name="Playoff odds",
                        line_color=GREEN,
                        hovertemplate="%{x}: %{y:.0%}<extra></extra>",
                    ),
                    secondary_y=False,
                )
                fig.add_trace(
                    go.Scatter(
                        x=hist_.index,
                        y=hist_["Proj W"],
                        name="Projected wins",
                        line_color=GOLD,
                        hovertemplate="%{x}: %{y:.1f} wins<extra></extra>",
                    ),
                    secondary_y=True,
                )
                fig.update_yaxes(tickformat=".0%", range=[0, 1], secondary_y=False)
                fig.update_layout(height=280, margin=dict(t=40, b=10), title=f"{team}: outlook over time")
                show(fig, "season_trend", f"nba-lab_{team}_outlook_trend")
        if team in P["sim_teams"]:
            w_ = P["sim_wins"][:, P["sim_teams"].index(team)]
            vals, counts = np.unique(w_.astype(int), return_counts=True)
            fig = go.Figure(
                go.Bar(
                    x=vals,
                    y=counts / counts.sum(),
                    marker_color=GREEN,
                    hovertemplate="%{x} wins: %{y:.1%}<extra></extra>",
                )
            )
            fig.update_layout(
                height=280,
                margin=dict(t=40, b=10),
                title=f"{team}: final win total, all simulations",
                xaxis_title="Wins",
                yaxis_title="Share of simulations",
                yaxis_tickformat=".0%",
            )
            show(fig, "season_wins", f"nba-lab_{team}_season_wins")


# ---------- Home ----------
if PAGE == "home":
    ag_, pg_, sch = L["all_games"], L["player_games"], L["schedule"]
    # the model only runs when there are games left to predict (a finished season has none)
    P = load_predictions(season) if games_left(sch) else None
    up = P["upcoming"] if P else pd.DataFrame()
    next_day = up["DATE"].min().date() if len(up) else None
    when = friendly_day(next_day) if next_day else season
    st.caption(f"{next_day:%A, %B} {next_day.day}" if next_day else "Season complete")
    st.markdown(f"# {when} around the league")
    if next_day and next_day < date.today():
        st.warning("These games should be over by now. Use **Pull latest games** in the sidebar to catch up.")

    # ---- the best game of the day: two good teams, close to even ----
    slate = up[up["DATE"].dt.date == next_day] if len(up) else up
    rt_ = L["ratings"]
    if len(slate):
        nick = dict(zip(sch["homeTeam_teamTricode"], sch["homeTeam_teamName"]))
        quality = slate["HOME_TEAM"].map(rt_["NET"]).fillna(0) + slate["AWAY_TEAM"].map(rt_["NET"]).fillna(0)
        r = slate.loc[(quality - slate["PRED_MARGIN"].abs()).idxmax()]

        def form_line(t_):
            g_ = ag_[ag_["TEAM_ABBREVIATION"] == t_].sort_values("GAME_DATE")["WL"].tolist()
            return f"{nick.get(t_, t_)} {g_.count('W')}-{g_.count('L')}, {ui.streak_words(g_)}." if g_ else ""

        home_fav = r["P_HOME"] >= 0.5
        fav = r["HOME_TEAM"] if home_fav else r["AWAY_TEAM"]
        line_team = r["HOME_TEAM"] if r["PRED_MARGIN"] > 0 else r["AWAY_TEAM"]
        line_ = ui.spread(abs(r["PRED_MARGIN"]))
        st.html(
            ui.hero(
                "Game of the night" if len(slate) > 1 else "The only game",
                f"{nick.get(r['AWAY_TEAM'], r['AWAY_TEAM'])} at {nick.get(r['HOME_TEAM'], r['HOME_TEAM'])} · {r['TIP']}",
                " ".join([form_line(r["AWAY_TEAM"]), form_line(r["HOME_TEAM"]), injury_note(r)]),
                [
                    (f"{nick.get(fav, fav)} win", f"{r['P_HOME'] if home_fav else 1 - r['P_HOME']:.0%}"),
                    ("Spread", line_ if line_ == "Pick'em" else f"{line_team} {line_}"),
                ],
                BLUE,
            )
        )

    # ---- what are you here for? ----
    st.markdown("#### What are you here for?")
    paths = [
        ("pred", "Game picks", "Who wins, by how much, and who is sitting."),
        ("props", "Player props", "Projections next to the books, with the why."),
        ("fantasy", "Fantasy", "Rankings, who is heating up, who plays most."),
        ("season", "Teams", "Pick any team: form, lineups, shots, scouting."),
    ]
    for col_, (page_, title_, text_) in zip(st.columns(4), paths):
        col_.button(f"**{title_}**  \n{text_}", key=f"path_{page_}", on_click=go_to, args=(page_,), width="stretch")

    # ---- every game that day ----
    if len(slate):
        st.markdown(f"#### {len(slate)} game{'s' if len(slate) != 1 else ''} · {when}")
        st.html(
            ui.grid(
                ui.game_card(
                    r["AWAY_TEAM"],
                    r["HOME_TEAM"],
                    r["P_HOME"],
                    r["PRED_MARGIN"],
                    r["TIP"],
                    injury_note(r),
                )
                for _, r in slate.iterrows()
            )
        )
        st.caption("Blue = home team's chance. Model picks, for analysis and fun, not betting advice.")

    if ag_.empty:
        st.info("No games yet. Run `python update.py`.")
    else:
        # ---- latest results ----
        last_day = ag_["GAME_DATE"].max()
        day = ag_[ag_["GAME_DATE"] == last_day]
        st.markdown(f"#### Latest results · {pd.to_datetime(last_day):%A, %b %d}")
        cards = []
        for _gid, g2 in day.groupby("GAME_ID"):
            if len(g2) != 2:
                continue
            h = g2[winprob.is_home(g2)]
            h = h.iloc[0] if len(h) else g2.iloc[0]
            a = g2[g2["TEAM_ABBREVIATION"] != h["TEAM_ABBREVIATION"]].iloc[0]
            h_, a_ = h["TEAM_ABBREVIATION"], a["TEAM_ABBREVIATION"]
            cards.append(ui.result_card(a_, a["PTS"], h_, h["PTS"]))
        st.html(ui.grid(cards, "small"))
        if not pg_.empty:
            top = pg_[pg_["GAME_DATE"] == last_day].sort_values("PTS", ascending=False).head(6)
            st.html(
                ui.list_card(
                    "Top performances",
                    [
                        (
                            r_.PLAYER_NAME,
                            f"{r_.TEAM_ABBREVIATION} · {r_.FGM:.0f}/{r_.FGA:.0f} FG, {r_.FG3M:.0f}/{r_.FG3A:.0f} 3P",
                            f"{r_.PTS:.0f} pts, {r_.REB:.0f} reb, {r_.AST:.0f} ast",
                        )
                        for r_ in top.itertuples()
                    ],
                )
            )
        if sch.empty:
            st.caption("Upcoming games and predictions appear after the next `python update.py`.")

        # ---- standings ----
        st.markdown("#### Standings")
        stnd = standings(ag_, L["ratings"])
        e, w = st.columns(2)
        for col_, conf in [(e, "East"), (w, "West")]:
            with col_:
                st.markdown(f"**{conf}**")
                t_ = stnd[stnd["Conf"] == conf][
                    ["#", "Team", "W", "L", "GB", "Net", "Streak"]
                    if PHONE
                    else ["#", "Team", "W", "L", "PCT", "GB", "Net", "Last 10", "Streak"]
                ]
                st.dataframe(
                    t_.style.format(
                        {"PCT": "{:.3f}", "GB": lambda v: "-" if v == 0 else f"{v:.1f}", "Net": "{:+.1f}"}
                    ).background_gradient(subset=["Net"], cmap=ui.DIVERGE, vmin=-10, vmax=10),
                    hide_index=True,
                    width="stretch",
                    height=565,
                    column_config={"#": st.column_config.Column(width=32), "W": st.column_config.Column(width=38)}
                    | {"L": st.column_config.Column(width=38), "Streak": st.column_config.Column(width=60)},
                )

        # ---- leaders ----
        st.markdown("#### League leaders")
        if pg_.empty:
            st.caption("Leaders appear after the next `python update.py` (it now pulls player box scores).")
        else:
            pgs = per_game(pg_)
            min_gp = max(1, int(ag_.groupby("TEAM_ABBREVIATION").size().max() * 0.5))
            q = pgs[pgs["GP"] >= min_gp]
            cats = [
                ("PTS", "Points", "{:.1f}"),
                ("REB", "Rebounds", "{:.1f}"),
                ("AST", "Assists", "{:.1f}"),
                ("STL", "Steals", "{:.1f}"),
                ("BLK", "Blocks", "{:.1f}"),
                ("FG3M", "3-pointers made", "{:.1f}"),
            ]
            cards = []
            for c_, label, fmt in cats:
                t_ = q.sort_values(c_, ascending=False).head(5)
                cards.append(
                    ui.list_card(
                        f"{label} per game",
                        [(r_["PLAYER_NAME"], r_["TEAM"], fmt.format(r_[c_])) for _, r_ in t_.iterrows()],
                    )
                )
            st.html(ui.grid(cards))
            ts = pgs[(pgs["GP"] >= min_gp) & (pgs["FGA"] >= 10 * min_gp)].sort_values("TS%", ascending=False).head(5)
            st.markdown("**Most efficient scorers** (true shooting %, 10+ shots a game)")
            st.markdown("  ·  ".join(f"{r_['PLAYER_NAME']} **{r_['TS%']:.1%}**" for _, r_ in ts.iterrows()))
            st.caption(f"Minimum {min_gp} games played.")

# ---------- Season ----------
if PAGE == "season":
    # ---- headline cards ----
    in_season = games_left(L["schedule"])
    cards = []
    if rk is not None:
        stnd = standings(L["all_games"], L["ratings"]).set_index("Team")
        place = f"{ui.ordinal(int(stnd.loc[team, '#']))} in the {stnd.loc[team, 'Conf']}"
        cards = [
            ui.stat_card("Record", _rec, place),
            ui.stat_card("Net rating", f"{rk['NET']:+.1f}", f"{ui.ordinal(int(rk['NET_RANK']))} in the NBA"),
        ]
        outlook = load_predictions(season)["outlook"] if in_season else None
        if outlook is not None and team in outlook.index:
            o_ = outlook.loc[team]
            wins_ = round(o_["Proj W"])
            cards += [
                ui.stat_card(
                    "Projected finish",
                    f"{wins_}-{82 - wins_}",
                    f"Likely range {o_['W low']:.0f}-{o_['W high']:.0f} wins",
                ),
                ui.stat_card("Playoff odds", ui.odds(o_["Playoffs"]), f"{ui.odds(o_['1 seed'])} to be the 1 seed"),
            ]
        if not in_season:
            cards += [
                ui.stat_card(
                    "Offense", f"{rk['ORTG']:.1f}", f"{ui.ordinal(int(rk['ORTG_RANK']))}, points per 100 poss."
                ),
                ui.stat_card(
                    "Defense", f"{rk['DRTG']:.1f}", f"{ui.ordinal(int(rk['DRTG_RANK']))}, allowed per 100 poss."
                ),
            ]
        st.html(ui.grid(cards, "four"))

    c1, c2, *rest = st.columns(4 if in_season else 2)
    home, road = games[games["HOME"]], games[~games["HOME"]]
    c1.metric(
        "Home",
        f"{(home['WL'] == 'W').sum()}-{(home['WL'] == 'L').sum()}",
        f"{home['PLUS_MINUS'].mean():+.1f} per game" if len(home) else None,
    )
    c2.metric(
        "Road",
        f"{(road['WL'] == 'W').sum()}-{(road['WL'] == 'L').sum()}",
        f"{road['PLUS_MINUS'].mean():+.1f} per game" if len(road) else None,
    )
    if rk is not None and in_season:  # a finished season shows these in the headline cards
        c3, c4 = rest
        c3.metric(f"Offense (#{rk['ORTG_RANK']})", f"{rk['ORTG']:.1f}", help="Points scored per 100 possessions")
        c4.metric(f"Defense (#{rk['DRTG_RANK']})", f"{rk['DRTG']:.1f}", help="Points allowed per 100 possessions")

    # ---- schedule: who they've played, and who's left ----
    sos = schedule_strength(L["all_games"], L["ratings"], L["schedule"], team)
    if rk is not None and not np.isnan(sos["played"]):
        st.subheader("Schedule")
        adj = rk["NET"] + sos["played"]
        has_left = not np.isnan(sos["left"])
        s1, *mid, s3 = st.columns(3 if has_left else 2)
        s1.metric(
            "Schedule so far" if has_left else "Schedule",
            rank_words(sos["played_rank"], sos["n_teams"]),
            f"opponents {sos['played']:+.1f}",
            delta_color="off",
        )
        if has_left:
            mid[0].metric(
                "What's left",
                rank_words(sos["left_rank"], sos["n_teams"]),
                f"opponents {sos['left']:+.1f}",
                delta_color="off",
            )
        s3.metric(
            "Schedule-adjusted net rating",
            f"{adj:+.1f}",
            f"{adj - rk['NET']:+.1f} vs. raw",
            delta_color="off",
            help="Net rating plus how good their opponents were. A +5 team that played tough opponents is better "
            "than a +5 team that beat up on bad ones.",
        )

    # ---- why they win: the Four Factors, with ranks ----
    own_, allowed_ = season_factors(L["all_games"])
    if team in own_.index:
        st.subheader("Why they win (or don't)")
        low_good = "Turnovers (per 100 poss.)"
        rows_ = []
        for f_ in own_.columns:
            fmt_v = "{:.1f}" if f_ == low_good else "{:.1%}"
            rows_.append(
                {
                    "Factor": f_,
                    team: fmt_v.format(own_.loc[team, f_]),
                    "Rank": int(own_[f_].rank(ascending=f_ == low_good, method="min")[team]),
                    "Opponents": fmt_v.format(allowed_.loc[team, f_]),
                    "Defense rank": int(allowed_[f_].rank(ascending=f_ != low_good, method="min")[team]),
                }
            )
        st.dataframe(
            pd.DataFrame(rows_).style.background_gradient(
                subset=["Rank", "Defense rank"], cmap=ui.DIVERGE_R, vmin=1, vmax=len(own_)
            ),
            hide_index=True,
            width="stretch",
        )
        st.caption("The Four Factors, most important first. Rank 1 is best in the league, for both columns.")

    # ---- luck: does the record match the points? ----
    lk_ = luck(L["all_games"])
    if team in lk_.index and lk_.loc[team, ["W", "L"]].sum() >= 10:
        k_ = lk_.loc[team]
        gp_, xw_ = int(k_["W"] + k_["L"]), round(k_["XW"])
        st.subheader("Luck check")
        u1, u2, u3 = st.columns(3)
        u1.metric(
            "Expected record", f"{xw_}-{gp_ - xw_}", help="The record their points scored and allowed usually lead to"
        )
        u2.metric(
            "Wins from luck",
            f"{k_['LUCK']:+.1f}",
            "lucky" if k_["LUCK"] >= 2 else "unlucky" if k_["LUCK"] <= -2 else "about even",
            delta_color="off",
        )
        u3.metric("Games within 5 points", f"{int(k_['CLOSE_W'])}-{int(k_['CLOSE_L'])}")
        st.caption(
            "Luck here = wins beyond what their points say, mostly from close games. It doesn't carry over: in the last "
            "two seasons, a team's luck in the first half said nothing about its second half."
        )

    # ---- real form: rolling 10-game net rating, not single blowouts ----
    gn = game_net_ratings(L["all_games"], team)
    if len(gn) >= 5:
        roll_pts = gn["PTS"].rolling(10, min_periods=5).sum()
        roll = (
            roll_pts / gn["POSS"].rolling(10, min_periods=5).sum()
            - gn["OPTS"].rolling(10, min_periods=5).sum() / gn["OPOSS"].rolling(10, min_periods=5).sum()
        ) * 100
        st.subheader("Form")
        fig = go.Figure()
        fig.add_hline(y=0, line=dict(color="#3a4552"))
        if rk is not None:
            fig.add_hline(
                y=rk["NET"],
                line=dict(color=MUTED, dash="dot"),
                annotation_text=f"Season {rk['NET']:+.1f}",
                annotation_position="top left",
            )
        fig.add_trace(
            go.Scatter(
                x=pd.to_datetime(gn["GAME_DATE"]),
                y=roll,
                mode="lines",
                line=dict(color=ACCENT, width=3),
                customdata=gn[["MATCHUP"]],
                hovertemplate="%{x|%b %d} (%{customdata[0]})<br>Last 10 games: %{y:+.1f} net rating<extra></extra>",
            )
        )
        fig.update_layout(height=300, margin=dict(t=20), yaxis_title="Net rating, last 10 games", showlegend=False)
        show(fig, "form_chart")
        last_ = roll.dropna().iloc[-1]
        st.caption(
            f"Points per 100 possessions scored minus allowed, over each 10-game stretch. {'Right now' if in_season else 'At the finish'}: {last_:+.1f}. "
            "Steadier than single-game margins, so a trend here is a real trend."
        )

    # ---- who drives it: on/off for the regulars ----
    oo = team_on_off(team, season)
    if len(oo):
        names_ = L["player_games"].drop_duplicates("PLAYER_ID").set_index("PLAYER_ID")["PLAYER_NAME"]
        oo = oo[(oo["MIN_ON"] >= 150) & (oo["MIN_OFF"] >= 50)].copy()
        oo["NAME"] = oo["PLAYER_ID"].map(names_).fillna(oo["PLAYER_ID"].astype(str))
        oo = oo.sort_values("MIN_ON", ascending=False).head(9).sort_values("SWING")
        if len(oo):
            st.subheader("Who drives it")
            fig = go.Figure()
            for _, r in oo.iterrows():
                fig.add_trace(
                    go.Scatter(
                        x=[r["NET_OFF"], r["NET_ON"]],
                        y=[r["NAME"], r["NAME"]],
                        mode="lines",
                        line=dict(color="#3a4552", width=4),
                        showlegend=False,
                        hoverinfo="skip",
                    )
                )
            fig.add_trace(
                go.Scatter(
                    x=oo["NET_OFF"],
                    y=oo["NAME"],
                    mode="markers",
                    name="On the bench",
                    marker=dict(color=MUTED, size=12),
                    hovertemplate="%{y} on the bench: %{x:+.1f}<extra></extra>",
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=oo["NET_ON"],
                    y=oo["NAME"],
                    mode="markers",
                    name="On the floor",
                    marker=dict(color=ACCENT, size=14),
                    customdata=oo[["MIN_ON"]],
                    hovertemplate="%{y} on the floor: %{x:+.1f} (%{customdata[0]:.0f} min)<extra></extra>",
                )
            )
            fig.add_vline(x=0, line=dict(color="#3a4552"))
            fig.update_layout(
                height=60 + 42 * len(oo),
                margin=dict(t=30, l=10),
                xaxis_title="Net rating, per 100 possessions",
                legend=dict(orientation="h", y=1.08, x=0),
            )
            show(fig, "on_off_all")
            top_ = oo.iloc[-1]
            st.caption(
                f"Biggest swing: {top_['NAME']}, {top_['NET_ON']:+.1f} with him on the floor vs. "
                f"{top_['NET_OFF']:+.1f} without ({top_['SWING']:+.1f}). On/off also reflects who a player shares "
                "the floor with, so treat it as a lead, not a verdict. Players with 150+ minutes."
            )

    if T["wp"] is not None:
        st.subheader("Comebacks, collapses and thrillers")
        per = (
            T["wp"]
            .groupby("gameId")
            .agg(low=("WP", "min"), high=("WP", "max"), drama=("SWING", lambda s: s.abs().sum()))
        )
        gi = games.set_index("GAME_ID")
        per = per.join(gi[["GAME_DATE", "MATCHUP", "WL", "PTS", "PLUS_MINUS"]], how="inner")
        per["Result"] = (
            per["WL"] + " " + per["PTS"].astype(str) + "-" + (per["PTS"] - per["PLUS_MINUS"]).astype(int).astype(str)
        )
        cols = ["GAME_DATE", "MATCHUP", "Result"]
        k1, k2, k3 = st.columns(3)
        with k1:
            st.markdown("**🔄 Best comebacks** (lowest win chance, still won)")
            st.dataframe(
                per[per["WL"] == "W"]
                .sort_values("low")
                .head(5)[cols + ["low"]]
                .rename(columns={"low": "Low point"})
                .pipe(ui.friendly)
                .style.format({"Date": short_date, "Low point": "{:.0%}"}),
                hide_index=True,
                width="stretch",
            )
        with k2:
            st.markdown("**😬 Worst collapses** (highest win chance, still lost)")
            st.dataframe(
                per[per["WL"] == "L"]
                .sort_values("high", ascending=False)
                .head(5)[cols + ["high"]]
                .rename(columns={"high": "High point"})
                .pipe(ui.friendly)
                .style.format({"Date": short_date, "High point": "{:.0%}"}),
                hide_index=True,
                width="stretch",
            )
        with k3:
            st.markdown("**🎢 Most dramatic** (total win probability movement)")
            st.dataframe(
                per.sort_values("drama", ascending=False)
                .head(5)[cols + ["drama"]]
                .rename(columns={"drama": "Swing"})
                .pipe(ui.friendly)
                .style.format({"Date": short_date, "Swing": "{:.1f}"}),
                hide_index=True,
                width="stretch",
            )
        st.caption("Open any of these in Game recaps to watch the win probability line.")

    with st.expander("Game log: every game, box score line"):
        st.dataframe(
            games.sort_values("GAME_DATE", ascending=False)[
                [
                    "GAME_DATE",
                    "MATCHUP",
                    "WL",
                    "PTS",
                    "PLUS_MINUS",
                    "FG_PCT",
                    "FG3M",
                    "FG3A",
                    "FG3_PCT",
                    "AST",
                    "TOV",
                    "REB",
                ]
            ]
            .pipe(ui.friendly)
            .style.format({"Date": short_date, "+/-": "{:+.0f}", "FG%": "{:.1%}", "3P%": "{:.1%}"}),
            hide_index=True,
            width="stretch",
        )

# ---------- Game ----------
if PAGE == "game":
    g = games.sort_values("GAME_DATE", ascending=False).copy()
    g["LABEL"] = (
        pd.to_datetime(g["GAME_DATE"]).dt.strftime("%b %d")
        + "  "
        + g["MATCHUP"].str.replace(f"{team} ", "")
        + "  ("
        + g["WL"]
        + " "
        + g["PTS"].astype(str)
        + "-"
        + (g["PTS"] - g["PLUS_MINUS"]).astype(int).astype(str)
        + ")"
    )
    # keyed by team + season: a game picked for one team can't linger when you switch teams
    label = st.selectbox("Pick a game", g["LABEL"].tolist(), key=f"game_pick_{team}_{season}")
    match_ = g[g["LABEL"] == label]
    game = match_.iloc[0] if len(match_) else g.iloc[0]
    gid = game["GAME_ID"]
    flow = T["flow"][T["flow"]["gameId"] == gid] if T["flow"] is not None else pd.DataFrame()

    if flow.empty:
        need_pbp(dict(has_pbp=False))
    else:
        st.subheader("How the game went")
        gwp = T["wp"][T["wp"]["gameId"] == gid] if T["wp"] is not None else pd.DataFrame()
        view = (
            st.radio(
                "Chart",
                ["Win probability", "Score margin"],
                horizontal=True,
                key="flow_view",
                label_visibility="collapsed",
            )
            if len(gwp)
            else "Score margin"
        )
        if view == "Win probability":
            fig = go.Figure(
                go.Scatter(
                    x=gwp["MIN"],
                    y=gwp["WP"],
                    mode="lines",
                    line=dict(color=INK, width=2),
                    customdata=gwp[["US", "THEM", "period", "description"]].fillna(""),
                    hovertemplate=(
                        f"<b>{team} %{{y:.0%}}</b><br>Q%{{customdata[2]}}: {team} %{{customdata[0]:.0f}} - "
                        "%{customdata[1]:.0f}<br>%{customdata[3]}<extra></extra>"
                    ),
                )
            )
            fig.add_hrect(y0=0.5, y1=1, fillcolor="rgba(42,157,143,0.08)", line_width=0)
            fig.add_hrect(y0=0, y1=0.5, fillcolor="rgba(209,73,91,0.06)", line_width=0)
            for q in [12, 24, 36]:
                fig.add_vline(x=q, line=dict(color="#3a4552", dash="dot"))
            fig.add_hline(y=0.5, line=dict(color="#888"))
            fig.update_layout(
                height=320,
                margin=dict(t=10),
                xaxis_title="Minutes into the game",
                yaxis=dict(title=f"{team} win probability", tickformat=".0%", range=[0, 1]),
            )
            show(fig, "wp_chart")
            # the plays that moved it most
            top3 = gwp.loc[gwp["SWING"].abs().nlargest(3).index].sort_values("MIN")
            st.markdown("**Plays that decided it**")
            for _, p_ in top3.iterrows():
                secs = p_["SECS_LEFT"] - (4 - p_["period"]) * 720 if p_["period"] <= 4 else p_["SECS_LEFT"]
                qtr = f"Q{int(p_['period'])}" if p_["period"] <= 4 else f"OT{int(p_['period']) - 4}"
                color_ = GREEN if p_["SWING"] > 0 else RED
                st.markdown(
                    f"<div class='nl-play'><span class='when'>{qtr} {int(secs // 60)}:{int(secs % 60):02d}</span>"
                    f"<span class='score'>{team} {p_['US']:.0f}-{p_['THEM']:.0f}</span>"
                    f"<span class='what'>{ui.esc(p_['description'])}</span>"
                    f"<span style='color:{color_};font-weight:600'>{p_['SWING']:+.0%} {team}</span></div>",
                    unsafe_allow_html=True,
                )
            st.caption("Swing = how much one play moved the win probability. Hover the line to see every play.")
        else:
            fig = go.Figure(
                go.Scatter(
                    x=flow["T"] / 60,
                    y=flow["MARGIN"],
                    mode="lines",
                    line=dict(shape="hv", color=INK, width=2),
                    fill="tozeroy",
                    fillcolor="rgba(42,157,143,0.15)",
                    customdata=flow[["US", "THEM", "period"]],
                    hovertemplate=f"Q%{{customdata[2]}}, %{{x:.1f}} min in<br>{team} %{{customdata[0]:.0f}} - %{{customdata[1]:.0f}}<extra></extra>",
                )
            )
            for q in [12, 24, 36]:
                fig.add_vline(x=q, line=dict(color="#3a4552", dash="dot"))
            fig.add_hline(y=0, line=dict(color="#888"))
            fig.update_layout(
                height=300,
                margin=dict(t=10),
                xaxis_title="Minutes into the game",
                yaxis_title=f"{team} lead (+) / trail (-)",
            )
            show(fig, "flow_chart")
        m1, m2, m3 = st.columns(3)
        m1.metric("Final", f"{game['WL']} {game['PTS']}-{int(game['PTS'] - game['PLUS_MINUS'])}")
        m2.metric("Biggest lead", f"{flow['MARGIN'].max():+.0f}")
        m3.metric("Biggest deficit", f"{flow['MARGIN'].min():+.0f}")

        gpbp = T["pbp"][T["pbp"]["gameId"] == gid]
        lg_game = lineup_stats(gpbp, T["lineups"][T["lineups"]["gameId"] == gid], team)
        st.subheader("Recap")
        recap_lines = recap(game, flow, gpbp, team, games, lg_game, gwp)
        st.markdown("\n".join(f"- {line}" for line in recap_lines))
        st.download_button(
            "⬇️ Copy-ready recap (.txt)",
            data=f"{team} {game['MATCHUP'].replace(team + ' ', '')} · {game['GAME_DATE']}\n\n"
            + "\n".join("- " + re.sub(r"\*\*", "", ln) for ln in recap_lines)
            + f"\n\n{BRAND}",
            file_name=f"recap_{team}_{game['GAME_DATE']}.txt",
            mime="text/plain",
        )

        # ---- what decided it: the Four Factors and shot quality ----
        ag_g = L["all_games"][L["all_games"]["GAME_ID"] == gid]
        us_row = ag_g[ag_g["TEAM_ABBREVIATION"] == team]
        them_row = ag_g[ag_g["TEAM_ABBREVIATION"] != team]
        if len(us_row) and len(them_row):
            us_r, them_r = us_row.iloc[0], them_row.iloc[0]
            opp_ = them_r["TEAM_ABBREVIATION"]
            st.subheader("What decided it")
            f_us, f_them = four_factors(us_r, them_r), four_factors(them_r, us_r)
            better_low = {"Turnovers (per 100 poss.)"}
            rows_ = []
            for k in f_us:
                a_, b_ = f_us[k], f_them[k]
                won_ = (a_ < b_) if k in better_low else (a_ > b_)
                pct_ = k != "Turnovers (per 100 poss.)"
                fmt_v = (lambda v: f"{v:.1%}") if pct_ else (lambda v: f"{v:.1f}")
                rows_.append({"Factor": k, team: fmt_v(a_), opp_: fmt_v(b_), "Edge": team if won_ else opp_})
            c1_, c2_ = st.columns([3, 2])
            c1_.dataframe(pd.DataFrame(rows_), hide_index=True, width="stretch")
            extra = int(us_r["FGA"] - them_r["FGA"])
            c1_.caption(
                f"{team} took {abs(extra)} {'more' if extra >= 0 else 'fewer'} shots than {opp_} "
                f"(offensive rebounds {int(us_r['OREB'])}-{int(them_r['OREB'])}, "
                f"turnovers {int(us_r['TOV'])}-{int(them_r['TOV'])}). The Four Factors explain most of any result: "
                "shooting matters most, then turnovers, rebounding, free throws."
            )
            sq_us = shot_quality(shots_all[shots_all["GAME_ID"] == gid], league_zone)
            sq_them = shot_quality(T["opp_shots"][T["opp_shots"]["GAME_ID"] == gid], league_zone)
            with c2_:
                st.markdown("**Hot hand or good looks?**")
                for side_, sq in [(team, sq_us), (opp_, sq_them)]:
                    if sq:
                        d_ = sq["actual"] - sq["expected"]
                        verdict = "shot hot" if d_ >= 5 else "shot cold" if d_ <= -5 else "about as expected"
                        st.markdown(
                            f"**{side_}**: {sq['actual']:.0f} pts on field goals, {sq['expected']:.0f} expected "
                            f"from where they shot ({d_:+.0f}, {verdict})"
                        )
                st.caption(
                    "Expected = what a league-average shooter makes from those spots. Beating it big usually "
                    "means hot shooting that won't repeat; beating it on volume (more shots) is more real."
                )

        box = db.game_box_score(gid)
        if len(box):
            st.subheader("Box score")
            for t_ in [team, game["OPP"]]:
                b_ = box[box["TEAM_ABBREVIATION"] == t_].sort_values("MIN", ascending=False)
                if b_.empty:
                    continue
                tot = b_[[c for c in BOX_COLS if c not in ("MIN", "PLUS_MINUS")]].sum()
                st.markdown(
                    f"**{t_}**  ·  {int(tot['PTS'])} pts, {int(tot['FGM'])}/{int(tot['FGA'])} FG, "
                    f"{int(tot['FG3M'])}/{int(tot['FG3A'])} 3P, {int(tot['FTM'])}/{int(tot['FTA'])} FT, "
                    f"{int(tot['REB'])} reb, {int(tot['AST'])} ast, {int(tot['TOV'])} tov"
                )
                st.dataframe(
                    ui.box_lines(b_.drop(columns="GAME_DATE"))
                    .style.format({"Min": "{:.0f}", "+/-": "{:+.0f}"})
                    .background_gradient(subset=["Pts"], cmap=ui.GOOD, vmin=0, vmax=40),
                    hide_index=True,
                    width="stretch",
                )

        left, right = st.columns([3, 2])
        with left:
            st.subheader("Shots")
            who = st.radio("Show", [team, "Opponent"], horizontal=True, key="game_who")
            gs = (
                shots_all[shots_all["GAME_ID"] == gid]
                if who == team
                else T["opp_shots"][T["opp_shots"]["GAME_ID"] == gid]
            )
            if gs.empty:
                st.info("No shots for this side yet.")
            else:
                st.markdown(f"**{gs['SHOT_MADE_FLAG'].sum()}/{len(gs)} ({gs['SHOT_MADE_FLAG'].mean():.1%})**")
                show(shot_chart(gs, 520), "game_shot_chart")
        with right:
            st.subheader("Lineups this game")
            lg = lg_game
            st.dataframe(
                lg[lg["MIN"] >= 1]
                .sort_values("MIN", ascending=False)[["PLUS_MINUS", "MIN", "LINEUP", "PTS_FOR", "PTS_AGAINST"]]
                .pipe(ui.friendly)
                .style.format({"Min": "{:.1f}", "Scored": "{:.0f}", "Allowed": "{:.0f}", "+/-": "{:+.0f}"})
                .background_gradient(subset=["+/-"], cmap=ui.DIVERGE, vmin=-8, vmax=8),
                hide_index=True,
                width="stretch",
                height=480,
            )

# ---------- Shot Chart ----------
if PAGE == "shots":
    if shots.empty:
        st.info("No shots for this selection.")
    else:
        f1, f2, f3, f4 = st.columns(4)
        who = f1.selectbox("Player", ["Whole team"] + players, key="sc_player")
        quarters = f2.multiselect("Quarter", sorted(shots["PERIOD"].unique()), placeholder="All quarters")
        kind = f3.radio("Shots", ["All", "2s", "3s"], horizontal=True)
        where = f4.radio("Games", ["All", "Home", "Road"], horizontal=True)
        lo, hi = shots["DATE"].min().date(), shots["DATE"].max().date()
        dates = st.slider("Date range", min_value=lo, max_value=hi, value=(lo, hi)) if lo < hi else (lo, hi)

        df = shots
        if who != "Whole team":
            df = df[df["PLAYER_NAME"] == who]
        if quarters:
            df = df[df["PERIOD"].isin(quarters)]
        if kind != "All":
            df = df[df["VALUE"] == (2 if kind == "2s" else 3)]
        if where != "All":
            df = df[df["HOME"] == (where == "Home")]
        df = df[(df["DATE"].dt.date >= dates[0]) & (df["DATE"].dt.date <= dates[1])]

        left, right = st.columns([3, 2])
        with left:
            if df.empty:
                st.info("No shots match those filters.")
            else:
                st.markdown(
                    f"**{df['SHOT_MADE_FLAG'].sum()}/{len(df)} ({df['SHOT_MADE_FLAG'].mean():.1%})**, hover or tap a shot for details"
                )
                shots_view(df, league_zone, "shot_tab_chart")
        with right:
            if not df.empty:
                st.markdown(
                    "**By zone**: points per shot = FG% x shot value. "
                    + ("*vs League* compares to every NBA shot from that zone." if league_zone is not None else "")
                )
                st.dataframe(zone_table(df, league_zone), width="stretch")
                small_sample(len(df))
                if df["ASSISTER"].notna().any():
                    st.markdown("**Who set up the makes**")
                    st.dataframe(
                        df["ASSISTER"].value_counts().rename("Assists").rename_axis("Passer").head(8), width="stretch"
                    )

# ---------- Lineups ----------
if PAGE == "lineups":
    if not need_pbp(T):
        st.subheader("Lineup leaderboard")
        st.markdown(
            "Every five-man group. **Net rating** = points scored minus points allowed per 100 "
            "possessions. +5 is very good, +10 is elite. Click a column to sort."
        )
        lu_src = T["lu_clutch"] if CLUTCH else T["lu_season"]
        # A lineup that's +90 over 20 possessions just had a good night. "Adjusted" pulls every
        # lineup toward 0 by how little it's played: net x poss / (poss + 150). A lineup needs
        # ~150 possessions (several games) before half of its raw number counts.
        size_opts = (
            {"Regulars (30+ min)": 30, "Some minutes (10+)": 10, "Everything": 0}
            if CLUTCH
            else {"Regulars (100+ min)": 100, "Some minutes (30+)": 30, "Everything": 0}
        )
        pick_ = (
            st.segmented_control(
                "Which lineups",
                list(size_opts),
                default=list(size_opts)[1],
                key="lu_size",
                label_visibility="collapsed",
            )
            or list(size_opts)[1]
        )
        board = lu_src[lu_src["MIN"] >= size_opts[pick_]].copy()
        board["ADJ"] = board["NET_RTG"] * board["POSS"] / (board["POSS"] + 150)
        board = board.sort_values("ADJ", ascending=False)
        st.dataframe(
            board[
                ["ADJ", "MIN", "LINEUP", "NET_RTG", "OFF_RTG", "DEF_RTG", "PLUS_MINUS", "POSS"]
                if PHONE  # names are wide: numbers first, or they're all off screen
                else ["LINEUP", "MIN", "POSS", "PLUS_MINUS", "OFF_RTG", "DEF_RTG", "NET_RTG", "ADJ"]
            ]
            .rename(columns={"ADJ": "Adjusted"})
            .pipe(ui.friendly)
            .style.format(
                {
                    "Min": "{:.0f}",
                    "Poss.": "{:.0f}",
                    "+/-": "{:+.0f}",
                    "Offense": "{:.1f}",
                    "Defense": "{:.1f}",
                    "Net rating": "{:+.1f}",
                    "Adjusted": "{:+.1f}",
                }
            )
            .background_gradient(subset=["Adjusted"], cmap=ui.DIVERGE, vmin=-10, vmax=10),
            hide_index=True,
            width="stretch",
        )
        st.caption(
            "Sorted by **Adjusted**: net rating pulled toward 0 for lineups that haven't played much, so a "
            "hot 15 minutes can't top the list. Raw net rating is still there for reference."
        )

        st.divider()
        st.subheader("On / off explorer")
        st.markdown(
            "Pick who must be **on** the floor and who must be **off**. Every shot under those conditions shows up below."
        )
        l1, l2 = st.columns(2)
        on = l1.multiselect("On the floor", players)
        off = l2.multiselect("Off the floor", [p for p in players if p not in on])
        mask = pd.Series(True, index=shots.index)
        for p in on:
            mask &= shots["LINEUP_IDS"].apply(lambda ids, pid=name_to_id[p]: pid in ids)
        for p in off:
            mask &= shots["LINEUP_IDS"].apply(lambda ids, pid=name_to_id[p]: pid not in ids)
        sel, rest = shots[mask], shots[~mask]
        if sel.empty:
            st.info("No shots with that combination.")
        else:
            a, b_ = shooting_line(sel), shooting_line(rest)
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Shots", a["FGA"])
            m2.metric("FG%", f"{a['FG']:.1%}")
            m3.metric("3PT%", f"{a['FG3']:.1%}" if a["FG3A"] else "-")
            m4.metric(
                "Points per shot",
                f"{a['PPS']:.2f}",
                f"{a['PPS'] - b_['PPS']:+.2f} vs. all other shots" if len(rest) else None,
            )
            left, right = st.columns([3, 2])
            with left:
                show(shot_chart(sel), "lineup_tab_chart")
            with right:
                st.markdown("**By zone**")
                st.dataframe(zone_table(sel, league_zone), width="stretch")
            small_sample(len(sel))

# ---------- Schemes ----------
if PAGE == "schemes":
    pt = L["play_types"]
    if pt.empty:
        st.info("No play type data for this season yet. Run `python update.py`.")
    else:
        st.markdown(
            f"**How {team_name} play**, from NBA.com's Synergy play type data: every possession is tagged with "
            "the action that ended it. **Frequency** = how often they run it. **PPP** = points per possession. "
            "**Percentile** = rank vs. the league (100 = best)."
        )
        teams_pt = pt[pt["LEVEL"] == "team"].copy()
        teams_pt["PLAY"] = play_name(teams_pt["PLAY_TYPE"])
        grp = teams_pt["TYPE_GROUPING"].str.lower()
        off_pt, def_pt = teams_pt[grp == "offensive"], teams_pt[grp == "defensive"]

        def profile(df, t):
            mine = df[df["TEAM_ABBREVIATION"] == t].set_index("PLAY")
            lg = df.groupby("PLAY").apply(lambda x: x["PTS"].sum() / x["POSS"].sum(), include_groups=False)
            return (
                pd.DataFrame(
                    {
                        "Frequency": mine["POSS_PCT"],
                        "PPP": mine["PPP"],
                        "League PPP": lg,
                        "Percentile": mine["PERCENTILE"] * 100,
                    }
                )
                .dropna(subset=["Frequency"])
                .sort_values("Frequency", ascending=False)
                .rename_axis("Play type")
            )

        def bar_vs_league(prof, title, key, lower_is_better=False):
            better = (prof["PPP"] < prof["League PPP"]) if lower_is_better else (prof["PPP"] > prof["League PPP"])
            fig = go.Figure()
            fig.add_trace(
                go.Bar(
                    y=prof.index,
                    x=prof["PPP"],
                    orientation="h",
                    name=team,
                    marker_color=[GREEN if b else RED for b in better],
                )
            )
            fig.add_trace(
                go.Scatter(
                    y=prof.index,
                    x=prof["League PPP"],
                    mode="markers",
                    name="League average",
                    marker=dict(symbol="line-ns", size=18, line=dict(width=3, color=INK)),
                )
            )
            fig.update_layout(
                title=title,
                height=420,
                margin=dict(t=40, l=10),
                xaxis_title="Points per possession",
                yaxis=dict(autorange="reversed"),
                legend=dict(orientation="h", y=-0.15),
            )
            show(fig, key)

        fmt = {"Frequency": "{:.1%}", "PPP": "{:.2f}", "League PPP": "{:.2f}", "Percentile": "{:.0f}"}
        a, b = st.columns(2)
        prof_o, prof_d = profile(off_pt, team), profile(def_pt, team)
        with a:
            st.subheader("Offense")
            bar_vs_league(prof_o, f"{team} offense (green = good)", "pt_off")
            st.dataframe(
                prof_o.style.format(fmt).background_gradient(subset=["Percentile"], cmap=ui.DIVERGE, vmin=0, vmax=100),
                width="stretch",
            )
        with b:
            st.subheader("Defense")
            bar_vs_league(prof_d, f"{team} defense (green = good)", "pt_def", lower_is_better=True)
            st.dataframe(
                prof_d.style.format(fmt).background_gradient(subset=["Percentile"], cmap=ui.DIVERGE, vmin=0, vmax=100),
                width="stretch",
            )

        st.divider()
        st.subheader("Who runs what")
        ppl = pt[(pt["LEVEL"] == "player") & (pt["TEAM_ABBREVIATION"] == team)].copy()
        if not ppl.empty and len(prof_o):
            ppl["PLAY"] = play_name(ppl["PLAY_TYPE"])
            choice = st.selectbox("Play type", list(prof_o.index), key="who_runs")
            w = ppl[ppl["PLAY"] == choice].sort_values("POSS", ascending=False)
            st.dataframe(
                w[["PLAYER_NAME", "GP", "POSS", "PPP", "FG_PCT", "TOV_POSS_PCT", "PERCENTILE"]]
                .pipe(ui.friendly)
                .style.format(
                    {
                        "Poss.": "{:.0f}",
                        "Pts per poss.": "{:.2f}",
                        "FG%": "{:.1%}",
                        "Turnover %": "{:.1%}",
                        "Percentile": "{:.0%}",
                    }
                ),
                hide_index=True,
                width="stretch",
            )

    st.divider()
    st.subheader("Who guards whom")
    mu = load_matchups(season)
    if mu.empty:
        st.info("No league-wide matchup data yet. Run `python update.py`.")
    else:
        st.markdown(
            "NBA.com tracks who was guarding whom on every possession. A player guarded by **lots of different "
            "defenders** usually means the defense is **switching**. One defender taking most of the possessions "
            "means a **set matchup**."
        )
        side = st.radio("View", [f"{team} on defense", f"{team} on offense"], horizontal=True, key="mu_side")
        if side.endswith("defense"):
            m = mu[mu["DEF_TEAM"] == team]
        else:
            roster_ids = set(shots_all["PLAYER_ID"])
            m = mu[mu["OFF_PLAYER_ID"].isin(roster_ids)]
        per_off = m.groupby("OFF_PLAYER_NAME").agg(
            poss=("PARTIAL_POSS", "sum"),
            pts=("PLAYER_PTS", "sum"),
            defenders=("DEF_PLAYER_NAME", "nunique"),
        )
        top = (
            m.sort_values("PARTIAL_POSS", ascending=False)
            .drop_duplicates("OFF_PLAYER_NAME")
            .set_index("OFF_PLAYER_NAME")
        )
        per_off["main_defender"] = top["DEF_PLAYER_NAME"]
        per_off["main_share"] = top["PARTIAL_POSS"] / per_off["poss"]
        per_off["pts_per_100"] = per_off["pts"] / per_off["poss"] * 100
        per_off = per_off.sort_values("poss", ascending=False).head(25)
        st.dataframe(
            per_off.rename_axis("Scorer")
            .rename(
                columns={
                    "poss": "Possessions",
                    "pts": "Points",
                    "defenders": "# defenders",
                    "main_defender": "Main defender",
                    "main_share": "Main defender share",
                    "pts_per_100": "Pts per 100 poss",
                }
            )
            .style.format(
                {
                    "Possessions": "{:.0f}",
                    "Points": "{:.0f}",
                    "Main defender share": "{:.0%}",
                    "Pts per 100 poss": "{:.1f}",
                }
            ),
            width="stretch",
        )

    with st.expander("What about positioning and spacing on the floor?"):
        st.markdown(
            "True positioning (where all 10 players stand on every frame) comes from optical tracking cameras. "
            "The NBA and its teams have it, but it isn't public. Play types (which actions), shot locations (where "
            "shots come from), lineups (who's out there) and matchups (who guards whom, switching) get close. "
            "Computer vision on game video is on the roadmap for the real thing."
        )

# ---------- Scouting ----------
if PAGE == "scout":
    ratings = L["ratings"]
    opps = [t for t in ratings.sort_values("NET", ascending=False).index if t != team]
    opp = st.selectbox(
        "Scout an opponent", opps, format_func=lambda t: f"{t}: {ratings.loc[t, 'TEAM']}", key="scout_opp"
    )
    r, b = ratings.loc[opp], ratings.loc[team]

    st.header(f"Scouting report: {r['TEAM']}")
    m = st.columns(5)
    m[0].metric("Record", f"{r['W']}-{r['GP'] - r['W']}")
    m[1].metric(f"Offense (#{r['ORTG_RANK']} in NBA)", f"{r['ORTG']:.1f}", help="Points scored per 100 possessions")
    m[2].metric(f"Defense (#{r['DRTG_RANK']} in NBA)", f"{r['DRTG']:.1f}", help="Points allowed per 100 possessions")
    m[3].metric(f"Net rating (#{r['NET_RANK']})", f"{r['NET']:+.1f}")
    m[4].metric(f"Pace (#{r['PACE_RANK']} fastest)", f"{r['PACE']:.1f}", help="Possessions per game")
    st.caption(
        f"{team} for comparison: offense {b['ORTG']:.1f} (#{b['ORTG_RANK']}), defense {b['DRTG']:.1f} "
        f"(#{b['DRTG_RANK']}), net {b['NET']:+.1f} (#{b['NET_RANK']}), pace {b['PACE']:.1f}."
    )

    h2h = games[games["OPP"] == opp]
    if len(h2h):
        st.markdown(
            "**Already played this season:** "
            + ", ".join(
                f"{pd.to_datetime(row.GAME_DATE):%b %d} {row.WL} {row.PTS}-{int(row.PTS - row.PLUS_MINUS)}"
                for row in h2h.itertuples()
            )
        )

    pt = L["play_types"]
    if not pt.empty:
        tp = pt[pt["LEVEL"] == "team"].copy()
        tp["PLAY"] = play_name(tp["PLAY_TYPE"])
        grp = tp["TYPE_GROUPING"].str.lower()
        off_, def_ = tp[grp == "offensive"], tp[grp == "defensive"]

        def side_(df, t):
            return df[df["TEAM_ABBREVIATION"] == t].set_index("PLAY")[["POSS_PCT", "PPP"]]

        bo, od = side_(off_, team), side_(def_, opp)
        oo, bd = side_(off_, opp), side_(def_, team)
        attack = pd.DataFrame({"freq": bo["POSS_PCT"], "edge": bo["PPP"] - od["PPP"]}).dropna()
        attack["score"] = attack["freq"] * attack["edge"]
        threat = pd.DataFrame({"freq": oo["POSS_PCT"], "edge": oo["PPP"] - bd["PPP"]}).dropna()
        threat["score"] = threat["freq"] * threat["edge"]

        st.subheader("Keys to the game")
        k1, k2 = st.columns(2)
        with k1:
            st.markdown(f"**🟢 Where {team} should attack**")
            for play, row in attack.sort_values("score", ascending=False).head(3).iterrows():
                st.markdown(
                    f"- **{play}**: {team} scores {bo.loc[play, 'PPP']:.2f} per possession "
                    f"({row['freq']:.0%} of their offense), {opp} allows {od.loc[play, 'PPP']:.2f}."
                )
        with k2:
            st.markdown(f"**🔴 What {opp} will try to do**")
            for play, row in oo.sort_values("POSS_PCT", ascending=False).head(3).iterrows():
                extra = f" {team} allows {bd.loc[play, 'PPP']:.2f} on it." if play in bd.index else ""
                st.markdown(
                    f"- **{play}**: {row['POSS_PCT']:.0%} of their offense at {row['PPP']:.2f} per possession.{extra}"
                )
        worst = threat.sort_values("score", ascending=False).head(1)
        if len(worst) and worst["edge"].iloc[0] > 0:
            p = worst.index[0]
            st.warning(
                f"⚠️ Biggest danger: **{p}**. {opp} is better at it ({oo.loc[p, 'PPP']:.2f}) than {team} "
                f"usually allows ({bd.loc[p, 'PPP']:.2f}), and they run it {oo.loc[p, 'POSS_PCT']:.0%} of the time."
            )

    now_ = roster_now(opp, season)
    still_ = " Only players on the team now." if now_ else ""
    their_lu = lineups_used(opp, season, now_)
    if len(their_lu):
        st.subheader(f"{opp}'s lineups")
        st.dataframe(
            their_lu.pipe(ui.friendly).style.format(
                {"Min": "{:.0f}", "Poss.": "{:.0f}", "Offense": "{:.1f}", "Defense": "{:.1f}", "Net rating": "{:+.1f}"}
            ),
            hide_index=True,
            width="stretch",
        )
        st.caption(
            "The ones they use most, with points scored and allowed per 100 possessions. Under about 150 possessions, "
            f"the ratings are mostly luck.{still_}"
        )
    their_plays = go_to_plays(pt, opp, now_) if not pt.empty else pd.DataFrame()
    if len(their_plays):
        st.subheader("What each player does")
        st.dataframe(their_plays, hide_index=True, width="stretch")
        st.caption(
            "The plays each one finishes most: share of their possessions, then points per possession in brackets. "
            f"1.00 is about average overall.{still_}"
        )

    st.subheader(f"How {opp} shoot")
    their = _prep_shots(db.team_shots(TEAMS[opp][0], season))
    if their.empty:
        st.info("No shots for this team yet. Run `python update.py`.")
    else:
        left, right = st.columns([3, 2])
        with left:
            show(shot_chart(their, 540), "scout_chart")
        with right:
            st.markdown("**By zone vs. the league**")
            st.dataframe(zone_table(their, league_zone), width="stretch")
        st.markdown("**Who takes their shots**")
        rows = []
        for name, grp_ in their.groupby("PLAYER_NAME"):
            sl = shooting_line(grp_)
            rows.append(
                {
                    "Player": name,
                    "Shots": sl["FGA"],
                    "FG%": sl["FG"],
                    "3PA": sl["FG3A"],
                    "3P%": sl["FG3"],
                    "eFG%": sl["EFG"],
                    "Share at rim": (grp_["SHOT_ZONE_BASIC"] == "Restricted Area").mean(),
                }
            )
        st.dataframe(
            pd.DataFrame(rows)
            .sort_values("Shots", ascending=False)
            .head(8)
            .style.format({"FG%": "{:.1%}", "3P%": "{:.1%}", "eFG%": "{:.1%}", "Share at rim": "{:.0%}"}, na_rep="-"),
            hide_index=True,
            width="stretch",
        )

    # ---- downloadable report ----
    def _report_html():
        parts = [
            f"<h1>Scouting report: {r['TEAM']}</h1>",
            f"<p class='sub'>Prepared for {team_name} · {season} · {date.today():%b %d, %Y}</p>",
            "<table class='m'><tr>"
            + "".join(f"<th>{k}</th>" for k in ["Record", "Offense", "Defense", "Net", "Pace"])
            + "</tr><tr>"
            + f"<td>{r['W']}-{r['GP'] - r['W']}</td><td>{r['ORTG']:.1f} (#{r['ORTG_RANK']})</td>"
            + f"<td>{r['DRTG']:.1f} (#{r['DRTG_RANK']})</td><td>{r['NET']:+.1f} (#{r['NET_RANK']})</td>"
            + f"<td>{r['PACE']:.1f} (#{r['PACE_RANK']})</td></tr></table>",
            f"<p>{team} for comparison: offense {b['ORTG']:.1f} (#{b['ORTG_RANK']}), defense {b['DRTG']:.1f} "
            f"(#{b['DRTG_RANK']}), net {b['NET']:+.1f} (#{b['NET_RANK']}).</p>",
        ]
        if len(h2h):
            parts.append(
                "<p><b>Already played:</b> "
                + ", ".join(
                    f"{pd.to_datetime(x.GAME_DATE):%b %d} {x.WL} {x.PTS}-{int(x.PTS - x.PLUS_MINUS)}"
                    for x in h2h.itertuples()
                )
                + "</p>"
            )
        if not L["play_types"].empty:
            parts.append(f"<h2>Keys to the game</h2><h3>Where {team} should attack</h3><ul>")
            for play, row in attack.sort_values("score", ascending=False).head(3).iterrows():
                parts.append(
                    f"<li><b>{play}</b>: {team} scores {bo.loc[play, 'PPP']:.2f} per possession "
                    f"({row['freq']:.0%} of their offense), {opp} allows {od.loc[play, 'PPP']:.2f}.</li>"
                )
            parts.append(f"</ul><h3>What {opp} will try to do</h3><ul>")
            for play, row in oo.sort_values("POSS_PCT", ascending=False).head(3).iterrows():
                extra = f" {team} allows {bd.loc[play, 'PPP']:.2f}." if play in bd.index else ""
                parts.append(
                    f"<li><b>{play}</b>: {row['POSS_PCT']:.0%} of their offense at {row['PPP']:.2f} per possession.{extra}</li>"
                )
            parts.append("</ul>")
        if len(their_lu):
            lu_ = ui.friendly(their_lu).round({"Min": 0, "Poss.": 0, "Offense": 1, "Defense": 1, "Net rating": 1})
            lu_ = lu_.astype({"Min": int, "Poss.": int})
            parts.append(f"<h2>Their lineups</h2><p>Most used.{still_}</p>" + lu_.to_html(index=False))
        if len(their_plays):
            parts.append(
                "<h2>What each player does</h2><p>Share of their possessions, and points per possession in brackets."
                f"{still_}</p>" + their_plays.to_html(index=False)
            )
        if not their.empty:
            fig = shot_chart(their, 560)
            fig.update_layout(title=f"{opp}: every shot this season")
            parts.append("<h2>How they shoot</h2>" + fig.to_html(full_html=False, include_plotlyjs=True))
            z = their.groupby("SHOT_ZONE_BASIC")["SHOT_MADE_FLAG"].agg(Attempts="size", FG="mean")
            if league_zone is not None:
                z["League FG"] = league_zone
            parts.append(
                z.sort_values("Attempts", ascending=False).to_html(
                    float_format=lambda v: f"{v:.1%}" if v < 1 else f"{v:.0f}"
                )
            )
            parts.append(
                "<h2>Who takes their shots</h2>"
                + pd.DataFrame(rows)
                .sort_values("Shots", ascending=False)
                .head(8)
                .to_html(index=False, float_format=lambda v: f"{v:.1%}" if v < 1 else f"{v:.0f}", na_rep="-")
            )
        css = (
            "body{font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;max-width:900px;margin:40px auto;color:#222;padding:0 16px}"
            "h1{margin-bottom:0}.sub{color:#777;margin-top:4px}table{border-collapse:collapse;margin:12px 0}"
            "th,td{border:1px solid #ddd;padding:6px 10px;text-align:left}th{background:#f4f4f4}"
            "footer{color:#999;font-size:12px;margin-top:40px}"
        )
        return (
            f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>Scouting: {r['TEAM']}</title>"
            f"<style>{css}</style></head><body>{''.join(parts)}<footer>{BRAND}</footer></body></html>"
        )

    st.download_button(
        "⬇️ Download this scouting report",
        data=_report_html(),
        file_name=f"scouting_{opp}_for_{team}_{season}.html",
        mime="text/html",
        help="Opens in any browser. To make a PDF: open it, then File > Print > Save as PDF.",
    )

    with st.expander("League table (every team's ratings)"):
        st.dataframe(
            ratings.sort_values("NET", ascending=False)[["TEAM", "GP", "W", "ORTG", "DRTG", "NET", "PACE"]]
            .pipe(ui.friendly)
            .style.format({"Offense": "{:.1f}", "Defense": "{:.1f}", "Net rating": "{:+.1f}", "Pace": "{:.1f}"})
            .background_gradient(subset=["Net rating"], cmap=ui.DIVERGE, vmin=-10, vmax=10),
            hide_index=True,
            width="stretch",
        )

# ---------- Defense ----------
if PAGE == "defense":
    opp_shots = T["opp_shots"]
    if opp_shots.empty:
        st.info("No opponent shots yet. Run `python update.py` to pull all 30 teams.")
    else:
        st.markdown(
            f"Every shot opponents took **against {team_name}**, compared to how the whole league shoots from each zone. "
            "Colors are flipped here: **green = opponents shooting worse than usual** (good defense)."
        )
        d1, d2 = st.columns(2)
        opp_pick = d1.selectbox("Opponent", ["All opponents"] + sorted(opp_shots["TEAM_NAME"].unique()), key="def_opp")
        kind_d = d2.radio("Shots", ["All", "2s", "3s"], horizontal=True, key="def_kind")
        od_ = opp_shots if opp_pick == "All opponents" else opp_shots[opp_shots["TEAM_NAME"] == opp_pick]
        if kind_d != "All":
            od_ = od_[od_["VALUE"] == (2 if kind_d == "2s" else 3)]
        m1, m2 = st.columns(2)
        places_ = [{}, {}]
        if opp_pick == "All opponents":  # against one opponent there's nothing to rank
            for i_, against_ in enumerate(shot_defense(L["all_games"])):
                place_ = int(against_[kind_d].rank(method="min")[team])  # 1 = opponents shoot worst
                text_ = f"{'Lowest' if place_ == 1 else ui.ordinal(place_) + ' lowest'} of {len(against_)}"
                places_[i_] = dict(delta=text_, delta_color="off", delta_arrow="off")
        m1.metric("Opponent FG%", f"{od_['SHOT_MADE_FLAG'].mean():.1%}", **places_[0])
        m2.metric("Opponent pts/shot", f"{(od_['SHOT_MADE_FLAG'] * od_['VALUE']).mean():.2f}", **places_[1])
        left, right = st.columns([3, 2])
        with left:
            shots_view(od_, league_zone, "def_chart", defense=True)
        with right:
            st.dataframe(zone_table(od_, league_zone, defense=True), width="stretch")
            small_sample(len(od_))

# ---------- Roster ----------
if PAGE == "roster":
    st.markdown(
        f"Every {team} player's numbers. Click a column header to sort. "
        "For everything on one player, use **Player pages**."
    )
    rows = []
    for name, grp_ in shots.groupby("PLAYER_NAME"):
        sl = shooting_line(grp_)
        corner = grp_[grp_["SHOT_ZONE_BASIC"].str.contains("Corner")]
        rim = grp_[grp_["SHOT_ZONE_BASIC"] == "Restricted Area"]
        rows.append(
            {
                "Player": name,
                "Shots": sl["FGA"],
                "FG%": sl["FG"],
                "3PA": sl["FG3A"],
                "3P%": sl["FG3"],
                "eFG%": sl["EFG"],
                "Corner 3%": corner["SHOT_MADE_FLAG"].mean() if len(corner) else None,
                "Rim FG%": rim["SHOT_MADE_FLAG"].mean() if len(rim) else None,
                "% of shots that are 3s": sl["FG3A"] / sl["FGA"],
                "Pts/shot": sl["PPS"],
            }
        )
    pg_team = (
        L["player_games"][L["player_games"]["TEAM_ABBREVIATION"] == team]
        if not L["player_games"].empty
        else pd.DataFrame()
    )
    if len(pg_team) and not CLUTCH:
        st.markdown("**Per game**")
        pgt = per_game(pg_team).sort_values("MIN", ascending=False)
        st.dataframe(
            pgt[["PLAYER_NAME", "GP", "MIN", "PTS", "REB", "AST", "STL", "BLK", "TOV", "FG%", "3P%", "FT%", "TS%"]]
            .pipe(ui.friendly)
            .style.format(
                {c: "{:.1f}" for c in ["Min", "Pts", "Reb", "Ast", "Stl", "Blk", "TO"]}
                | {c: "{:.1%}" for c in ["FG%", "3P%", "FT%", "TS%"]},
                na_rep="-",
            ),
            hide_index=True,
            width="stretch",
        )
        st.markdown("**Shooting**")
    if rows:
        table = pd.DataFrame(rows).sort_values("Shots", ascending=False)
        pct_cols = ["FG%", "3P%", "eFG%", "Corner 3%", "Rim FG%", "% of shots that are 3s"]
        st.dataframe(
            table.style.format({c: "{:.1%}" for c in pct_cols} | {"Pts/shot": "{:.2f}"}, na_rep="-"),
            hide_index=True,
            width="stretch",
            height=560,
        )
    missed_ = (
        availability.games_missed(L["player_games"], L["all_games"], team)
        if len(pg_team) and not CLUTCH
        else pd.DataFrame()
    )
    if len(missed_):
        missed_ = missed_[missed_["MISSED"] > 0]
    if len(missed_):
        st.markdown("**Games missed, and how they did without him**")
        st.dataframe(
            pd.DataFrame(
                {
                    "Player": missed_["PLAYER_NAME"],
                    "Missed": missed_["MISSED"],
                    "Without him": missed_["W_WITHOUT"].astype(str) + "-" + missed_["L_WITHOUT"].astype(str),
                    "Margin without": missed_["MARGIN_WITHOUT"],
                    "With him": missed_["W_WITH"].astype(str) + "-" + missed_["L_WITH"].astype(str),
                    "Margin with": missed_["MARGIN_WITH"],
                    "Min": missed_["MIN"],
                    "Last game": np.where(missed_["OUT_NOW"], "missed", "played"),
                }
            )
            .style.format({"Margin without": "{:+.1f}", "Margin with": "{:+.1f}", "Min": "{:.0f}"})
            .background_gradient(subset=["Margin without", "Margin with"], cmap=ui.DIVERGE, vmin=-12, vmax=12),
            hide_index=True,
            width="stretch",
        )
        st.caption(
            "Players averaging 15+ minutes, counted from their first game with the team, so someone hurt since opening "
            "night isn't here yet. Any reason counts (injury, rest, coach's choice). Margin = points per game. Under "
            "about 10 games missed, the difference is mostly noise."
        )

# ---------- Player page ----------
if PAGE == "player":
    lp = L["players"]
    lp = lp.sort_values("SHOTS", ascending=False).drop_duplicates("PLAYER_ID")
    options = lp["PLAYER_ID"].tolist()
    label_of = {r.PLAYER_ID: f"{r.PLAYER_NAME} ({r.TEAM_NAME})" for r in lp.itertuples()}
    if st.session_state.get("player") not in options:  # first visit, or he didn't play that season
        st.session_state.player = options[0]
    st.session_state.pp_player = st.session_state.player

    def remember_player():
        st.session_state.player = st.session_state.pp_player

    pid = st.selectbox(
        "Find any player (type to search)",
        options,
        format_func=lambda i: label_of.get(i, str(i)),
        key="pp_player",
        on_change=remember_player,
    )
    hist = load_player_history(pid)
    ps_season = hist[hist["SEASON"] == season] if not hist.empty else hist
    if ps_season.empty:
        st.info("No shots for this player this season.")
    else:
        pname = ps_season["PLAYER_NAME"].iloc[0]
        p_team_name = ps_season["TEAM_NAME"].iloc[-1]
        p_team = next((a for a, v in TEAMS.items() if v[1] == p_team_name), None)
        st.header(f"{pname}")
        st.caption(f"{p_team_name} · {season} · {ps_season['GAME_ID'].nunique()} games with a shot")

        sl = shooting_line(ps_season)
        pool = L["player_shooting"]
        pool = pool[pool["FGA"] >= 150]
        pct = (pool["EFG"] < sl["EFG"]).mean() if len(pool) and sl["FGA"] >= 150 else None
        ranks_ = L["player_ranks"]

        def rank_of(stat):
            """'12th' under a number. Nothing if he hasn't played or shot enough to be ranked."""
            place = ranks_.at[pid, stat] if pid in ranks_.index else float("nan")
            text = None if pd.isna(place) else ui.ordinal(int(place))
            return dict(delta=text, delta_color="off", delta_arrow="off")

        plog = db.player_game_log(pid, season)
        PT = load_team(p_team, season) if p_team else None
        floor_ = on_off(PT["pbp"], PT["lineups"], p_team, pid) if PT and PT["has_pbp"] else None

        def true_shooting(d):
            tries = d["FGA"].sum() + 0.44 * d["FTA"].sum()
            return d["PTS"].sum() / (2 * tries) if tries else float("nan")

        def league_rank(stat, otherwise=""):
            place = rank_of(stat)["delta"]
            return f"{place} in the NBA" if place else otherwise

        # ---- the headline: four numbers, and how he's doing lately ----
        if len(plog):
            avg = plog[["MIN", "PTS", "REB", "AST", "STL", "BLK", "TOV"]].mean()
            tshoot = true_shooting(plog)
            cards = [
                ui.stat_card("Points a game", f"{avg['PTS']:.1f}", league_rank("PTS", f"in {len(plog)} games")),
                ui.stat_card(
                    "Rebounds / assists",
                    f"{avg['REB']:.1f} / {avg['AST']:.1f}",
                    " / ".join(r_ for r_ in (rank_of("REB")["delta"], rank_of("AST")["delta"]) if r_) or "a game",
                ),
                ui.stat_card(
                    "True shooting",
                    "-" if pd.isna(tshoot) else f"{tshoot:.1%}",
                    league_rank("TS", "counts threes and free throws"),
                ),
            ]
            if floor_ is not None and len(floor_) == 2:
                on_, off_ = floor_["NET_RTG"]["On the floor"], floor_["NET_RTG"]["Off the floor"]
                cards.append(ui.stat_card(f"{p_team} with him", f"{on_:+.1f}", f"{off_:+.1f} without, per 100 poss."))
            st.html(ui.grid(cards, "four"))
            if len(plog) >= 20:
                last_ = plog.head(10)  # newest first
                st.markdown(
                    f"**Last 10 games:** {last_['PTS'].mean():.1f} points ({last_['PTS'].mean() - avg['PTS']:+.1f} vs. his season), "
                    f"{last_['REB'].mean():.1f} rebounds, {last_['AST'].mean():.1f} assists, "
                    f"{true_shooting(last_):.1%} true shooting."
                )

        left, right = st.columns([3, 2])
        with left:
            shots_view(ps_season.assign(ASSISTER=None), league_zone, "pp_chart", 560)
        with right:
            st.markdown("**By zone vs. the league**")
            st.dataframe(zone_table(ps_season, league_zone), width="stretch")

        # ---- everything else, one click away ----
        with st.expander("All his numbers and league ranks"):
            m = st.columns(5)
            m[0].metric("Shots", f"{sl['FGA']}")
            m[1].metric("FG%", f"{sl['FG']:.1%}", **rank_of("FG"))
            m[2].metric(f"3P% ({sl['FG3A']} att)", f"{sl['FG3']:.1%}" if sl["FG3A"] else "-", **rank_of("FG3"))
            m[3].metric("eFG%", f"{sl['EFG']:.1%}", **rank_of("EFG"))
            m[4].metric("Pts per shot", f"{sl['PPS']:.2f}", **rank_of("EFG"))  # always twice eFG%, so the same rank
            if len(plog):
                mm = st.columns(7)
                mm[0].metric("Games", len(plog))
                mm[1].metric("Minutes", f"{avg['MIN']:.1f}", **rank_of("MIN"))
                mm[2].metric("Points", f"{avg['PTS']:.1f}", **rank_of("PTS"))
                mm[3].metric("Rebounds", f"{avg['REB']:.1f}", **rank_of("REB"))
                mm[4].metric("Assists", f"{avg['AST']:.1f}", **rank_of("AST"))
                mm[5].metric(
                    "Stocks", f"{avg['STL'] + avg['BLK']:.1f}", help="Steals + blocks per game", **rank_of("STOCKS")
                )
                mm[6].metric(
                    "True shooting",
                    f"{tshoot:.1%}",
                    help="Points per shot attempt, counting free throws. League average is around 57-58%.",
                    **rank_of("TS"),
                )
                if len(ranks_):
                    st.caption(
                        f"Small numbers are league ranks for {season}, among the {len(ranks_)} players in at least 70% of their "
                        f"team's games. Shooting ranks also need 5 shots a game ({ranks_['FG'].count()} players), or 2 threes a "
                        f"game for 3P% ({ranks_['FG3'].count()}). No rank means he hasn't played or shot enough."
                    )

        if len(plog):
            with st.expander(f"Game log: {len(plog)} games"):
                gl = plog.copy()
                gl["Result"] = gl["WL"] + " " + gl["MATCHUP"].str[-9:]
                st.dataframe(
                    ui.box_lines(gl.drop(columns="PLAYER_NAME"))
                    .style.format({"Date": short_date, "Min": "{:.0f}", "+/-": "{:+.0f}"})
                    .background_gradient(subset=["Pts"], cmap=ui.GOOD, vmin=0, vmax=40),
                    hide_index=True,
                    width="stretch",
                    height=420,
                )

        pt = L["play_types"]
        ppt = (
            pt[(pt["LEVEL"] == "player") & (pt.get("PLAYER_ID", pd.Series(dtype=float)) == pid)] if not pt.empty else pt
        )
        if not ppt.empty:
            ppt = ppt.assign(PLAY=play_name(ppt["PLAY_TYPE"])).sort_values("POSS", ascending=False)
            top_ = " and ".join(ppt["PLAY"].head(2).str.lower())
            with st.expander(f"How he scores: mostly {top_}"):
                fig = go.Figure(
                    go.Bar(
                        x=ppt["PLAY"],
                        y=ppt["POSS"],
                        marker_color=GREEN,
                        text=ppt["PPP"].map("{:.2f} PPP".format),
                        textposition="outside",
                        customdata=ppt["PERCENTILE"],
                        hovertemplate="%{x}<br>%{y} possessions<br>Percentile: %{customdata:.0%}<extra></extra>",
                    )
                )
                fig.update_layout(height=360, margin=dict(t=20), yaxis_title="Possessions")
                show(fig, "pp_pt")

        with st.expander("Shooting trends: rolling 10 games"):
            pgm = (
                ps_season.groupby(["GAME_ID", "DATE"])
                .apply(
                    lambda d: pd.Series(
                        {
                            "FGA": len(d),
                            "FGM": d["SHOT_MADE_FLAG"].sum(),
                            "FG3A": (d["VALUE"] == 3).sum(),
                            "FG3M": d.loc[d["VALUE"] == 3, "SHOT_MADE_FLAG"].sum(),
                        }
                    ),
                    include_groups=False,
                )
                .reset_index()
                .sort_values("DATE")
            )
            roll = pgm[["FGA", "FGM", "FG3A", "FG3M"]].rolling(10, min_periods=3).sum()
            pgm["eFG%"] = (roll["FGM"] + 0.5 * roll["FG3M"]) / roll["FGA"]
            pgm["3P%"] = roll["FG3M"] / roll["FG3A"]
            t1, t2 = st.columns(2)
            with t1:
                fig = go.Figure()
                fig.add_trace(go.Scatter(x=pgm["DATE"], y=pgm["eFG%"], name="eFG%", line=dict(color=GREEN, width=3)))
                fig.add_trace(go.Scatter(x=pgm["DATE"], y=pgm["3P%"], name="3P%", line=dict(color=GOLD, width=2)))
                fig.update_layout(
                    height=320,
                    margin=dict(t=30),
                    yaxis_tickformat=".0%",
                    title="Shooting",
                    legend=dict(orientation="h", y=-0.2),
                )
                show(fig, "pp_trend_eff")
            with t2:
                fig = go.Figure(go.Bar(x=pgm["DATE"], y=pgm["FGA"], name="Shots that game", marker_color=MUTED))
                fig.add_trace(
                    go.Scatter(
                        x=pgm["DATE"],
                        y=pgm["FGA"].rolling(10, min_periods=3).mean(),
                        name="10-game average",
                        line=dict(color=INK, width=3),
                    )
                )
                fig.update_layout(
                    height=320, margin=dict(t=30), title="Shot volume", legend=dict(orientation="h", y=-0.2)
                )
                show(fig, "pp_trend_vol")

        mu_o, mu_d = db.player_matchups(pid, season), db.player_defense(pid, season)
        if len(mu_o) or len(mu_d):
            with st.expander("Matchups: who guards him, and who he guards"):
                a, b = st.columns(2)
                with a:
                    st.markdown("**Who guards him most**")
                    if len(mu_o):
                        st.dataframe(
                            mu_o.sort_values("PARTIAL_POSS", ascending=False)
                            .head(10)[
                                [
                                    "DEF_PLAYER_NAME",
                                    "DEF_TEAM",
                                    "PARTIAL_POSS",
                                    "PLAYER_PTS",
                                    "MATCHUP_FGM",
                                    "MATCHUP_FGA",
                                ]
                            ]
                            .rename(
                                columns={
                                    "DEF_PLAYER_NAME": "Defender",
                                    "DEF_TEAM": "Team",
                                    "PARTIAL_POSS": "Poss",
                                    "PLAYER_PTS": "Pts",
                                    "MATCHUP_FGM": "FG made",
                                    "MATCHUP_FGA": "FG att.",
                                }
                            )
                            .style.format(
                                {"Poss": "{:.0f}", "Pts": "{:.0f}", "FG made": "{:.0f}", "FG att.": "{:.0f}"}
                            ),
                            hide_index=True,
                            width="stretch",
                        )
                        st.caption(f"Guarded by {mu_o['DEF_PLAYER_NAME'].nunique()} different defenders this season.")
                with b:
                    st.markdown("**Who he guards most**")
                    if len(mu_d):
                        d_ = mu_d.sort_values("PARTIAL_POSS", ascending=False).head(10)
                        d_ = d_.assign(PPP=d_["PLAYER_PTS"] / d_["PARTIAL_POSS"])
                        st.dataframe(
                            d_[["OFF_PLAYER_NAME", "PARTIAL_POSS", "PLAYER_PTS", "PPP"]]
                            .rename(
                                columns={
                                    "OFF_PLAYER_NAME": "Scorer",
                                    "PARTIAL_POSS": "Poss",
                                    "PLAYER_PTS": "Pts allowed",
                                    "PPP": "Pts per poss",
                                }
                            )
                            .style.format({"Poss": "{:.0f}", "Pts allowed": "{:.0f}", "Pts per poss": "{:.2f}"}),
                            hide_index=True,
                            width="stretch",
                        )

        if floor_ is not None:
            with st.expander("On / off: how his team plays with him vs. without him"):
                st.dataframe(
                    floor_[["MIN", "POSS", "PLUS_MINUS", "OFF_RTG", "DEF_RTG", "NET_RTG"]]
                    .rename_axis("")
                    .pipe(ui.friendly)
                    .style.format(
                        {
                            "Min": "{:.0f}",
                            "Poss.": "{:.0f}",
                            "+/-": "{:+.0f}",
                            "Offense": "{:.1f}",
                            "Defense": "{:.1f}",
                            "Net rating": "{:+.1f}",
                        }
                    ),
                    width="stretch",
                )
                st.caption(
                    "On/off is noisy: it also reflects who he plays with and against. Read it next to everything else."
                )

        deal_ = db.contracts()
        covered_ = len(deal_) and (deal_["SEASON_ID"] == db.season_id(season)).any()
        deal_ = (
            deal_[(deal_["PLAYER_ID"] == pid) & (deal_["SEASON_ID"] >= db.season_id(season))] if len(deal_) else deal_
        )
        if len(deal_):
            deal_ = deal_.sort_values(["SEASON_ID", "SALARY"], ascending=[True, False])
            now_ = deal_.loc[deal_["SEASON_ID"] == db.season_id(season), "SALARY"].sum()
            with st.expander("Contract" + (f": {ui.money(now_)} this season" if now_ else "")):
                st.html(
                    ui.grid(
                        [
                            ui.stat_card(
                                db.season_from_id(r.SEASON_ID),
                                ui.money(r.SALARY),
                                f"{r.TEAM_ABBREVIATION} · {r.OPTION} option" if r.OPTION else r.TEAM_ABBREVIATION,
                            )
                            for r in deal_.itertuples()
                        ],
                        "small",
                    )
                )
                two_ = deal_["SEASON_ID"].duplicated().any()
                st.caption(SALARY_CREDIT + (" Two teams in one season: an old team still owes money." if two_ else ""))
        elif covered_:
            st.caption("No contract listed. That's common for two-way and very short deals.")

        ranked_ = {s_: b_[b_["PLAYER_ID"] == pid] for s_ in ALL_TIME for b_ in [load_all_time(s_)]} if len(plog) else {}
        ranked_ = {s_: b_.iloc[0] for s_, b_ in ranked_.items() if len(b_)}
        if ranked_:
            best_ = min(ranked_, key=lambda s_: ranked_[s_]["PLACE"])
            high_ = ranked_[best_]["PLACE"] <= 250  # further down it isn't worth a headline
            title_ = f"All-time: {ui.ordinal(ranked_[best_]['PLACE'])} in {ALL_TIME[best_].lower()}"
            with st.expander(title_ if high_ else "Career totals and all-time places"):
                st.dataframe(
                    pd.DataFrame(
                        {
                            "Career": {ALL_TIME[s_]: v_[s_] for s_, v_ in ranked_.items()},
                            "All-time": {ALL_TIME[s_]: ui.ordinal(v_["PLACE"]) for s_, v_ in ranked_.items()},
                            "Next up": {ALL_TIME[s_]: v_["NEXT"] for s_, v_ in ranked_.items()},
                            "To pass": {ALL_TIME[s_]: v_["NEED"] for s_, v_ in ranked_.items()},
                        }
                    ).style.format({"Career": "{:,.0f}", "To pass": "{:,.0f}"}, na_rep="-"),
                    width="stretch",
                )
                st.caption("Regular season, through his latest game. More on the All-time page.")

        if hist["SEASON"].nunique() > 1:
            with st.expander("Season by season"):
                rows = []
                for s_, grp_ in hist.groupby("SEASON"):
                    sl_ = shooting_line(grp_)
                    rows.append(
                        {
                            "Season": s_,
                            "Team": grp_["TEAM_NAME"].iloc[-1],
                            "Shots": sl_["FGA"],
                            "FG%": sl_["FG"],
                            "3P%": sl_["FG3"],
                            "eFG%": sl_["EFG"],
                            "Pts/shot": sl_["PPS"],
                            "Share of 3s": sl_["FG3A"] / sl_["FGA"],
                            "Share at rim": (grp_["SHOT_ZONE_BASIC"] == "Restricted Area").mean(),
                        }
                    )
                hs = pd.DataFrame(rows).sort_values("Season")
                st.dataframe(
                    hs.style.format(
                        {
                            "FG%": "{:.1%}",
                            "3P%": "{:.1%}",
                            "eFG%": "{:.1%}",
                            "Pts/shot": "{:.2f}",
                            "Share of 3s": "{:.0%}",
                            "Share at rim": "{:.0%}",
                        },
                        na_rep="-",
                    ),
                    hide_index=True,
                    width="stretch",
                )
                fig = go.Figure()
                fig.add_trace(
                    go.Scatter(
                        x=hs["Season"], y=hs["eFG%"], name="eFG%", mode="lines+markers", line=dict(color=GREEN, width=3)
                    )
                )
                fig.add_trace(
                    go.Scatter(
                        x=hs["Season"],
                        y=hs["Share of 3s"],
                        name="Share of shots that are 3s",
                        mode="lines+markers",
                        line=dict(color=GOLD, width=2),
                    )
                )
                fig.update_layout(
                    height=320, margin=dict(t=20), yaxis_tickformat=".0%", legend=dict(orientation="h", y=-0.2)
                )
                show(fig, "pp_hist")
        else:
            st.caption(
                "Season-by-season history shows up here once past seasons are in the database "
                "(`python update.py --season 2025-26`)."
            )

        with st.expander("Shareable player card"):
            st.caption(
                "One image with the shot chart, key numbers and zones vs. the league. "
                "Hover it and click the 📷 camera icon to download a high-res PNG."
            )
            show(
                player_card(ps_season, pname, p_team_name, season, sl, pct, league_zone),
                "pp_card",
                filename=f"{pname}_{season}_player_card",
                brand=False,
            )

# ---------- Compare ----------
if PAGE == "compare":
    st.markdown("### Compare players")
    st.markdown("Any two players in the league, side by side.")
    lp = L["players"].sort_values("SHOTS", ascending=False).drop_duplicates("PLAYER_ID")
    options = lp["PLAYER_ID"].tolist()
    label_of = {r.PLAYER_ID: f"{r.PLAYER_NAME} ({r.TEAM_NAME})" for r in lp.itertuples()}
    c1, c2 = st.columns(2)
    pa = c1.selectbox(
        "Player A",
        options,
        index=0,
        format_func=lambda i: label_of.get(i, str(i)),
        key="cmp_a",
    )
    pb = c2.selectbox(
        "Player B",
        options,
        index=min(1, len(options) - 1),
        format_func=lambda i: label_of.get(i, str(i)),
        key="cmp_b",
    )
    ha, hb = load_player_history(pa), load_player_history(pb)
    da, dbb = ha[ha["SEASON"] == season], hb[hb["SEASON"] == season]
    na_ = da["PLAYER_NAME"].iloc[0] if len(da) else label_of.get(pa)
    nb_ = dbb["PLAYER_NAME"].iloc[0] if len(dbb) else label_of.get(pb)

    def profile_row(df):
        sl = shooting_line(df)
        return {
            "Shots": sl["FGA"],
            "FG%": sl["FG"],
            "3P%": sl["FG3"],
            "eFG%": sl["EFG"],
            "Pts per shot": sl["PPS"],
            "Share of shots: rim": (df["SHOT_ZONE_BASIC"] == "Restricted Area").mean(),
            "Share of shots: mid-range": (df["SHOT_ZONE_BASIC"] == "Mid-Range").mean(),
            "Share of shots: 3s": (df["VALUE"] == 3).mean(),
        }

    comp = pd.DataFrame({na_: profile_row(da), nb_: profile_row(dbb)})
    shown = comp.copy().astype(object)
    for r_ in comp.index:
        for col in comp.columns:
            v = comp.loc[r_, col]
            shown.loc[r_, col] = (
                "-"
                if pd.isna(v)
                else ("{:.0f}" if r_ == "Shots" else "{:.2f}" if r_ == "Pts per shot" else "{:.1%}").format(v)
            )
    st.table(shown)

    s1, s2 = st.columns(2)
    for col, name, df_, key in [(s1, na_, da, "cmp_chart_a"), (s2, nb_, dbb, "cmp_chart_b")]:
        with col:
            st.markdown(f"**{name}**: {df_['SHOT_MADE_FLAG'].sum()}/{len(df_)}")
            show(shot_chart(df_, 480), key)

    st.markdown("**Zone by zone**")
    za = da.groupby("SHOT_ZONE_BASIC")["SHOT_MADE_FLAG"].agg(["size", "mean"])
    zb = dbb.groupby("SHOT_ZONE_BASIC")["SHOT_MADE_FLAG"].agg(["size", "mean"])
    zz = pd.DataFrame(
        {f"{na_} shots": za["size"], f"{na_} FG%": za["mean"], f"{nb_} shots": zb["size"], f"{nb_} FG%": zb["mean"]}
    )
    if league_zone is not None:
        zz["League FG%"] = league_zone
    zz = zz.rename(index=ui.ZONE_NAMES).rename_axis("Zone")
    st.dataframe(
        zz.style.format({c: ("{:.1%}" if "FG%" in c else "{:.0f}") for c in zz.columns}, na_rep="-"), width="stretch"
    )

    pt = L["play_types"]
    if not pt.empty and "PLAYER_ID" in pt:
        ppl = pt[(pt["LEVEL"] == "player") & (pt["PLAYER_ID"].isin([pa, pb]))].copy()
        if not ppl.empty:
            ppl["PLAY"] = play_name(ppl["PLAY_TYPE"])
            st.markdown("**How they get their points** (bar = possessions, label = points per possession)")
            fig = go.Figure()
            for pid_, name, color in [(pa, na_, GREEN), (pb, nb_, BLUE)]:
                part = ppl[ppl["PLAYER_ID"] == pid_]
                fig.add_trace(
                    go.Bar(
                        x=part["PLAY"],
                        y=part["POSS"],
                        name=name,
                        marker_color=color,
                        text=part["PPP"].map("{:.2f}".format),
                        textposition="outside",
                    )
                )
            fig.update_layout(
                barmode="group",
                height=380,
                margin=dict(t=20),
                yaxis_title="Possessions",
                legend=dict(orientation="h", y=1.1),
            )
            show(fig, "cmp_pt")

# ---------- All-time ----------
if PAGE == "alltime":
    st.markdown("### All-time")
    careers_ = load_careers()
    if careers_.empty:
        st.info("Career totals aren't here yet. They come with the next daily update.")
    else:
        stat_ = st.pills("Stat", list(ALL_TIME), format_func=ALL_TIME.get, default="PTS", label_visibility="collapsed")
        stat_ = stat_ or "PTS"
        word_ = ALL_TIME[stat_].lower()
        board_ = load_all_time(stat_)
        climb_ = board_[board_["ACTIVE"] & (board_["PLACE"] <= 100)]
        soon_ = climb_.dropna(subset=["GAMES"]).sort_values(["GAMES", "PLACE"]).head(4)
        if len(soon_):
            st.markdown("**Next to move up** (top 100, at this season's pace)")
            st.html(
                ui.grid(
                    [
                        ui.stat_card(
                            r_.PLAYER_NAME,
                            f"{ui.ordinal(r_.PLACE)}",
                            f"{r_.NEED:,.0f} {word_ if r_.NEED != 1 else word_.replace('games', 'game')} to pass "
                            f"{r_.NEXT}, about {r_.GAMES:.0f} game{'' if r_.GAMES == 1 else 's'}",
                        )
                        for r_ in soon_.itertuples()
                    ],
                    "four",
                )
            )
        left, right = st.columns(2)
        with left:
            st.markdown(f"**Most {word_} ever**")
            top_ = board_.head(50)
            st.dataframe(
                pd.DataFrame(
                    {
                        "#": top_["PLACE"],
                        "Player": top_["PLAYER_NAME"] + top_["ACTIVE"].map({True: " ●", False: ""}),
                        "Total": top_[stat_],
                        "Per game": top_[stat_] / top_["GP"] if stat_ != "GP" else None,
                        "Years": career_years(top_),
                    }
                )
                .dropna(axis=1, how="all")
                .style.format({"Total": "{:,.0f}", "Per game": "{:.1f}"}),
                hide_index=True,
                width="stretch",
                height=520,
            )
            st.caption("● = has played this season.")
        with right:
            st.markdown("**Active players in the top 100**")
            st.dataframe(
                pd.DataFrame(
                    {
                        "#": climb_["PLACE"],
                        "Player": climb_["PLAYER_NAME"],
                        "Total": climb_[stat_],
                        "Next up": climb_["NEXT"].fillna("Nobody: he's first"),
                        "To pass": climb_["NEED"],
                        "Games": climb_["GAMES"],
                    }
                ).style.format({"Total": "{:,.0f}", "To pass": "{:,.0f}", "Games": "{:.0f}"}, na_rep="-"),
                hide_index=True,
                width="stretch",
                height=520,
            )
            st.caption("Games = how many it would take at what he's averaging this season.")

        st.markdown("**Compare careers, any era**")
        name_of = (careers_["PLAYER_NAME"] + " (" + career_years(careers_) + ")").set_axis(careers_["PLAYER_ID"])
        by_points = careers_.sort_values("PTS", ascending=False)["PLAYER_ID"].tolist()
        picked_ = st.multiselect(
            "Players (up to four)",
            by_points,
            default=by_points[:2],
            max_selections=4,
            format_func=name_of.get,
        )
        if picked_:
            st.dataframe(career_table(careers_, picked_), width="stretch")
            st.caption(
                "The place in brackets is where he ranks all-time in the total. A dash means the league didn't count it yet: "
                "steals and blocks started in 1973-74, threes in 1979-80. Eras differ in pace and in the three-point line, "
                "so totals favor some and averages favor others."
            )
        st.caption(
            "Regular season only, this season included. Always up to date, whatever season is picked in the menu."
        )

# ---------- Fantasy ----------
if PAGE == "fantasy":
    pg_ = L["player_games"]
    st.markdown("### Fantasy")
    if pg_.empty:
        st.info("Needs player box scores. Run `python update.py`.")
    else:
        live = games_left(L["schedule"])  # a finished season has no next week to plan for
        fmt_ = (
            st.segmented_control(
                "Scoring",
                [*fantasy.FORMATS, "9 categories", "My league"],
                default="Standard",
                key="fan_format",
                label_visibility="collapsed",
            )
            or "Standard"
        )
        if fmt_ == "My league":
            weights = fantasy.load_league()
            names_ = {**{s: ui.COLUMN_NAMES[s] for s in fantasy.STATS}, "DD": "Double-double", "TD": "Triple-double"}
            edited = st.data_editor(
                pd.DataFrame([{names_[k]: float(weights.get(k, 0)) for k in names_}]),
                hide_index=True,
                width="stretch",
                key="fan_league",
            ).iloc[0]
            weights = {k: float(edited[v]) for k, v in names_.items() if pd.notna(edited[v]) and edited[v]}
            fantasy.save_league(weights)
            st.caption("Type in what your league pays for each stat. It's saved on this computer.")
        elif fmt_ in fantasy.FORMATS:
            weights = fantasy.FORMATS[fmt_]
            st.caption(
                " · ".join(
                    f"{ {'DD': 'Double-double', 'TD': 'Triple-double'}.get(k) or ui.COLUMN_NAMES[k] } {v:+g}"
                    for k, v in weights.items()
                )
                + ". Sites change their defaults now and then: check yours, or use My league."
            )

        if fmt_ == "9 categories":
            min_gp = max(1, int(pg_.groupby("TEAM_ABBREVIATION")["GAME_ID"].nunique().max() * 0.4))
            cats = fantasy.categories(pg_, min_gp).reset_index(drop=True)
            st.markdown(
                "How much better than a typical rostered player, in each category. **+1** is clearly helpful, **+2** is "
                "elite, and minus hurts you. Shooting percentages count how many shots a player takes."
            )
            cats.insert(0, "#", range(1, len(cats) + 1))
            names_ = {"TOTAL": "Total", "FG3M": "3s"}
            num_ = [names_.get(c, ui.COLUMN_NAMES.get(c, c)) for c in fantasy.CATEGORIES]
            st.dataframe(
                cats[["#", "PLAYER_NAME", "TEAM", "GP", "TOTAL", *fantasy.CATEGORIES]]
                .head(200)
                .rename(columns=names_)
                .pipe(ui.friendly)
                .style.format({c: "{:+.1f}" for c in [*num_, "Total"]})
                .background_gradient(subset=num_, cmap=ui.DIVERGE, vmin=-2.5, vmax=2.5),
                hide_index=True,
                width="stretch",
                height=640,
            )
            st.caption(f"Players with {min_gp}+ games. Turnovers are flipped, so plus always means good.")
        else:
            next7 = fantasy.week(L["schedule"], date.today())
            fan = fantasy.players(pg_, weights, next7)
            fan = fan[fan["GP"] >= 5].sort_values("AVG", ascending=False)
            fan.insert(0, "RANK", range(1, len(fan) + 1))
            fan["STATUS"] = ""
            if live:
                away_ = pd.to_datetime(fan["LAST_PLAYED"]) < pd.Timestamp(date.today()) - pd.Timedelta(days=14)
                fan.loc[away_, "STATUS"] = "Last played " + fan.loc[away_, "LAST_PLAYED"].map(short_date)
                fan.loc[away_, "WEEK"] = 0.0  # out for two weeks or more: don't count on him this week
                inj_ = db.injuries_latest()
                if len(inj_):
                    inj_ = inj_[inj_["status"] != "Available"].drop_duplicates("player", keep="last")
                    listed = fan["PLAYER_NAME"].map(plain).map(inj_.set_index(inj_["player"].map(plain))["status"])
                    fan["STATUS"] = fan["STATUS"].where(listed.isna() | away_, listed)
            base_ = {"RANK": "#", "AVG": "Per game", "LAST5": "Last 5", "SPREAD": "Swing", "STATUS": "Status"}
            base_ |= {"GAMES": "Games, 7 days", "WEEK": "Next 7 days", "MIN5": "Min, last 5"}

            rank_tab, rise_tab, sched_tab = st.tabs(["Rankings", "Risers", "Schedule"])
            with rank_tab:
                cols_ = ["RANK", "PLAYER_NAME", "TEAM", "AVG", "LAST5", "SPREAD"]
                order_ = "AVG"
                if live:
                    cols_ += ["GAMES", "WEEK", "STATUS"]
                    sort_ = st.segmented_control(
                        "Sort by",
                        ["Season", "Next 7 days"],
                        default="Season",
                        key="fan_sort",
                        label_visibility="collapsed",
                    )
                    order_ = "WEEK" if sort_ == "Next 7 days" else "AVG"
                pick_col, _ = st.columns([2, 3])
                with pick_col:
                    only_ = team_filter("fan_team")
                t_ = fan[fan["TEAM"] == only_] if only_ else fan
                t_ = t_.sort_values(order_, ascending=False).head(200)
                heat = base_[order_]
                st.dataframe(
                    t_[cols_]
                    .rename(columns=base_)
                    .pipe(ui.friendly)
                    .style.format(
                        {"Per game": "{:.1f}", "Last 5": "{:.1f}", "Swing": "±{:.0f}"}
                        | ({"Next 7 days": "{:.0f}"} if live else {})
                    )
                    .background_gradient(subset=[heat], cmap=ui.GOOD, vmin=t_[order_].min(), vmax=t_[order_].max()),
                    hide_index=True,
                    width="stretch",
                    height=640,
                )
                st.caption(
                    "Swing = how far a typical night lands from the average: smaller is steadier."
                    + (
                        " Next 7 days = projected points per game (70% season, 30% last 5) x games x how much their "
                        "opponents give up. It assumes the player plays every game, so check Status. Anyone who hasn't "
                        "played in two weeks gets 0."
                        if live
                        else ""
                    )
                )
            with rise_tab:
                # no ownership data here, so "probably available" = outside the season's top 100
                r_ = fan[(fan["RANK"] > 100) & (fan["GP"] >= 8) & (fan["MIN5"] >= 18) & (fan["STATUS"] == "")].copy()
                r_["UP"] = r_["LAST5"] - r_["AVG"]
                r_["MIN_UP"] = r_["MIN5"] - r_["MIN"]
                r_ = r_[r_["UP"] > 0].sort_values("UP", ascending=False).head(20)
                st.markdown(
                    "Players outside the season's top 100 who are beating their average over the last 5 games. "
                    "**More minutes** is the part most likely to last; a hot week on the same minutes usually isn't."
                )
                if r_.empty:
                    st.caption("Nobody fits right now.")
                else:
                    st.dataframe(
                        r_[
                            ["PLAYER_NAME", "TEAM", "LAST5", "AVG", "UP", "MIN5", "MIN_UP"]
                            + (["GAMES", "WEEK"] if live else [])
                        ]
                        .rename(columns=base_ | {"UP": "Change", "MIN_UP": "More minutes"})
                        .pipe(ui.friendly)
                        .style.format(
                            {"Last 5": "{:.1f}", "Per game": "{:.1f}", "Change": "{:+.1f}", "Min, last 5": "{:.0f}"}
                            | {"More minutes": "{:+.0f}"}
                            | ({"Next 7 days": "{:.0f}"} if live else {})
                        )
                        .background_gradient(subset=["More minutes"], cmap=ui.DIVERGE, vmin=-8, vmax=8),
                        hide_index=True,
                        width="stretch",
                    )
                    st.caption("Five games is a small sample: a lead to look into, not a verdict.")
            with sched_tab:
                if next7.empty:
                    st.caption("No games in the next 7 days." if live else "This season is over.")
                else:
                    easy = fantasy.allowed(pg_, fantasy.points(pg_, weights))
                    n7 = next7.assign(
                        DAY=next7["DATE"].dt.strftime("%a %d"),
                        GAME=np.where(next7["HOME"], "vs ", "@ ") + next7["OPP"],
                        EASY=next7["OPP"].map(easy),
                    )
                    days_ = list(dict.fromkeys(n7["DAY"]))
                    grid_ = n7.pivot(index="TEAM", columns="DAY", values="GAME")[days_].fillna("")
                    heat_ = n7.pivot(index="TEAM", columns="DAY", values="EASY")[days_].fillna(1.0)
                    b2b = n7.groupby("TEAM")["DATE"].apply(lambda d: int((d.diff().dt.days == 1).sum()))
                    grid_.insert(0, "Back-to-backs", b2b)
                    grid_.insert(0, "Matchups", n7.groupby("TEAM")["EASY"].mean() - 1)
                    grid_.insert(0, "Games", n7.groupby("TEAM").size())
                    grid_ = grid_.sort_values(["Games", "Matchups"], ascending=False).rename_axis("Team")
                    st.markdown("Who plays most, and against whom. Green = that opponent gives up more fantasy points.")
                    st.dataframe(
                        grid_.style.format({"Matchups": "{:+.1%}"})
                        .background_gradient(subset=["Matchups"], cmap=ui.DIVERGE, vmin=-0.06, vmax=0.06)
                        .background_gradient(
                            subset=days_, cmap=ui.DIVERGE, vmin=0.92, vmax=1.08, gmap=heat_.loc[grid_.index], axis=None
                        ),
                        width="stretch",
                        height=35 * (len(grid_) + 1) + 3,
                    )
                    st.caption(
                        "Matchups = fantasy points these opponents allow vs. the league average. Players often sit "
                        "one half of a back-to-back."
                    )


# ---------- Awards ----------
@st.cache_data(show_spinner="Ranking the award races...")
def load_awards(season, before):
    return awards.races(season, before)


@st.cache_data(show_spinner=False)
def awards_players(season):
    return awards.players(season)


@st.cache_data(show_spinner="Checking against real votes...")
def load_awards_test():
    return awards.test()


if PAGE == "awards":
    earlier_ = [s for s in SEASONS if s < season]
    races_ = load_awards(season, earlier_[0] if earlier_ else None)
    st.markdown(f"### Award races, {season}")
    st.caption(
        "One short formula per award, built to follow how voters have voted. It can't see the eye test or the story. "
        "Score: the leader is 100."
    )
    over_ = len(races_) and (races_["MVP"]["TEAM_GP"] >= 82).all()
    if not races_:
        st.info("No games yet this season.")

    def award_stats(award, r):
        """The small text under a name: the numbers that matter for that award."""
        if award == "Defensive Player":
            line = f"{r.STL:.1f} stl, {r.BLK:.1f} blk, {r.DREB:.1f} def. reb"
        elif award == "Most Improved":
            line = f"{r.PTS_BEFORE:.1f} to {r.PTS:.1f} pts"
        else:
            line = f"{r.PTS:.1f} pts, {r.REB:.1f} reb, {r.AST:.1f} ast"
        return f"{r.TEAM} · {line}"

    cards_ = []
    for award_, table_ in races_.items():
        rows_ = [(r.PLAYER_NAME, award_stats(award_, r), f"{r.SCORE:.0f}") for r in table_.head(5).itertuples()]
        cards_.append(ui.list_card(award_, rows_))
    st.html(ui.grid(cards_))
    missing_ = [a for a in awards.RACES if a not in races_]
    if races_ and missing_:
        why_ = (
            "Most Improved needs the season before"
            if missing_ == ["Most Improved"]
            else "Run an update to fill them in"
        )
        st.caption(f"Not shown: {', '.join(missing_)}. {why_}.")

    if races_:
        st.markdown("#### The 65-game rule")
        st.caption(
            "MVP, Defensive Player and Most Improved need 65 games. A game counts with 20+ minutes. Up to two games of "
            "15 to 19 minutes count too, and so does the NBA Cup final. The league can grant exceptions."
        )
        everyone_ = awards_players(season)
        stars_ = everyone_[everyone_["GMSC"] >= 14].sort_values("GMSC", ascending=False)
        if over_:
            stars_ = stars_[stars_["CAN_MISS"] < 0]
            st.markdown("**Good enough for a vote, but short of 65 games**")
            left_ = pd.DataFrame(
                {"Player": stars_["PLAYER_NAME"], "Team": stars_["TEAM"], "Games counted": stars_["COUNTED"]}
            )
        else:
            stars_ = stars_.sort_values("CAN_MISS").head(15)
            st.markdown("**Stars with the least room left**")
            left_ = pd.DataFrame(
                {
                    "Player": stars_["PLAYER_NAME"],
                    "Team": stars_["TEAM"],
                    "Counted": stars_["COUNTED"],
                    "Can miss": [f"{int(n)}" if n >= 0 else "Too late" for n in stars_["CAN_MISS"]],
                }
            )
        st.dataframe(left_, hide_index=True, width="stretch")

        with st.expander("How each race is scored, and how well it matches real votes"):
            for award_, how_ in awards.RACES.items():
                st.markdown(f"**{award_}.** {how_}")
            st.markdown(
                "**Checked against the last two seasons of real votes.** That's only two seasons, and the formulas were "
                "chosen with those votes in view, so expect it to do worse on a new one. Defensive Player is the weakest: "
                "most good defense never shows up in a box score."
            )
            st.dataframe(load_awards_test(), hide_index=True, width="stretch")


# ---------- Salaries ----------
if PAGE == "salaries":
    st.markdown(f"### Salaries, {season}")
    deals_ = db.contracts()
    now_ = deals_[deals_["SEASON_ID"] == db.season_id(season)] if len(deals_) else deals_
    if deals_.empty:
        st.info("No salaries collected yet. The next `python update.py` grabs them.")
    elif now_.empty:
        first_ = db.season_from_id(deals_["SEASON_ID"].min())
        st.info(f"No salaries for {season}: the source only lists current contracts, so they start in {first_}.")
    else:
        st.caption(
            f"What every team is paying, and who's signed for how long. {SALARY_CREDIT} "
            f"Pulled {short_date(now_['PULLED_AT'].max())}, refreshed weekly."
        )
        pay_ = contracts.payroll(deals_, season)
        lines_ = contracts.CAP_LINES.get(season, {})
        fig = go.Figure(
            go.Bar(
                x=pay_["PAYROLL"] / 1e6,
                y=pay_.index,
                orientation="h",
                marker_color=BLUE,
                showlegend=False,
                customdata=pay_["STATUS"] if lines_ else [""] * len(pay_),
                hovertemplate="<b>%{y}</b> $%{x:.1f}M<br>%{customdata}<extra></extra>",
            )
        )
        looks_ = [("dot", INK), ("solid", GOLD), ("dash", RED), ("solid", RED)]
        for (name_, line_), (dash_, color_) in zip(lines_.items(), looks_):
            fig.add_trace(
                go.Scatter(
                    x=[line_ / 1e6] * 2,
                    y=[pay_.index[0], pay_.index[-1]],
                    mode="lines",
                    name=f"{name_} {ui.money(line_)}",
                    line=dict(color=color_, dash=dash_, width=2),
                    hoverinfo="skip",
                )
            )
        fig.update_layout(
            height=760,
            title="Team payrolls",
            xaxis=dict(
                title="Millions of dollars",
                tickprefix="$",
                ticksuffix="M",
                range=[0, max([pay_["PAYROLL"].max(), *lines_.values()]) / 1e6 * 1.04],  # room for the last line
            ),
            yaxis=dict(autorange="reversed", dtick=1),
            legend=dict(orientation="h", y=-0.1, x=0),
        )
        show(fig, "payrolls")

        if lines_:
            st.markdown("#### Room under the cap")
            st.caption(
                "The cap minus the payroll above. An estimate: real cap space also counts things this source doesn't list, "
                "like money held for a team's own free agents. Most teams are over, which the rules allow for "
                "keeping their own players."
            )
            st.dataframe(
                pd.DataFrame(
                    {
                        "Team": [TEAMS[t][1] if t in TEAMS else t for t in pay_.index],
                        "Payroll": pay_["PAYROLL"] / 1e6,
                        "Room": pay_["ROOM"] / 1e6,
                        "Where they stand": pay_["STATUS"],
                        "Paid players": pay_["PLAYERS"],
                    }
                ).sort_values("Room", ascending=False),
                hide_index=True,
                width="stretch",
                column_config={c: st.column_config.NumberColumn(format="$%.1fM") for c in ["Payroll", "Room"]},
            )

        st.markdown("#### Player contracts")
        pick_col, _ = st.columns([2, 3])
        with pick_col:
            only_ = team_filter("salary_team")
        ahead_ = deals_[deals_["SEASON_ID"] >= db.season_id(season)].sort_values("SEASON_ID")
        rest_ = ahead_.groupby(["BREF_ID", "TEAM_ABBREVIATION"]).agg(
            YEARS=("SEASON_ID", "nunique"),
            LAST=("SEASON_ID", "last"),
            OPTION=("OPTION", "last"),
            TOTAL=("SALARY", "sum"),
        )
        list_ = now_.drop(columns="OPTION").merge(rest_, on=["BREF_ID", "TEAM_ABBREVIATION"])
        if only_:
            list_ = list_[list_["TEAM_ABBREVIATION"] == only_]
        list_ = list_.sort_values("SALARY", ascending=False)
        st.dataframe(
            pd.DataFrame(
                {
                    "Player": list_["PLAYER_NAME"],
                    "Team": list_["TEAM_ABBREVIATION"],
                    "Salary": list_["SALARY"] / 1e6,
                    "Years left": list_["YEARS"],
                    "Through": list_["LAST"].map(db.season_from_id),
                    "Last year is": [f"{o} option" if o else "" for o in list_["OPTION"]],
                    "Total left": list_["TOTAL"] / 1e6,
                }
            ),
            hide_index=True,
            width="stretch",
            column_config={c: st.column_config.NumberColumn(format="$%.1fM") for c in ["Salary", "Total left"]},
        )
        st.caption(
            "Years left counts this season. A player listed with two teams is still owed money by the old one. "
            "Players on two-way or very short deals may be missing."
        )


# ---------- Transactions ----------
@st.cache_data(show_spinner="Comparing before and after...")
def load_before_after(season):
    return moves.before_after(db.transactions(season), db.player_lines())


if PAGE == "moves":
    st.markdown(f"### Transactions, {season}")
    all_ = db.transactions(season)
    if all_.empty:
        st.info("No transactions collected yet. The next `python update.py` grabs them.")
    else:
        pulled_ = db.read("SELECT MAX(ran_at) AS T FROM update_log WHERE source = 'transactions'")["T"].iloc[0]
        st.caption(
            f"Trades, signings and waivers from July {season[:4]} to June {int(season[:4]) + 1}. "
            f"From [NBA.com](https://www.nba.com/players/transactions), pulled {short_date(pulled_)}."
        )
        view_col, team_col = st.columns([3, 2])
        with view_col:
            view_ = st.segmented_control(
                "View",
                ["Trades", "Signings and cuts", "Before and after"],
                default="Trades",
                required=True,
                key="moves_view",
                label_visibility="collapsed",
            )
        with team_col:
            only_ = team_filter("moves_team")
        short_ = {team_id: abbr for abbr, (team_id, _) in TEAMS.items()}
        full_ = {team_id: name for team_id, name in TEAMS.values()}
        if view_ == "Trades":
            cards_ = []
            for day_, got_ in moves.trades(all_):
                teams_in_ = set(got_) | {f for things in got_.values() for _, f in things}
                if only_ and only_ not in {short_.get(t) for t in teams_in_}:
                    continue
                sides_ = [
                    (
                        full_[t],
                        [(w[0].upper() + w[1:], f"from {short_[f]}" if len(teams_in_) > 2 else "") for w, f in things],
                    )
                    for t, things in got_.items()
                ]
                cards_.append(ui.trade_card(short_date(day_), sides_))
            if cards_:
                st.html(ui.grid(cards_))
                st.caption("NBA.com doesn't say which picks were traded, only “draft consideration”.")
            else:
                st.info("No trades.")
        elif view_ == "Signings and cuts":
            rest_ = all_[all_["TYPE"] != "Trade"]
            rest_ = rest_[rest_["TEAM_ID"].map(short_) == only_] if only_ else rest_
            st.dataframe(
                pd.DataFrame(
                    {"Date": pd.to_datetime(rest_["DATE"]), "Move": rest_["TYPE"], "What happened": rest_["DETAIL"]}
                ),
                hide_index=True,
                width="stretch",
                height=min(38 + 35 * max(len(rest_), 1), 700),
                column_config={
                    "Date": st.column_config.DateColumn(format="MMM D", width="small"),
                    "Move": st.column_config.TextColumn(width="small"),
                    "What happened": st.column_config.TextColumn(width="large"),
                },
            )
            st.caption("NBA.com leaves out some training camp deals.")
        else:
            ba_ = load_before_after(season)
            if len(ba_) and only_:
                ba_ = ba_[(ba_["OLD_TEAM"] == only_) | (ba_["NEW_TEAM"] == only_)]
            if ba_.empty:
                st.info("Nobody who changed teams has box scores on both sides of the move.")
            else:
                ba_ = ba_.sort_values(["SMALL", "CHANGE"], ascending=[True, False])
                table_ = pd.DataFrame(
                    {
                        "Player": ba_["PLAYER_NAME"],
                        "From": ba_["OLD_TEAM"],
                        "To": ba_["NEW_TEAM"],
                        "Date": pd.to_datetime(ba_["DATE"]),
                        "Change": ba_["CHANGE"],
                    }
                )
                for label_, col_ in {"GP": "GP", "GmSc": "GMSC", "PTS": "PTS", "MIN": "MIN", "TS%": "TS"}.items():
                    scale_ = 100 if col_ == "TS" else 1
                    table_[f"{label_} old"] = ba_[f"{col_}_OLD"] * scale_
                    table_[f"{label_} new"] = ba_[f"{col_}_NEW"] * scale_
                table_["Sample"] = ba_["SMALL"].map({True: "small", False: ""})
                st.dataframe(
                    table_.style.map(
                        lambda v: f"color: {GREEN if v > 0 else RED}" if abs(v) >= 1 else "", subset=["Change"]
                    ),
                    hide_index=True,
                    width="stretch",
                    height=min(38 + 35 * len(table_), 700),
                    placeholder="",
                    column_config={
                        "Player": st.column_config.TextColumn(pinned=True),
                        "Date": st.column_config.DateColumn(format="MMM D"),
                        "Change": st.column_config.NumberColumn(format="%+.1f"),
                        **{
                            c: st.column_config.NumberColumn(format="%d" if c.startswith("GP") else "%.1f")
                            for c in table_.columns
                            if c.endswith((" old", " new"))
                        },
                    },
                )
                st.caption(
                    f"His last {moves.SPAN} games before the move against his first {moves.SPAN} with the new team, or as many as "
                    f"there are. GmSc is Game Score, one number for a whole box score (10 is average), and Change is the "
                    f"difference. Fewer than {moves.FEW} games on either side is marked as a small sample and listed last. "
                    "A change isn't always because of the move: minutes, role, injuries and plain luck count too."
                )


# ---------- Draft ----------
@st.cache_data(show_spinner="Judging every pick since 1996...")
def load_draft_value():
    draft_, totals_ = db.draft(), db.season_totals()
    return draft_value.judge(draft_, totals_) if len(draft_) and len(totals_) else pd.DataFrame()


if PAGE == "draft":
    st.markdown("### Draft")
    picks_ = db.draft()
    view_ = st.segmented_control(
        "View",
        ["Every pick", "What a pick is worth", "Prospects"],
        default="Every pick",
        label_visibility="collapsed",
        key="draft_view",
    )
    if view_ == "What a pick is worth":
        judged_ = load_draft_value()
        if judged_.empty:
            st.info("The season stats this needs aren't here yet. The next `python update.py` grabs them.")
        else:
            span_ = f"{judged_['YEAR'].min()} to {judged_['YEAR'].max()}"
            st.caption(
                f"What teams really got at each pick, from {len(judged_):,} players drafted from {span_}. Each is judged on "
                "his first four NBA seasons, the length of a first-round rookie deal. 100 is the typical first pick. "
                "Newer drafts are left out until they've had four seasons."
            )
            per_ = draft_value.by_pick(judged_)
            fig = go.Figure()
            fig.add_trace(
                go.Bar(
                    x=per_.index,
                    y=per_["HIGH"] - per_["LOW"],
                    base=per_["LOW"],
                    width=0.5,
                    marker_color="rgba(108,180,238,0.28)",
                    name="Middle half of players",
                    hoverinfo="skip",
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=per_.index,
                    y=per_["AVERAGE"],
                    mode="markers",
                    name="Average",
                    marker=dict(color=BLUE, size=7),
                    customdata=per_[["LOW", "HIGH", "PLAYERS", "EXPECTED"]],
                    hovertemplate="<b>No. %{x}</b><br>Average %{y:.0f}, curve %{customdata[3]:.0f}<br>"
                    "Middle half: %{customdata[0]:.0f} to %{customdata[1]:.0f}<br>%{customdata[2]} players<extra></extra>",
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=per_.index,
                    y=per_["EXPECTED"],
                    mode="lines",
                    name="What the pick is worth",
                    line=dict(color=GOLD, width=3),
                    hoverinfo="skip",
                )
            )
            fig.update_layout(
                height=460,
                title="What each pick is worth",
                xaxis=dict(title="Pick", range=[0, 61]),
                yaxis=dict(title="100 = typical first pick", rangemode="tozero"),
                legend=dict(orientation="h", y=-0.2, x=0),
            )
            show(fig, "pick_value")
            st.caption(
                "The line smooths out luck at single picks. The bars show how much players differ: half of all players taken "
                f"there land inside, a quarter above and a quarter below. Each pick has about {per_['PLAYERS'].median():.0f} "
                "players behind it, so don't read much into one dot being higher than the next."
            )

            st.markdown("#### How often it works out")
            odds_ = draft_value.outcomes(judged_)
            fig = go.Figure()
            for name_, color_ in zip([*draft_value.OUTCOMES, draft_value.MISSED], [GOLD, GREEN, BLUE, "#3a4550"]):
                fig.add_trace(
                    go.Bar(
                        y=[f"{g} ({n:.0f})" for g, n in odds_["PLAYERS"].items()],
                        x=odds_[name_] * 100,
                        orientation="h",
                        name=name_,
                        marker_color=color_,
                        text=[f"{v:.0%}" if v >= 0.05 else "" for v in odds_[name_]],
                        textposition="inside",
                        insidetextanchor="middle",
                        textangle=0,
                        hovertemplate=f"{name_}: %{{x:.0f}}%<extra></extra>",
                    )
                )
            fig.update_layout(
                height=340,
                barmode="stack",
                title="What players became in four seasons",
                xaxis=dict(visible=False),
                yaxis=dict(autorange="reversed"),
                legend=dict(orientation="h", y=-0.1, x=0, traceorder="normal"),
            )
            show(fig, "pick_outcomes")
            st.caption(
                "By his best season of the four: a star was one of the 30 most valuable players in the league, a starter "
                "top 150, rotation top 300. The number of players is in brackets. Late bloomers count as what they were by then."
            )

            def gap_table(rows):
                return pd.DataFrame(
                    {
                        "Player": rows["PLAYER_NAME"],
                        "Draft": rows["YEAR"],
                        "Pick": rows["PICK"],
                        "Expected": rows["EXPECTED"].round(),
                        "Got": rows["WORTH"].round(),
                    }
                )

            steal_col, miss_col = st.columns(2)
            for col_, title_, rows_ in [
                (steal_col, "Biggest steals", judged_.nlargest(10, "OVER")),
                (miss_col, "Biggest misses", judged_.nsmallest(10, "OVER")),
            ]:
                with col_:
                    st.markdown(f"#### {title_}")
                    st.dataframe(
                        gap_table(rows_),
                        hide_index=True,
                        width="stretch",
                        column_config={
                            c: st.column_config.NumberColumn(format="%d") for c in ["Draft", "Pick", "Expected", "Got"]
                        },
                    )
            st.caption(
                "Expected is what the pick is worth on the line above. Got is what he was worth. "
                "First four seasons only, so injuries hurt and late bloomers look like misses. Value is Game Score above what "
                "an end-of-bench player would give in the same minutes. It sees little of defense, and pay isn't counted."
            )
    elif view_ == "Prospects":
        board_ = db.prospects()
        has_stats_ = "GP" in board_ and board_["GP"].notna().any()
        if board_.empty:
            st.info("No prospects collected yet. The next `python update.py` grabs them.")
        else:
            st.caption(
                f"The {board_['DRAFT_YEAR'].iloc[0]} draft class, ranked by combining {board_['SOURCES'].iloc[0]} public mock "
                "drafts and big boards. Ranking: [Ultimate Big Board]"
                f"(https://ultimatebigboard.com/nba/{board_['DRAFT_YEAR'].iloc[0]}/big-board/), "
                f"board of {short_date(board_['BOARD_DATE'].iloc[0])}."
                + (
                    " College stats: [CollegeBasketballData](https://collegebasketballdata.com), as of "
                    f"{short_date(board_['STATS_AT'].dropna().iloc[0])}."
                    if has_stats_
                    else ""
                )
            )
            board_ = board_[board_["RANK"] <= 60]
            table_ = pd.DataFrame(
                {
                    "Rank": board_["RANK"],
                    "Player": board_["PLAYER_NAME"],
                    "Pos": board_["POSITION"],
                    "School": board_["SCHOOL"],
                }
            )
            if has_stats_:
                for label_, col_ in {"PTS": "PTS", "REB": "REB", "AST": "AST", "MIN": "MIN", "3PA": "FG3A"}.items():
                    table_[label_] = board_[col_] / board_["GP"]
                table_["3P%"] = (board_["FG3M"] / board_["FG3A"]).where(board_["FG3A"] >= 20) * 100
                table_["TS%"] = (
                    board_["PTS"] / (2 * (board_["FGA"] + 0.44 * board_["FTA"])).replace(0, float("nan")) * 100
                )
                table_["GP"] = board_["GP"]
            judged_ = load_draft_value()
            if len(judged_):  # what players taken in that spot became
                worth_ = judged_.groupby("PICK")["EXPECTED"].first()
                odds_ = draft_value.outcomes(judged_)
                spot_ = [next(g for g, (a, b) in draft_value.GROUPS.items() if a <= r <= b) for r in board_["RANK"]]
                table_["Pick worth"] = board_["RANK"].map(worth_)
                table_["Star"] = odds_["Star"].loc[spot_].to_numpy() * 100
                table_["Starter+"] = odds_[["Star", "Starter"]].sum(axis=1).loc[spot_].to_numpy() * 100
            st.dataframe(
                table_,
                hide_index=True,
                width="stretch",
                height=min(38 + 35 * len(table_), 700),
                placeholder="",
                column_config={
                    "Rank": st.column_config.NumberColumn(pinned=True),
                    "Player": st.column_config.TextColumn(pinned=True),
                    **{
                        c: st.column_config.NumberColumn(format="%.1f")
                        for c in ["PTS", "REB", "AST", "MIN", "3PA", "3P%", "TS%"]
                    },
                    "GP": st.column_config.NumberColumn(format="%d"),
                    "Pick worth": st.column_config.NumberColumn(format="%.0f"),
                    "Star": st.column_config.NumberColumn(format="%.0f%%"),
                    "Starter+": st.column_config.NumberColumn(format="%.0f%%"),
                },
            )
            if has_stats_:
                st.caption(
                    "Numbers are per game this college season, against college teams: strong ones and weak ones. A season is only "
                    "about 35 games, so early numbers jump around. 3P% needs 20 attempts. Blank means no college stats: he plays "
                    "overseas, or hasn't played yet."
                )
            st.caption(
                "The last three columns aren't about the player (Starter+ means starter or better). They're what past picks in that spot became within four "
                "seasons, if he's drafted where he's ranked (see “What a pick is worth”). Rankings move a lot before June. "
                "A missing rank means the source listed the same player twice."
            )
    elif picks_.empty:
        st.info("No draft history collected yet. The next `python update.py` grabs it.")
    else:
        st.caption("Every pick since 1947, and what became of him. Regular season only, through the last update.")
        year_col, team_col, _ = st.columns([1, 2, 2])
        years_ = sorted(picks_["YEAR"].unique(), reverse=True)
        this_year_ = int(season[:4])  # the 2026-27 season opens on its newest rookies: the 2026 draft
        with year_col:
            year_ = st.selectbox(
                "Draft year",
                ["All years", *years_],  # not None: Streamlit reads that as "nothing picked"
                index=years_.index(this_year_) + 1 if this_year_ in years_ else 1,
                label_visibility="collapsed",
                key=f"draft_year_{season}",
            )
        one_year_ = year_ != "All years"
        with team_col:
            only_ = team_filter("draft_team")
        if one_year_:
            picks_ = picks_[picks_["YEAR"] == year_]
        if only_:  # by team ID, which stays the same when a team moves: the Thunder's list has Seattle's picks
            picks_ = picks_[picks_["TEAM_ID"] == TEAMS[only_][0]]
        # no pick number: very old drafts, and "territorial" picks (a team could claim a local college star)
        picks_ = picks_.assign(PICK=picks_["OVERALL_PICK"].where(picks_["OVERALL_PICK"] > 0))
        picks_ = picks_.sort_values(["YEAR", "PICK"], ascending=[False, True])
        played_ = picks_[picks_["GP"].notna()]

        if picks_.empty:
            st.info("No picks: that team didn't choose anyone that year.")
        else:

            def pick_note(r):
                number = f"No. {r['PICK']:.0f}" if pd.notna(r["PICK"]) else "No pick number"
                return f"{number}, {r['TEAM']}" + ("" if one_year_ else f", {r['YEAR']}")

            cards_ = []
            if one_year_ and not only_ and (picks_["PICK"] == 1).any():
                first_ = picks_[picks_["PICK"] == 1].iloc[0]
                cards_.append(ui.stat_card("First pick", first_["PLAYER_NAME"], first_["TEAM"]))
            for label_, group_ in [
                ("Most career points", played_),
                ("Most from round 2 or later", played_[played_["ROUND_NUMBER"] >= 2]),
            ]:
                if len(group_):
                    top_ = group_.loc[group_["PTS"].idxmax()]
                    cards_.append(
                        ui.stat_card(label_, top_["PLAYER_NAME"], f"{top_['PTS']:,.0f} points. {pick_note(top_)}")
                    )
            cards_.append(
                ui.stat_card("Made it to the NBA", f"{len(played_)} of {len(picks_)}", "Played at least one game")
            )
            st.html(ui.grid(cards_, "four" if len(cards_) == 4 else ""))

            def season_name(col):  # some signed with a team but never got into a game: blank for them too
                return [
                    db.season_from_id(f"2{y}") if pd.notna(y) else "" for y in picks_[col].where(picks_["GP"].notna())
                ]

            table_ = pd.DataFrame(
                {
                    "Year": picks_["YEAR"],
                    "Pick": picks_["PICK"],
                    "Player": picks_["PLAYER_NAME"],
                    "Drafted by": picks_["TEAM"],
                    "From": picks_["ORGANIZATION"],
                    "Games": picks_["GP"],
                    "Points": picks_["PTS"] / picks_["GP"],
                    "Rebounds": picks_["REB"] / picks_["GP"],
                    "Assists": picks_["AST"] / picks_["GP"],
                    "First season": season_name("FROM_YEAR"),
                    "Last season": season_name("TO_YEAR"),
                }
            )
            st.dataframe(
                table_.drop(columns="Year") if one_year_ else table_,
                hide_index=True,
                width="stretch",
                height=min(38 + 35 * len(table_), 700),
                column_config={
                    "Year": st.column_config.NumberColumn(format="%d"),
                    "Pick": st.column_config.NumberColumn(format="%d"),
                    "Games": st.column_config.NumberColumn(format="%d"),
                    **{c: st.column_config.NumberColumn(format="%.1f") for c in ["Points", "Rebounds", "Assists"]},
                },
            )
            st.caption(
                "Points, rebounds and assists are per game, for the whole career. Blank means he hasn't played in the NBA. "
                "“Drafted by” is the team that made the pick, even if he was traded that night. "
                "A few older players were drafted twice, and show up both times."
            )


# ---------- Ask a question ----------
@st.cache_data(show_spinner=False, max_entries=200)
def answer(question, season, stamp):
    """Remembers answers until the next update, so asking twice is instant."""
    return ask.ask(question, season=season)


if PAGE == "ask":
    state = ask.status()
    st.markdown("### Ask a question")
    st.caption(
        f"In your own words. “This season” means {season}. The answer comes from NBA Lab's own data, "
        "worked out by a free AI model on the home computer."
    )
    if state != "ready":
        st.info(
            "The question box needs Ollama, a free program that runs the AI model. Install it from ollama.com, then run "
            f"`ollama pull {ask.MODEL}` once. It's a download of several GB."
            if state == "off"
            else f"Ollama is running, but the AI model isn't there yet. Run `ollama pull {ask.MODEL}` once."
        )
    else:

        def use_example():
            """Clicking an example types it in the box."""
            if st.session_state.ask_example:
                st.session_state.ask_text = st.session_state.ask_example
            st.session_state.ask_example = None

        question = st.text_input(
            "Your question",
            key="ask_text",
            max_chars=300,
            placeholder="Who shoots best from the left corner?",
            label_visibility="collapsed",
        )
        st.pills(
            "Try one",
            [
                "Who leads the league in scoring?",
                "Best left corner three point shooter",
                "Celtics record at home",
                "Which team scores best in transition?",
                "Most points in a game this season",
            ],
            key="ask_example",
            on_change=use_example,
        )
        if question.strip():
            try:
                with st.spinner("Looking it up. The first question takes longer while the model loads."):
                    found = answer(question.strip(), season, db.last_update())
            except Exception as e:
                found = None
                st.error(f"The AI model didn't answer. Try again in a moment. ({type(e).__name__})")
            if found and not found["ok"]:
                st.info(
                    found["meaning"]
                    if found["sql"]
                    else "NBA Lab's data can't answer that one. Ask about players, teams, games, shots, play types, "
                    f"matchups, injuries or upcoming games, from {SEASONS[-1]} on."
                )
            elif found:
                table_, percents_ = ui.ask_columns(found["table"])
                st.html(ui.hero("Answer", found["answer"] or "Here's what I found.", found["meaning"], [], BLUE))
                st.dataframe(
                    table_,
                    hide_index=True,
                    width="stretch",
                    column_config={c: st.column_config.NumberColumn(format="%.1f%%") for c in percents_},
                )
                with st.expander("How it looked this up"):
                    st.code(found["sql"], language="sql", wrap_lines=True)
                st.caption(
                    "It got 56 of 64 test questions right, so it can be wrong. Check that the line under the answer says what you meant."
                )


# ---------- Glossary ----------
if PAGE == "glossary":
    st.markdown("""
### What the numbers mean

**The basics**

| Term | Meaning |
|---|---|
| **FG%** | Field goal percentage: makes / attempts, all shots |
| **3P%** | Three-point percentage |
| **eFG%** | Effective FG%. Counts a made three as 1.5 makes, because it's worth 1.5x a two. The fairest single shooting number. |
| **TS% (true shooting)** | Points per scoring attempt, counting free throws: PTS / (2 x (FGA + 0.44 x FTA)). The best single efficiency number. |
| **Stocks** | Steals + blocks |
| **Pts/shot** | Points per shot: FG% x shot value (2 or 3). Compares zones fairly: a 35% three (1.05) beats a 45% mid-range jumper (0.90). |
| **+/- (plus-minus)** | Points scored minus points allowed while on the floor |

**Team ratings**

| Term | Meaning |
|---|---|
| **Possession** | One trip down the floor. Estimated as FGA - offensive rebounds + turnovers + 0.44 x free throw attempts. |
| **Offensive rating** | Points scored per 100 possessions. Pace-free way to compare offenses. |
| **Defensive rating** | Points allowed per 100 possessions. Lower is better. |
| **Net rating** | Offensive minus defensive rating. +5 is very good, +10 is elite. |
| **Pace** | Possessions per game. Fast teams play more possessions. |

**Four Factors and luck**

| Term | Meaning |
|---|---|
| **Four Factors** | What decides games (Dean Oliver): shooting, turnovers, offensive rebounds, free throws. Roughly in that order. |
| **Expected record** | The record a team's points scored and allowed usually lead to (the "Pythagorean" formula, exponent 13: the best fit on our last two seasons). |
| **Luck** | Real wins minus expected wins. Mostly close games going one way. |
| **Games missed** | Team games a rotation player didn't play in, since his first game with the team. Any reason. |

**Lineups and situations**

| Term | Meaning |
|---|---|
| **Lineup** | The five players on the floor. Rebuilt from the substitution log in play-by-play. |
| **Adjusted net rating** | A lineup's net rating pulled toward 0 by how little it has played: net x possessions / (possessions + 150). Stops a hot 15 minutes from topping the leaderboard. |
| **On / off** | How the team does with a player on the floor vs. on the bench. Noisy: also reflects who he plays with and against. |
| **Clutch** | Last 5 minutes of the 4th quarter or overtime, score within 5 points (the NBA's definition). |
| **Run** | Points by one team in a row, without the other team scoring. |

**Play types (Synergy)**

| Term | Meaning |
|---|---|
| **PPP** | Points per possession for that action |
| **Frequency** | Share of all possessions that ended with that action |
| **Percentile** | Rank vs. the league, 0 to 100. 90 = better than 90% of teams/players. |
| **Pick & roll: ball handler / roll man** | The player using the screen / the screener rolling to the rim |
| **Spot-up** | Catch-and-shoot or a quick attack off the catch, usually from a kick-out |
| **Isolation** | One-on-one, everyone else clears out |
| **Transition** | Scoring before the defense is set |
| **Handoff / Off screen / Cut** | Getting the ball from a handoff / running off a screen / cutting to the rim without the ball |
| **Post-up** | Back-to-the-basket play near the paint |
| **Putbacks** | Scoring right off an offensive rebound |

**Shot zones**

| Zone | Where |
|---|---|
| **At the rim** | The arc right under the rim (4 ft). Layups and dunks. |
| **Rest of paint** | The rest of the painted area: floaters, short hooks |
| **Mid-Range** | Inside the arc, outside the paint |
| **Corner 3** | The short three from the corners (22 ft) |
| **Above-break 3** | Every other three (23.75 ft) |

**Win probability**

| Term | Meaning |
|---|---|
| **Win probability** | The chance a team wins from this exact spot: score, time left, who has the ball, home court and how good both teams were coming in. Learned from every play in the database (`winprob.py`). |
| **Swing** | How much one play moved the win probability. Late, close games have the biggest swings. |
| **Drama** | All the swings in a game added up. High = lots of back-and-forth. |
| **Brier score** | How accurate the predictions are: 0 is perfect, 0.25 is a coin flip. Shown when you run `python winprob.py`. |

Not in the model yet: who has the ball, timeouts and fouls. Those matter most in the final minute.

**Predictions**

| Term | Meaning |
|---|---|
| **Win chance** | The pregame model's chance a team wins (`predict.py`): season strength, recent form, rest, home court. |
| **Projected score / spread** | Expected points for each side; the spread is the projected margin, rounded to half a point. |
| **Back-to-back** | Playing on consecutive nights. Tired legs: usually a small disadvantage. |
| **Walk-forward test** | Each past game is predicted using only games played before it, the honest way to measure a model. |
| **Prior** | The starting value for a model weight, from basketball common sense. Data moves it away from there. |
| **Game Score** | One-number summary of a box score (John Hollinger): points plus rebounds, assists, steals, blocks, minus misses, turnovers, fouls. About 10 is average, 20+ is great. |
| **Players out** | Each missing regular counts as his Game Score above a replacement-level player's in the same minutes. A star out is worth several points. |
| **Usage** | Possessions a player finishes: shots + 0.44 x free throw attempts + turnovers. When a high-usage player sits, someone else has to take those shots. |
| **Auto-tuning** | Once 200 live picks are graded, every update checks if the win chances have been too sure or too timid and corrects them (Platt scaling). Shown on the Track record page. |
| **Season outlook** | The rest of the schedule simulated 10,000 times with the prediction model. Projected wins are the average; playoff odds are the share of simulations a team gets in. |
| **Play-in** | Seeds 7-10 in each conference. 7 vs 8 (winner is the 7 seed), 9 vs 10, then the 7/8 loser plays the 9/10 winner for the 8 seed. |

**Props**

| Term | Meaning |
|---|---|
| **Prop** | A bet on one player's stat line, like "over/under 24.5 points" |
| **Line** | The number the book sets. Ends in .5 so there are no ties. |
| **Projection** | The model's expected stat line: minutes x production per minute x opponent x pace x home (`projections.py`) |
| **Opp factor** | How much of a stat an opponent allows vs. league average. 1.10 = 10% more. |
| **Vig / juice** | The book's cut. Both sides at -110 add up to 104.8%: the extra 4.8% is the vig. |
| **Fair probability** | The book's price with the vig removed, so over + under = 100% |
| **Gap (edge)** | Model's chance of the over minus the market's fair chance. Plus leans over, minus leans under. A bigger gap is a bigger disagreement with the books, not a surer pick: it often means news the model is missing. |
| **Closing line** | A line's final number at tip-off. The sharpest number there is: beating it consistently is the real test. |
| **Hit rate** | How often a player went over a line in recent games. Small samples, so a lead, not a verdict. |
| **Injury report** | The league's official list (Out / Doubtful / Questionable / Probable), posted through the day before games |

**Fantasy**

| Term | Meaning |
|---|---|
| **Fantasy points** | A box score turned into one number. Every site pays differently, so pick your format (or type in your league's). |
| **Swing** | How far a typical night lands from the player's average (standard deviation). Smaller = steadier. |
| **Next 7 days** | Projected points per game (70% season average, 30% last 5 games) x games that week x how much those opponents allow. The 70/30 mix had the smallest miss on two full past seasons. |
| **9 categories** | For leagues scored by category. Each number is how far above a typical rostered player someone is (standard deviations). |

**Salaries**

| Term | Meaning |
|---|---|
| **Payroll** | Every salary a team is paying this season, added up, including players it let go but still owes. |
| **Salary cap** | The league's limit on team pay. It's "soft": teams can go over it to keep their own players, and in a few other ways. |
| **Room under the cap** | Cap minus payroll. An estimate: real cap space also counts money held for a team's own free agents. |
| **Luxury tax** | The line where a team starts paying extra to the league for its payroll. |
| **First / second apron** | Two lines above the tax. Past each one, a team loses more ways to trade for and sign players. |
| **Player / team option** | A last contract year that the player, or the team, can choose to keep or drop. |

**Matchups**

| Term | Meaning |
|---|---|
| **Partial possessions** | How many possessions a defender guarded a player. "Partial" because switches split one possession between defenders. |
| **Switching signal** | A scorer guarded by lots of different defenders, none with a big share, usually means the defense switches a lot. |

**Reading it honestly**

- **Sample size:** under ~100 shots or ~50 minutes, numbers swing a lot. Treat them as leads, not conclusions.
- **Forking paths:** slice the data enough ways and something will always look weird. The more filters you stack, the more skeptical to be.
- **Makes-only data** (like assists) only tells half the story. Look at every shot when you can.

Data: NBA.com stats via `nba_api`. Regular season only. Salaries: Basketball-Reference.
""")

# ---------- Video lab: what the video experiment found (reads finished files only, no video setup needed) ----------
if PAGE == "video":
    st.markdown("### Video lab")
    st.caption(
        "An experiment: finding players in real broadcast clips, putting them on a 2D court, and measuring spacing "
        "and speed from those spots. Two NBA games so far, from a research dataset. Past clips only, not live, and "
        "not yet reliable enough to draw conclusions from."
    )
    files_ = [VIDEO_OUT / "score.json", VIDEO_OUT / "spacing.json"]
    if not all(f.exists() for f in files_):
        st.info(
            "No video results on this computer. They're made on the home PC with the video setup: "
            "see the top of `video.py`."
        )
    else:
        score_, space_ = (json.loads(f.read_text()) for f in files_)
        nba_ = sorted(space_)
        marked_ = sum(score_[c]["marked"] for c in nba_)
        found_ = sum(score_[c]["hits"] for c in nba_) / marked_
        same_ = np.mean([score_[c]["court_idf1"] for c in nba_ if "court_idf1" in score_[c]])
        st.html(
            ui.grid(
                [
                    ui.stat_card("Players found", f"{found_:.0%}", f"of {marked_:,} players marked by hand"),
                    ui.stat_card("Spot on the court", "~0.3 ft off", "in a typical frame; the worst tenth 1.6 ft+"),
                    ui.stat_card(
                        "Right player all along", f"{same_:.0%}", "of the time: teammates swap after crossing"
                    ),
                ]
            )
        )
        labels_ = {}
        for game_, name_ in NBA_CLIPS.items():
            for i_, c_ in enumerate([c for c in nba_ if c.startswith(game_)], start=1):
                labels_[f"{name_}, play {i_}"] = c_
        clip_ = labels_[st.selectbox("Clip", list(labels_), key="video_clip")]
        film_ = VIDEO_OUT / clip_ / f"{clip_}.mp4"
        left_, right_ = st.columns([3, 2])
        with left_:
            if film_.exists():
                st.video(str(film_))
                st.caption(
                    "Top: the broadcast, with a box and number on each player the tracker found. Bottom: the same "
                    "moment on a 2D court. The shaded shape is the offense when all five are seen in the half court."
                )
            else:
                st.info(f"No replay drawn for this clip yet: `spacing.py draw {clip_}` with the video setup.")
        with right_:
            r_ = space_[clip_]
            rows_ = [
                ("Average speed", "mph", "{:.1f} mph"),
                ("Top speed (held half a second)", "top mph", "{:.1f} mph"),
                ("Floor the offense covers", "floor", "{:.0f} sq ft"),
                ("Distance to the nearest teammate", "nearest", "{:.1f} ft"),
                ("Players behind the 3-point line", "behind line", "{:.1f}"),
                ("Share of the clip measured", "share of clip", "{:.0%}"),
            ]

            def show_(v, fmt):
                return "–" if v is None or v != v else fmt.format(v)  # v != v: not a number

            st.dataframe(
                pd.DataFrame(
                    {
                        who: [show_(r_[key].get(k), f) for _, k, f in rows_]
                        for who, key in (("Tracker", "ours"), ("By hand", "by hand"))
                    },
                    index=[name for name, _, _ in rows_],
                ),
                width="stretch",
            )
            off_ = r_["off by"]
            if r_["both"]:
                st.caption(
                    f"**How close:** in the {r_['both']} moments both could measure, the tracker was off by "
                    f"{off_[0]:.0f} sq ft of floor, {off_[1]:.1f} ft to the nearest teammate and {off_[2]:.1f} players "
                    f"behind the line, and picked the right team as the offense {r_['same offense']:.0%} of the time."
                )
            else:
                st.caption("**How close:** no moment where both the tracker and the hand marks saw the whole offense.")
        st.caption(
            "Clips and hand-made marks: SportsMOT (CC BY-NC 4.0, private non-commercial use). Player finder: E-BARD, "
            "Gabriele Giudici (CC BY 4.0). Court markings: basketball keypoint labels on Roboflow (CC BY 4.0). "
            "Spacing is measured in the half court only."
        )
