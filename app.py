"""
app.py - NBA Lab, the dashboard.

Any team, any season in the database, plus a page for every player.
Point and click: pick filters, everything updates.

Run it:   streamlit run app.py
Stop it:  Ctrl+C in Terminal
"""
import math

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import db
from lineups import build_lineups
from metrics import game_flow, lineup_stats, on_off, play_context

GREEN, RED, INK, GOLD = "#2a9d8f", "#d1495b", "#222", "#e9c46a"
DEFAULT_TEAM = "BOS"  # the team the app opens on. Change to any abbreviation.

PLAY_TYPE_NAMES = {  # keys lowercase: NBA.com isn't consistent ("PRRollMan" vs "PRRollman")
    "transition": "Transition", "isolation": "Isolation",
    "prballhandler": "Pick & roll: ball handler", "prrollman": "Pick & roll: roll man",
    "postup": "Post-up", "spotup": "Spot-up", "handoff": "Handoff", "cut": "Cut",
    "offscreen": "Off screen", "offrebound": "Putbacks", "misc": "Misc",
}

st.set_page_config(page_title="NBA Lab", page_icon="🏀", layout="wide")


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


@st.cache_data(show_spinner="Loading team...")
def load_team(team, season):
    teams = db.teams_in(season)
    team_id, team_name = teams[team]
    games = db.team_games(team, season)
    games["HOME"] = games["MATCHUP"].str.contains("vs.")
    games["OPP"] = games["MATCHUP"].str[-3:]

    shots = _prep_shots(db.team_shots(team_id, season))
    opp_shots = _prep_shots(db.opponent_shots(team_id, season))
    pbp = db.team_pbp(team, season)

    has_pbp = len(pbp) > 0 and pbp["gameId"].nunique() >= max(1, len(games) * 0.9)
    lineups = flow = lu_season = lu_clutch = None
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
    else:
        shots["ASSISTER"] = None
        shots["LINEUP"] = None
        shots["CLUTCH"] = False
    shots["LINEUP_IDS"] = shots.get("LINEUP_IDS", pd.Series(index=shots.index, dtype=object)).apply(
        lambda x: x if isinstance(x, tuple) else ())
    shots["CLUTCH"] = shots["CLUTCH"].fillna(False).astype(bool)
    shots["HOME"] = shots["HTM"] == team
    return dict(team_id=team_id, team_name=team_name, games=games, shots=shots, opp_shots=opp_shots,
                pbp=pbp, has_pbp=has_pbp, lineups=lineups, flow=flow, lu_season=lu_season, lu_clutch=lu_clutch)


@st.cache_data(show_spinner="Loading league...")
def load_league(season):
    ag = db.all_games(season)
    ag["POSS"] = ag["FGA"] - ag["OREB"] + ag["TOV"] + 0.44 * ag["FTA"]
    opp = ag[["GAME_ID", "TEAM_ID", "PTS", "POSS"]].rename(columns={"TEAM_ID": "OPP_ID", "PTS": "OPP_PTS", "POSS": "OPP_POSS"})
    m = ag.merge(opp, on="GAME_ID")
    m = m[m["TEAM_ID"] != m["OPP_ID"]]
    r = m.groupby("TEAM_ABBREVIATION").agg(
        TEAM=("TEAM_NAME", "first"), GP=("GAME_ID", "nunique"), W=("WL", lambda s: (s == "W").sum()),
        PTS=("PTS", "sum"), OPP_PTS=("OPP_PTS", "sum"), POSS=("POSS", "sum"), OPP_POSS=("OPP_POSS", "sum"),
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
           FROM shots WHERE GAME_ID LIKE ? GROUP BY PLAYER_ID""",
        (db.game_prefix(season) + "%",),
    )
    ps["EFG"] = (ps["FGM"] + 0.5 * ps["FG3M"]) / ps["FGA"]
    return dict(ratings=r, league_zone=db.league_zone_fg(season), play_types=db.play_types(season),
                matchups=db.matchups(season), players=players, player_shooting=ps,
                shot_teams=db.shot_team_count(season))


@st.cache_data(show_spinner="Loading player...")
def load_player_history(player_id):
    s = _prep_shots(db.player_shots(player_id))
    if s.empty:
        return s
    s["SEASON"] = s["GAME_ID"].str[3:5].map(lambda y: f"20{y}-{int(y) + 1:02d}")
    return s


def refresh_data():
    """Run the collector for the current season, then reload everything."""
    import update
    update.main()
    st.cache_data.clear()


# ---------------------------------------------------------------------------
# Court + tables
# ---------------------------------------------------------------------------

def _arc(cx, cy, r, start_deg, end_deg, steps=60):
    pts = []
    for i in range(steps + 1):
        a = math.radians(start_deg + (end_deg - start_deg) * i / steps)
        pts.append(f"{cx + r * math.cos(a):.1f},{cy + r * math.sin(a):.1f}")
    return "M " + " L ".join(pts)


def court_figure(height=620):
    line = dict(color="#555", width=1.5)
    shapes = [
        dict(type="rect", x0=-250, y0=-47.5, x1=250, y1=422.5, line=line),            # boundary
        dict(type="rect", x0=-80, y0=-47.5, x1=80, y1=142.5, line=line),              # paint
        dict(type="rect", x0=-60, y0=-47.5, x1=60, y1=142.5, line=line),              # inner paint
        dict(type="line", x0=-30, y0=-7.5, x1=30, y1=-7.5, line=line),                # backboard
        dict(type="circle", x0=-7.5, y0=-7.5, x1=7.5, y1=7.5, line=line),             # hoop
        dict(type="line", x0=-220, y0=-47.5, x1=-220, y1=92.5, line=line),            # corner three
        dict(type="line", x0=220, y0=-47.5, x1=220, y1=92.5, line=line),              # corner three
        dict(type="path", path=_arc(0, 0, 237.5, 22, 158), line=line),                # three-point arc
        dict(type="path", path=_arc(0, 0, 40, 0, 180), line=line),                    # restricted area
        dict(type="path", path=_arc(0, 142.5, 60, 0, 180), line=line),                # free throw circle
        dict(type="path", path=_arc(0, 422.5, 60, 180, 360), line=line),              # center circle
    ]
    fig = go.Figure()
    fig.update_layout(
        shapes=shapes, height=height, margin=dict(l=10, r=10, t=10, b=10),
        xaxis=dict(range=[-255, 255], visible=False),
        yaxis=dict(range=[-52, 427], visible=False, scaleanchor="x"),
        plot_bgcolor="rgba(0,0,0,0)", legend=dict(orientation="h", y=1.02, x=0),
    )
    return fig


def shot_chart(df, height=620):
    fig = court_figure(height)
    df = df.copy()
    if "ASSISTER" not in df:
        df["ASSISTER"] = None
    for made, name, color, symbol in [(0, "Miss", RED, "x"), (1, "Make", GREEN, "circle")]:
        part = df[df["SHOT_MADE_FLAG"] == made]
        fig.add_trace(go.Scatter(
            x=part["LOC_X"], y=part["LOC_Y"], mode="markers", name=name,
            marker=dict(color=color, symbol=symbol, size=7, opacity=0.65),
            customdata=part[["PLAYER_NAME", "ACTION_TYPE", "SHOT_DISTANCE", "GAME_DATE", "PERIOD", "ASSISTER"]].fillna("-"),
            hovertemplate=(
                "<b>%{customdata[0]}</b><br>%{customdata[1]}, %{customdata[2]} ft<br>"
                "%{customdata[3]}, Q%{customdata[4]}<br>Assist: %{customdata[5]}<extra></extra>"
            ),
        ))
    return fig


def zone_table(df, league_zone=None, defense=False):
    """Shots by zone. With league numbers: league FG% and the difference."""
    z = df.groupby("SHOT_ZONE_BASIC").agg(
        att=("SHOT_MADE_FLAG", "size"), made=("SHOT_MADE_FLAG", "sum"), value=("VALUE", "first"),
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
    cmap = "RdYlGn_r" if defense else "RdYlGn"
    styled = z.style.format(fmt, na_rep="-").background_gradient(subset=["Pts/shot"], cmap=cmap, vmin=0.7, vmax=1.4)
    if "vs League" in z:
        styled = styled.background_gradient(subset=["vs League"], cmap=cmap, vmin=-0.08, vmax=0.08)
    return styled


def shooting_line(df):
    threes = df[df["VALUE"] == 3]
    efg = (df["SHOT_MADE_FLAG"].sum() + 0.5 * threes["SHOT_MADE_FLAG"].sum()) / max(len(df), 1)
    return dict(FGA=len(df), FG=df["SHOT_MADE_FLAG"].mean() if len(df) else float("nan"),
                FG3A=len(threes), FG3=threes["SHOT_MADE_FLAG"].mean() if len(threes) else float("nan"),
                EFG=efg, PPS=(df["SHOT_MADE_FLAG"] * df["VALUE"]).mean() if len(df) else float("nan"))


def small_sample(n, limit=100):
    if n < limit:
        st.caption(f"Only {n} shots: small sample, don't read too much into it.")


def need_pbp(T):
    if not T["has_pbp"]:
        st.info("This needs play-by-play for this team and season. Run `python update.py` "
                "(or `python update.py --season YYYY-YY` for a past season) to pull it.")
        return True
    return False


# ---------------------------------------------------------------------------
# Sidebar: season, team, situation
# ---------------------------------------------------------------------------

if not db.DB_PATH.exists():
    st.error("No database yet. Run `python update.py` in Terminal first.")
    st.stop()

with st.sidebar:
    st.title("🏀 NBA Lab")
    SEASONS = db.seasons()
    season = st.selectbox("Season", SEASONS)
    TEAMS = db.teams_in(season)
    abbrs = sorted(TEAMS)
    team = st.selectbox("Team", abbrs, index=abbrs.index(DEFAULT_TEAM) if DEFAULT_TEAM in abbrs else 0,
                        format_func=lambda t: f"{t}: {TEAMS[t][1]}")

T = load_team(team, season)
L = load_league(season)
games, shots_all = T["games"], T["shots"]
team_name, team_id = T["team_name"], T["team_id"]
league_zone = L["league_zone"] if L["shot_teams"] > 2 else None
players = shots_all["PLAYER_NAME"].value_counts().index.tolist()
name_to_id = shots_all.drop_duplicates("PLAYER_NAME").set_index("PLAYER_NAME")["PLAYER_ID"].to_dict()

with st.sidebar:
    wins = (games["WL"] == "W").sum()
    st.metric("Record", f"{wins}-{len(games) - wins}")
    rk = L["ratings"].loc[team] if team in L["ratings"].index else None
    if rk is not None:
        st.caption(f"Net rating {rk['NET']:+.1f} (#{rk['NET_RANK']} in NBA)")
    st.divider()
    situation = st.radio(
        "Situation", ["All minutes", "Clutch only"], disabled=not T["has_pbp"],
        help="Clutch = last 5 minutes of the 4th quarter or overtime, score within 5. "
             "Applies to Shot Chart, Lineups, Players and Compare.",
    )
    st.divider()
    log = db.read("SELECT * FROM update_log ORDER BY ran_at DESC LIMIT 1")
    st.caption(f"Data last updated: {log['ran_at'].iloc[0] if len(log) else 'never'}")
    if st.button("🔄 Pull latest games", width="stretch", help="Runs update.py for the current season"):
        with st.spinner("Talking to NBA.com... (a few minutes)"):
            refresh_data()
        st.rerun()

CLUTCH = situation == "Clutch only"
shots = shots_all[shots_all["CLUTCH"]] if CLUTCH else shots_all

st.markdown(f"## {team_name} · {season}")
if CLUTCH:
    st.info(f"🔥 **Clutch mode:** last 5 minutes of close games only "
            f"({shots['GAME_ID'].nunique()} games, {len(shots)} shots). Small samples: a lead, not a verdict.")

tabs = st.tabs(["📊 Season", "🏀 Game", "🎯 Shot Chart", "👥 Lineups", "🧠 Schemes", "📋 Scouting",
                "🛡️ Defense", "🧑 Roster", "🔎 Player", "⚔️ Compare"])
(tab_season, tab_game, tab_shots, tab_lineups, tab_schemes, tab_scout,
 tab_defense, tab_roster, tab_player, tab_compare) = tabs

# ---------- Season ----------
with tab_season:
    c1, c2, c3, c4 = st.columns(4)
    home, road = games[games["HOME"]], games[~games["HOME"]]
    c1.metric("Home", f"{(home['WL'] == 'W').sum()}-{(home['WL'] == 'L').sum()}",
              f"{home['PLUS_MINUS'].mean():+.1f} per game" if len(home) else None)
    c2.metric("Road", f"{(road['WL'] == 'W').sum()}-{(road['WL'] == 'L').sum()}",
              f"{road['PLUS_MINUS'].mean():+.1f} per game" if len(road) else None)
    if rk is not None:
        c3.metric(f"Offense (#{rk['ORTG_RANK']})", f"{rk['ORTG']:.1f}", help="Points scored per 100 possessions")
        c4.metric(f"Defense (#{rk['DRTG_RANK']})", f"{rk['DRTG']:.1f}", help="Points allowed per 100 possessions")

    st.subheader("Every game, by point margin")
    margin = go.Figure(go.Bar(
        x=games["GAME_DATE"], y=games["PLUS_MINUS"],
        marker_color=[GREEN if v > 0 else RED for v in games["PLUS_MINUS"]],
        customdata=games[["MATCHUP", "PTS"]],
        hovertemplate="%{x}<br>%{customdata[0]}<br>%{customdata[1]} pts, %{y:+} margin<extra></extra>",
    ))
    margin.add_trace(go.Scatter(
        x=games["GAME_DATE"], y=games["PLUS_MINUS"].rolling(5, min_periods=1).mean(),
        mode="lines", name="5-game average", line=dict(color=INK, width=2),
    ))
    margin.update_layout(height=360, margin=dict(t=10), showlegend=False, yaxis_title="Point margin")
    st.plotly_chart(margin, width="stretch", key="margin_chart")

    st.subheader("Game log")
    st.dataframe(
        games.sort_values("GAME_DATE", ascending=False)[
            ["GAME_DATE", "MATCHUP", "WL", "PTS", "PLUS_MINUS", "FG_PCT", "FG3M", "FG3A", "FG3_PCT", "AST", "TOV", "REB"]
        ],
        hide_index=True, width="stretch",
    )

# ---------- Game ----------
with tab_game:
    g = games.sort_values("GAME_DATE", ascending=False).copy()
    g["LABEL"] = (
        pd.to_datetime(g["GAME_DATE"]).dt.strftime("%b %d") + "  " + g["MATCHUP"].str.replace(f"{team} ", "")
        + "  (" + g["WL"] + " " + g["PTS"].astype(str) + "-" + (g["PTS"] - g["PLUS_MINUS"]).astype(int).astype(str) + ")"
    )
    label = st.selectbox("Pick a game", g["LABEL"])
    game = g[g["LABEL"] == label].iloc[0]
    gid = game["GAME_ID"]
    flow = T["flow"][T["flow"]["gameId"] == gid] if T["flow"] is not None else pd.DataFrame()

    if flow.empty:
        need_pbp(dict(has_pbp=False))
    else:
        st.subheader("How the game went")
        fig = go.Figure(go.Scatter(
            x=flow["T"] / 60, y=flow["MARGIN"], mode="lines", line=dict(shape="hv", color=INK, width=2),
            fill="tozeroy", fillcolor="rgba(42,157,143,0.15)",
            customdata=flow[["US", "THEM", "period"]],
            hovertemplate=f"Q%{{customdata[2]}}, %{{x:.1f}} min in<br>{team} %{{customdata[0]:.0f}} - %{{customdata[1]:.0f}}<extra></extra>",
        ))
        for q in [12, 24, 36]:
            fig.add_vline(x=q, line=dict(color="#bbb", dash="dot"))
        fig.add_hline(y=0, line=dict(color="#888"))
        fig.update_layout(height=300, margin=dict(t=10), xaxis_title="Minutes into the game",
                          yaxis_title=f"{team} lead (+) / trail (-)")
        st.plotly_chart(fig, width="stretch", key="flow_chart")
        m1, m2, m3 = st.columns(3)
        m1.metric("Final", f"{game['WL']} {game['PTS']}-{int(game['PTS'] - game['PLUS_MINUS'])}")
        m2.metric("Biggest lead", f"{flow['MARGIN'].max():+.0f}")
        m3.metric("Biggest deficit", f"{flow['MARGIN'].min():+.0f}")

        left, right = st.columns([3, 2])
        with left:
            st.subheader("Shots")
            who = st.radio("Show", [team, "Opponent"], horizontal=True, key="game_who")
            gs = shots_all[shots_all["GAME_ID"] == gid] if who == team else T["opp_shots"][T["opp_shots"]["GAME_ID"] == gid]
            if gs.empty:
                st.info("No shots for this side yet.")
            else:
                st.markdown(f"**{gs['SHOT_MADE_FLAG'].sum()}/{len(gs)} ({gs['SHOT_MADE_FLAG'].mean():.1%})**")
                st.plotly_chart(shot_chart(gs, 520), width="stretch", key="game_shot_chart")
        with right:
            st.subheader("Lineups this game")
            lg = lineup_stats(T["pbp"][T["pbp"]["gameId"] == gid], T["lineups"][T["lineups"]["gameId"] == gid], team)
            st.dataframe(
                lg[lg["MIN"] >= 1].sort_values("MIN", ascending=False)[["LINEUP", "MIN", "PTS_FOR", "PTS_AGAINST", "PLUS_MINUS"]]
                .style.format({"MIN": "{:.1f}", "PTS_FOR": "{:.0f}", "PTS_AGAINST": "{:.0f}", "PLUS_MINUS": "{:+.0f}"})
                .background_gradient(subset=["PLUS_MINUS"], cmap="RdYlGn", vmin=-8, vmax=8),
                hide_index=True, width="stretch", height=480,
            )

# ---------- Shot Chart ----------
with tab_shots:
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
                st.markdown(f"**{df['SHOT_MADE_FLAG'].sum()}/{len(df)} ({df['SHOT_MADE_FLAG'].mean():.1%})**, hover any shot for details")
                st.plotly_chart(shot_chart(df), width="stretch", key="shot_tab_chart")
        with right:
            if not df.empty:
                st.markdown("**By zone**: points per shot = FG% x shot value. "
                            + ("*vs League* compares to every NBA shot from that zone." if league_zone is not None else ""))
                st.dataframe(zone_table(df, league_zone), width="stretch")
                small_sample(len(df))
                if df["ASSISTER"].notna().any():
                    st.markdown("**Who set up the makes**")
                    st.dataframe(df["ASSISTER"].value_counts().rename("assists").head(8), width="stretch")

# ---------- Lineups ----------
with tab_lineups:
    if not need_pbp(T):
        st.subheader("Lineup leaderboard")
        st.markdown("Every five-man group. **Net rating** = points scored minus points allowed per 100 "
                    "possessions. +5 is very good, +10 is elite. Click a column to sort.")
        min_minutes = st.slider("Minimum minutes together", 0, 60, 3 if CLUTCH else 15)
        lu_src = T["lu_clutch"] if CLUTCH else T["lu_season"]
        board = lu_src[lu_src["MIN"] >= min_minutes].sort_values("NET_RTG", ascending=False)
        st.dataframe(
            board[["LINEUP", "MIN", "GAMES", "POSS", "PLUS_MINUS", "OFF_RTG", "DEF_RTG", "NET_RTG"]]
            .style.format({"MIN": "{:.1f}", "POSS": "{:.0f}", "PLUS_MINUS": "{:+.0f}",
                           "OFF_RTG": "{:.1f}", "DEF_RTG": "{:.1f}", "NET_RTG": "{:+.1f}"})
            .background_gradient(subset=["NET_RTG"], cmap="RdYlGn", vmin=-15, vmax=15),
            hide_index=True, width="stretch",
        )
        st.caption("Lineups with few minutes swing wildly. Raise the minimum to see who's really good.")

        st.divider()
        st.subheader("On / off explorer")
        st.markdown("Pick who must be **on** the floor and who must be **off**. Every shot under those conditions shows up below.")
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
            m4.metric("Points per shot", f"{a['PPS']:.2f}", f"{a['PPS'] - b_['PPS']:+.2f} vs. all other shots" if len(rest) else None)
            left, right = st.columns([3, 2])
            with left:
                st.plotly_chart(shot_chart(sel), width="stretch", key="lineup_tab_chart")
            with right:
                st.markdown("**By zone**")
                st.dataframe(zone_table(sel, league_zone), width="stretch")
            small_sample(len(sel))

# ---------- Schemes ----------
with tab_schemes:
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
            return pd.DataFrame({
                "Frequency": mine["POSS_PCT"], "PPP": mine["PPP"], "League PPP": lg,
                "Percentile": mine["PERCENTILE"] * 100,
            }).dropna(subset=["Frequency"]).sort_values("Frequency", ascending=False)

        def bar_vs_league(prof, title, key, lower_is_better=False):
            better = (prof["PPP"] < prof["League PPP"]) if lower_is_better else (prof["PPP"] > prof["League PPP"])
            fig = go.Figure()
            fig.add_trace(go.Bar(y=prof.index, x=prof["PPP"], orientation="h", name=team,
                                 marker_color=[GREEN if b else RED for b in better]))
            fig.add_trace(go.Scatter(y=prof.index, x=prof["League PPP"], mode="markers", name="League average",
                                     marker=dict(symbol="line-ns", size=18, line=dict(width=3, color=INK))))
            fig.update_layout(title=title, height=420, margin=dict(t=40, l=10), xaxis_title="Points per possession",
                              yaxis=dict(autorange="reversed"), legend=dict(orientation="h", y=-0.15))
            st.plotly_chart(fig, width="stretch", key=key)

        fmt = {"Frequency": "{:.1%}", "PPP": "{:.2f}", "League PPP": "{:.2f}", "Percentile": "{:.0f}"}
        a, b = st.columns(2)
        prof_o, prof_d = profile(off_pt, team), profile(def_pt, team)
        with a:
            st.subheader("Offense")
            bar_vs_league(prof_o, f"{team} offense: green = better than league", "pt_off")
            st.dataframe(prof_o.style.format(fmt), width="stretch")
        with b:
            st.subheader("Defense")
            bar_vs_league(prof_d, f"{team} defense: green = holds teams below league", "pt_def", lower_is_better=True)
            st.dataframe(prof_d.style.format(fmt), width="stretch")

        st.divider()
        st.subheader("Who runs what")
        ppl = pt[(pt["LEVEL"] == "player") & (pt["TEAM_ABBREVIATION"] == team)].copy()
        if not ppl.empty and len(prof_o):
            ppl["PLAY"] = play_name(ppl["PLAY_TYPE"])
            choice = st.selectbox("Play type", list(prof_o.index), key="who_runs")
            w = ppl[ppl["PLAY"] == choice].sort_values("POSS", ascending=False)
            st.dataframe(w[["PLAYER_NAME", "GP", "POSS", "PPP", "FG_PCT", "TOV_POSS_PCT", "PERCENTILE"]]
                         .rename(columns={"TOV_POSS_PCT": "TOV%", "FG_PCT": "FG%"})
                         .style.format({"POSS": "{:.0f}", "PPP": "{:.2f}", "FG%": "{:.1%}", "TOV%": "{:.1%}", "PERCENTILE": "{:.0%}"}),
                         hide_index=True, width="stretch")

    st.divider()
    st.subheader("Who guards whom")
    mu = L["matchups"]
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
            poss=("PARTIAL_POSS", "sum"), pts=("PLAYER_PTS", "sum"), defenders=("DEF_PLAYER_NAME", "nunique"),
        )
        top = m.sort_values("PARTIAL_POSS", ascending=False).drop_duplicates("OFF_PLAYER_NAME").set_index("OFF_PLAYER_NAME")
        per_off["main_defender"] = top["DEF_PLAYER_NAME"]
        per_off["main_share"] = top["PARTIAL_POSS"] / per_off["poss"]
        per_off["pts_per_100"] = per_off["pts"] / per_off["poss"] * 100
        per_off = per_off.sort_values("poss", ascending=False).head(25)
        st.dataframe(
            per_off.rename(columns={"poss": "Possessions", "pts": "Points", "defenders": "# defenders",
                                    "main_defender": "Main defender", "main_share": "Main defender share",
                                    "pts_per_100": "Pts per 100 poss"})
            .style.format({"Possessions": "{:.0f}", "Points": "{:.0f}", "Main defender share": "{:.0%}", "Pts per 100 poss": "{:.1f}"}),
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
with tab_scout:
    ratings = L["ratings"]
    opps = [t for t in ratings.sort_values("NET", ascending=False).index if t != team]
    opp = st.selectbox("Scout an opponent", opps, format_func=lambda t: f"{t}: {ratings.loc[t, 'TEAM']}", key="scout_opp")
    r, b = ratings.loc[opp], ratings.loc[team]

    st.header(f"Scouting report: {r['TEAM']}")
    m = st.columns(5)
    m[0].metric("Record", f"{r['W']}-{r['GP'] - r['W']}")
    m[1].metric(f"Offense (#{r['ORTG_RANK']} in NBA)", f"{r['ORTG']:.1f}", help="Points scored per 100 possessions")
    m[2].metric(f"Defense (#{r['DRTG_RANK']} in NBA)", f"{r['DRTG']:.1f}", help="Points allowed per 100 possessions")
    m[3].metric(f"Net rating (#{r['NET_RANK']})", f"{r['NET']:+.1f}")
    m[4].metric(f"Pace (#{r['PACE_RANK']} fastest)", f"{r['PACE']:.1f}", help="Possessions per game")
    st.caption(f"{team} for comparison: offense {b['ORTG']:.1f} (#{b['ORTG_RANK']}), defense {b['DRTG']:.1f} "
               f"(#{b['DRTG_RANK']}), net {b['NET']:+.1f} (#{b['NET_RANK']}), pace {b['PACE']:.1f}.")

    h2h = games[games["OPP"] == opp]
    if len(h2h):
        st.markdown("**Already played this season:** " + ", ".join(
            f"{pd.to_datetime(row.GAME_DATE):%b %d} {row.WL} {row.PTS}-{int(row.PTS - row.PLUS_MINUS)}" for row in h2h.itertuples()))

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
                st.markdown(f"- **{play}**: {team} scores {bo.loc[play, 'PPP']:.2f} per possession "
                            f"({row['freq']:.0%} of their offense), {opp} allows {od.loc[play, 'PPP']:.2f}.")
        with k2:
            st.markdown(f"**🔴 What {opp} will try to do**")
            for play, row in oo.sort_values("POSS_PCT", ascending=False).head(3).iterrows():
                extra = f" {team} allows {bd.loc[play, 'PPP']:.2f} on it." if play in bd.index else ""
                st.markdown(f"- **{play}**: {row['POSS_PCT']:.0%} of their offense at {row['PPP']:.2f} per possession.{extra}")
        worst = threat.sort_values("score", ascending=False).head(1)
        if len(worst) and worst["edge"].iloc[0] > 0:
            p = worst.index[0]
            st.warning(f"⚠️ Biggest danger: **{p}**. {opp} is better at it ({oo.loc[p, 'PPP']:.2f}) than {team} "
                       f"usually allows ({bd.loc[p, 'PPP']:.2f}), and they run it {oo.loc[p, 'POSS_PCT']:.0%} of the time.")

    st.subheader(f"How {opp} shoot")
    their = _prep_shots(db.team_shots(TEAMS[opp][0], season))
    if their.empty:
        st.info("No shots for this team yet. Run `python update.py`.")
    else:
        left, right = st.columns([3, 2])
        with left:
            st.plotly_chart(shot_chart(their, 540), width="stretch", key="scout_chart")
        with right:
            st.markdown("**By zone vs. the league**")
            st.dataframe(zone_table(their, league_zone), width="stretch")
        st.markdown("**Who takes their shots**")
        rows = []
        for name, grp_ in their.groupby("PLAYER_NAME"):
            sl = shooting_line(grp_)
            rows.append({"Player": name, "Shots": sl["FGA"], "FG%": sl["FG"], "3PA": sl["FG3A"], "3P%": sl["FG3"],
                         "eFG%": sl["EFG"], "Share at rim": (grp_["SHOT_ZONE_BASIC"] == "Restricted Area").mean()})
        st.dataframe(pd.DataFrame(rows).sort_values("Shots", ascending=False).head(8)
                     .style.format({"FG%": "{:.1%}", "3P%": "{:.1%}", "eFG%": "{:.1%}", "Share at rim": "{:.0%}"}, na_rep="-"),
                     hide_index=True, width="stretch")

    with st.expander("League table (every team's ratings)"):
        st.dataframe(ratings.sort_values("NET", ascending=False)[["TEAM", "GP", "W", "ORTG", "DRTG", "NET", "PACE"]]
                     .style.format({"ORTG": "{:.1f}", "DRTG": "{:.1f}", "NET": "{:+.1f}", "PACE": "{:.1f}"}),
                     width="stretch")

# ---------- Defense ----------
with tab_defense:
    opp_shots = T["opp_shots"]
    if opp_shots.empty:
        st.info("No opponent shots yet. Run `python update.py` to pull all 30 teams.")
    else:
        st.markdown(f"Every shot opponents took **against {team_name}**, compared to how the whole league shoots from each zone. "
                    "Colors are flipped here: **green = opponents shooting worse than usual** (good defense).")
        d1, d2 = st.columns(2)
        opp_pick = d1.selectbox("Opponent", ["All opponents"] + sorted(opp_shots["TEAM_NAME"].unique()), key="def_opp")
        kind_d = d2.radio("Shots", ["All", "2s", "3s"], horizontal=True, key="def_kind")
        od_ = opp_shots if opp_pick == "All opponents" else opp_shots[opp_shots["TEAM_NAME"] == opp_pick]
        if kind_d != "All":
            od_ = od_[od_["VALUE"] == (2 if kind_d == "2s" else 3)]
        m1, m2 = st.columns(2)
        m1.metric("Opponent FG%", f"{od_['SHOT_MADE_FLAG'].mean():.1%}")
        m2.metric("Opponent pts/shot", f"{(od_['SHOT_MADE_FLAG'] * od_['VALUE']).mean():.2f}")
        left, right = st.columns([3, 2])
        with left:
            st.plotly_chart(shot_chart(od_), width="stretch", key="def_chart")
        with right:
            st.dataframe(zone_table(od_, league_zone, defense=True), width="stretch")
            small_sample(len(od_))

# ---------- Roster ----------
with tab_roster:
    st.markdown(f"Every {team} player's shooting. Click a column header to sort. "
                "For everything on one player, use the **🔎 Player** tab.")
    rows = []
    for name, grp_ in shots.groupby("PLAYER_NAME"):
        sl = shooting_line(grp_)
        corner = grp_[grp_["SHOT_ZONE_BASIC"].str.contains("Corner")]
        rim = grp_[grp_["SHOT_ZONE_BASIC"] == "Restricted Area"]
        rows.append({
            "Player": name, "Shots": sl["FGA"], "FG%": sl["FG"], "3PA": sl["FG3A"], "3P%": sl["FG3"], "eFG%": sl["EFG"],
            "Corner 3%": corner["SHOT_MADE_FLAG"].mean() if len(corner) else None,
            "Rim FG%": rim["SHOT_MADE_FLAG"].mean() if len(rim) else None,
            "% of shots that are 3s": sl["FG3A"] / sl["FGA"], "Pts/shot": sl["PPS"],
        })
    if rows:
        table = pd.DataFrame(rows).sort_values("Shots", ascending=False)
        pct_cols = ["FG%", "3P%", "eFG%", "Corner 3%", "Rim FG%", "% of shots that are 3s"]
        st.dataframe(table.style.format({c: "{:.1%}" for c in pct_cols} | {"Pts/shot": "{:.2f}"}, na_rep="-"),
                     hide_index=True, width="stretch", height=560)

# ---------- Player page ----------
with tab_player:
    lp = L["players"]
    lp = lp.sort_values("SHOTS", ascending=False).drop_duplicates("PLAYER_ID")
    options = lp["PLAYER_ID"].tolist()
    label_of = {r.PLAYER_ID: f"{r.PLAYER_NAME} ({r.TEAM_NAME})" for r in lp.itertuples()}
    default_id = name_to_id.get(players[0]) if players else options[0]
    pid = st.selectbox("Find any player (type to search)", options, index=options.index(default_id) if default_id in options else 0,
                       format_func=lambda i: label_of.get(i, str(i)), key="pp_player")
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
        m = st.columns(6)
        m[0].metric("Shots", f"{sl['FGA']}")
        m[1].metric("FG%", f"{sl['FG']:.1%}")
        m[2].metric(f"3P% ({sl['FG3A']} att)", f"{sl['FG3']:.1%}" if sl["FG3A"] else "-")
        m[3].metric("eFG%", f"{sl['EFG']:.1%}")
        m[4].metric("Pts per shot", f"{sl['PPS']:.2f}")
        m[5].metric("eFG% percentile", f"{pct:.0%}" if pct is not None else "-",
                    help="Among players with 150+ shots this season. 90% = better than 90% of them.")

        left, right = st.columns([3, 2])
        with left:
            st.plotly_chart(shot_chart(ps_season.assign(ASSISTER=None), 560), width="stretch", key="pp_chart")
        with right:
            st.markdown("**By zone vs. the league**")
            st.dataframe(zone_table(ps_season, league_zone), width="stretch")

        st.subheader("Trends: rolling 10 games")
        pgm = ps_season.groupby(["GAME_ID", "DATE"]).apply(
            lambda d: pd.Series({"FGA": len(d), "FGM": d["SHOT_MADE_FLAG"].sum(),
                                 "FG3A": (d["VALUE"] == 3).sum(), "FG3M": d.loc[d["VALUE"] == 3, "SHOT_MADE_FLAG"].sum()}),
            include_groups=False,
        ).reset_index().sort_values("DATE")
        roll = pgm[["FGA", "FGM", "FG3A", "FG3M"]].rolling(10, min_periods=3).sum()
        pgm["eFG%"] = (roll["FGM"] + 0.5 * roll["FG3M"]) / roll["FGA"]
        pgm["3P%"] = roll["FG3M"] / roll["FG3A"]
        t1, t2 = st.columns(2)
        with t1:
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=pgm["DATE"], y=pgm["eFG%"], name="eFG%", line=dict(color=GREEN, width=3)))
            fig.add_trace(go.Scatter(x=pgm["DATE"], y=pgm["3P%"], name="3P%", line=dict(color=GOLD, width=2)))
            fig.update_layout(height=320, margin=dict(t=30), yaxis_tickformat=".0%", title="Shooting",
                              legend=dict(orientation="h", y=-0.2))
            st.plotly_chart(fig, width="stretch", key="pp_trend_eff")
        with t2:
            fig = go.Figure(go.Bar(x=pgm["DATE"], y=pgm["FGA"], name="Shots that game", marker_color="#cfd8dc"))
            fig.add_trace(go.Scatter(x=pgm["DATE"], y=pgm["FGA"].rolling(10, min_periods=3).mean(),
                                     name="10-game average", line=dict(color=INK, width=3)))
            fig.update_layout(height=320, margin=dict(t=30), title="Shot volume", legend=dict(orientation="h", y=-0.2))
            st.plotly_chart(fig, width="stretch", key="pp_trend_vol")

        pt = L["play_types"]
        ppt = pt[(pt["LEVEL"] == "player") & (pt.get("PLAYER_ID", pd.Series(dtype=float)) == pid)] if not pt.empty else pt
        if not ppt.empty:
            st.subheader("How he scores (play types)")
            ppt = ppt.assign(PLAY=play_name(ppt["PLAY_TYPE"])).sort_values("POSS", ascending=False)
            fig = go.Figure(go.Bar(x=ppt["PLAY"], y=ppt["POSS"], marker_color=GREEN,
                                   text=ppt["PPP"].map("{:.2f} PPP".format), textposition="outside",
                                   customdata=ppt["PERCENTILE"],
                                   hovertemplate="%{x}<br>%{y} possessions<br>Percentile: %{customdata:.0%}<extra></extra>"))
            fig.update_layout(height=360, margin=dict(t=20), yaxis_title="Possessions")
            st.plotly_chart(fig, width="stretch", key="pp_pt")

        mu_o, mu_d = db.player_matchups(pid, season), db.player_defense(pid, season)
        if len(mu_o) or len(mu_d):
            st.subheader("Matchups")
            a, b = st.columns(2)
            with a:
                st.markdown("**Who guards him most**")
                if len(mu_o):
                    st.dataframe(mu_o.sort_values("PARTIAL_POSS", ascending=False).head(10)[
                        ["DEF_PLAYER_NAME", "DEF_TEAM", "PARTIAL_POSS", "PLAYER_PTS", "MATCHUP_FGM", "MATCHUP_FGA"]]
                        .rename(columns={"DEF_PLAYER_NAME": "Defender", "DEF_TEAM": "Team", "PARTIAL_POSS": "Poss",
                                         "PLAYER_PTS": "Pts", "MATCHUP_FGM": "FGM", "MATCHUP_FGA": "FGA"})
                        .style.format({"Poss": "{:.0f}", "Pts": "{:.0f}", "FGM": "{:.0f}", "FGA": "{:.0f}"}), hide_index=True, width="stretch")
                    st.caption(f"Guarded by {mu_o['DEF_PLAYER_NAME'].nunique()} different defenders this season.")
            with b:
                st.markdown("**Who he guards most**")
                if len(mu_d):
                    d_ = mu_d.sort_values("PARTIAL_POSS", ascending=False).head(10)
                    d_ = d_.assign(PPP=d_["PLAYER_PTS"] / d_["PARTIAL_POSS"])
                    st.dataframe(d_[["OFF_PLAYER_NAME", "PARTIAL_POSS", "PLAYER_PTS", "PPP"]]
                                 .rename(columns={"OFF_PLAYER_NAME": "Scorer", "PARTIAL_POSS": "Poss", "PLAYER_PTS": "Pts allowed",
                                                  "PPP": "Pts per poss"})
                                 .style.format({"Poss": "{:.0f}", "Pts allowed": "{:.0f}", "Pts per poss": "{:.2f}"}),
                                 hide_index=True, width="stretch")

        if p_team:
            PT = load_team(p_team, season)
            if PT["has_pbp"]:
                st.subheader("On / off: how his team plays with him vs. without him")
                oo_ = on_off(PT["pbp"], PT["lineups"], p_team, pid)
                st.dataframe(oo_[["MIN", "POSS", "PLUS_MINUS", "OFF_RTG", "DEF_RTG", "NET_RTG"]]
                             .style.format({"MIN": "{:.0f}", "POSS": "{:.0f}", "PLUS_MINUS": "{:+.0f}",
                                            "OFF_RTG": "{:.1f}", "DEF_RTG": "{:.1f}", "NET_RTG": "{:+.1f}"}),
                             width="stretch")
                st.caption("On/off is noisy: it also reflects who he plays with and against. Read it next to everything else.")

        if hist["SEASON"].nunique() > 1:
            st.subheader("Season by season")
            rows = []
            for s_, grp_ in hist.groupby("SEASON"):
                sl_ = shooting_line(grp_)
                rows.append({"Season": s_, "Team": grp_["TEAM_NAME"].iloc[-1], "Shots": sl_["FGA"], "FG%": sl_["FG"],
                             "3P%": sl_["FG3"], "eFG%": sl_["EFG"], "Pts/shot": sl_["PPS"],
                             "Share of 3s": sl_["FG3A"] / sl_["FGA"],
                             "Share at rim": (grp_["SHOT_ZONE_BASIC"] == "Restricted Area").mean()})
            hs = pd.DataFrame(rows).sort_values("Season")
            st.dataframe(hs.style.format({"FG%": "{:.1%}", "3P%": "{:.1%}", "eFG%": "{:.1%}", "Pts/shot": "{:.2f}",
                                          "Share of 3s": "{:.0%}", "Share at rim": "{:.0%}"}, na_rep="-"),
                         hide_index=True, width="stretch")
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=hs["Season"], y=hs["eFG%"], name="eFG%", mode="lines+markers", line=dict(color=GREEN, width=3)))
            fig.add_trace(go.Scatter(x=hs["Season"], y=hs["Share of 3s"], name="Share of shots that are 3s",
                                     mode="lines+markers", line=dict(color=GOLD, width=2)))
            fig.update_layout(height=320, margin=dict(t=20), yaxis_tickformat=".0%", legend=dict(orientation="h", y=-0.2))
            st.plotly_chart(fig, width="stretch", key="pp_hist")
        else:
            st.caption("Season-by-season history shows up here once past seasons are in the database "
                       "(`python update.py --season 2025-26`).")

# ---------- Compare ----------
with tab_compare:
    st.markdown("Any two players in the league, side by side.")
    lp = L["players"].sort_values("SHOTS", ascending=False).drop_duplicates("PLAYER_ID")
    options = lp["PLAYER_ID"].tolist()
    label_of = {r.PLAYER_ID: f"{r.PLAYER_NAME} ({r.TEAM_NAME})" for r in lp.itertuples()}
    roster_ids = [name_to_id[p] for p in players[:2]] if len(players) >= 2 else options[:2]
    c1, c2 = st.columns(2)
    pa = c1.selectbox("Player A", options, index=options.index(roster_ids[0]) if roster_ids[0] in options else 0,
                      format_func=lambda i: label_of.get(i, str(i)), key="cmp_a")
    pb = c2.selectbox("Player B", options, index=options.index(roster_ids[1]) if roster_ids[1] in options else 1,
                      format_func=lambda i: label_of.get(i, str(i)), key="cmp_b")
    ha, hb = load_player_history(pa), load_player_history(pb)
    da, dbb = ha[ha["SEASON"] == season], hb[hb["SEASON"] == season]
    na_ = da["PLAYER_NAME"].iloc[0] if len(da) else label_of.get(pa)
    nb_ = dbb["PLAYER_NAME"].iloc[0] if len(dbb) else label_of.get(pb)

    def profile_row(df):
        sl = shooting_line(df)
        return {"Shots": sl["FGA"], "FG%": sl["FG"], "3P%": sl["FG3"], "eFG%": sl["EFG"], "Pts per shot": sl["PPS"],
                "Share of shots: rim": (df["SHOT_ZONE_BASIC"] == "Restricted Area").mean(),
                "Share of shots: mid-range": (df["SHOT_ZONE_BASIC"] == "Mid-Range").mean(),
                "Share of shots: 3s": (df["VALUE"] == 3).mean()}

    comp = pd.DataFrame({na_: profile_row(da), nb_: profile_row(dbb)})
    shown = comp.copy().astype(object)
    for r_ in comp.index:
        for col in comp.columns:
            v = comp.loc[r_, col]
            shown.loc[r_, col] = "-" if pd.isna(v) else ("{:.0f}" if r_ == "Shots" else "{:.2f}" if r_ == "Pts per shot" else "{:.1%}").format(v)
    st.table(shown)

    s1, s2 = st.columns(2)
    for col, name, df_, key in [(s1, na_, da, "cmp_chart_a"), (s2, nb_, dbb, "cmp_chart_b")]:
        with col:
            st.markdown(f"**{name}**: {df_['SHOT_MADE_FLAG'].sum()}/{len(df_)}")
            st.plotly_chart(shot_chart(df_, 480), width="stretch", key=key)

    st.markdown("**Zone by zone**")
    za = da.groupby("SHOT_ZONE_BASIC")["SHOT_MADE_FLAG"].agg(["size", "mean"])
    zb = dbb.groupby("SHOT_ZONE_BASIC")["SHOT_MADE_FLAG"].agg(["size", "mean"])
    zz = pd.DataFrame({f"{na_} att": za["size"], f"{na_} FG%": za["mean"], f"{nb_} att": zb["size"], f"{nb_} FG%": zb["mean"]})
    if league_zone is not None:
        zz["League FG%"] = league_zone
    st.dataframe(zz.style.format({c: ("{:.1%}" if "FG%" in c else "{:.0f}") for c in zz.columns}, na_rep="-"), width="stretch")

    pt = L["play_types"]
    if not pt.empty and "PLAYER_ID" in pt:
        ppl = pt[(pt["LEVEL"] == "player") & (pt["PLAYER_ID"].isin([pa, pb]))].copy()
        if not ppl.empty:
            ppl["PLAY"] = play_name(ppl["PLAY_TYPE"])
            st.markdown("**How they get their points** (bar = possessions, label = points per possession)")
            fig = go.Figure()
            for pid_, name, color in [(pa, na_, GREEN), (pb, nb_, "#264653")]:
                part = ppl[ppl["PLAYER_ID"] == pid_]
                fig.add_trace(go.Bar(x=part["PLAY"], y=part["POSS"], name=name, marker_color=color,
                                     text=part["PPP"].map("{:.2f}".format), textposition="outside"))
            fig.update_layout(barmode="group", height=380, margin=dict(t=20), yaxis_title="Possessions",
                              legend=dict(orientation="h", y=1.1))
            st.plotly_chart(fig, width="stretch", key="cmp_pt")
