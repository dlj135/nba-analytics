"""
app.py - the Celtics Lab dashboard.

Point-and-click version of the notebooks. No cells, no code: pick filters,
everything updates.

Run it:   streamlit run app.py
Stop it:  Ctrl+C in Terminal
"""
import math
import sqlite3
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from lineups import build_lineups
from metrics import game_flow, lineup_stats, play_context

PROJECT_DIR = Path(__file__).parent
DB_PATH = PROJECT_DIR / "data" / "nba.db"
TEAM = "BOS"
TEAM_ID = 1610612738

GREEN, RED, INK = "#2a9d8f", "#d1495b", "#222"

PLAY_TYPE_NAMES = {  # keys lowercase: NBA.com isn't consistent ("PRRollMan" vs "PRRollman")
    "transition": "Transition", "isolation": "Isolation",
    "prballhandler": "Pick & roll: ball handler", "prrollman": "Pick & roll: roll man",
    "postup": "Post-up", "spotup": "Spot-up", "handoff": "Handoff", "cut": "Cut",
    "offscreen": "Off screen", "offrebound": "Putbacks", "misc": "Misc",
}


def play_name(series):
    return series.str.lower().map(PLAY_TYPE_NAMES).fillna(series)

st.set_page_config(page_title="Celtics Lab", page_icon="🍀", layout="wide")


# ---------------------------------------------------------------------------
# Loading data (cached, so it only reads the database once per refresh)
# ---------------------------------------------------------------------------

def _read(conn, sql):
    """Read a table, or return an empty table if it doesn't exist yet."""
    try:
        return pd.read_sql(sql, conn)
    except Exception:
        return pd.DataFrame()


@st.cache_data
def load_data():
    conn = sqlite3.connect(DB_PATH)
    all_games = _read(conn, "SELECT * FROM team_games")
    all_shots = _read(conn, "SELECT * FROM shots")
    pbp = _read(conn, "SELECT * FROM play_by_play")
    log = _read(conn, "SELECT * FROM update_log ORDER BY ran_at DESC")
    play_types = _read(conn, "SELECT * FROM play_types")
    matchups = _read(conn, "SELECT * FROM matchups")
    conn.close()

    games = all_games[all_games["TEAM_ABBREVIATION"] == TEAM].sort_values("GAME_DATE").copy()
    games["HOME"] = games["MATCHUP"].str.contains("vs.")
    games["OPP"] = games["MATCHUP"].str[-3:]

    all_shots["VALUE"] = all_shots["SHOT_TYPE"].str[0].astype(int)  # "3PT Field Goal" -> 3
    all_shots["DATE"] = pd.to_datetime(all_shots["GAME_DATE"], format="%Y%m%d")
    our_game_ids = set(games["GAME_ID"])

    # attach the five Celtics on the floor to every Celtics shot (same trick as lineups.ipynb)
    lineups = build_lineups(pbp, TEAM_ID)
    fg = pbp[pbp["isFieldGoal"] == 1].copy()
    clock = fg["clock"].str.extract(r"PT(\d+)M(\d+)")
    fg["MIN_LEFT"] = clock[0].astype(int)
    fg["SEC_LEFT"] = clock[1].astype(int)
    shots = (
        all_shots[all_shots["TEAM_ID"] == TEAM_ID]
        .merge(
            fg[["gameId", "period", "personId", "MIN_LEFT", "SEC_LEFT", "actionId", "description"]],
            left_on=["GAME_ID", "PERIOD", "PLAYER_ID", "MINUTES_REMAINING", "SECONDS_REMAINING"],
            right_on=["gameId", "period", "personId", "MIN_LEFT", "SEC_LEFT"],
            how="left",
        )
        .merge(lineups[["gameId", "actionId", "LINEUP_IDS", "LINEUP"]], on=["gameId", "actionId"], how="left")
        .drop_duplicates(["GAME_ID", "GAME_EVENT_ID"])
    )
    shots["LINEUP_IDS"] = shots["LINEUP_IDS"].apply(lambda x: x if isinstance(x, tuple) else ())
    shots["ASSISTER"] = shots["description"].str.extract(r"\(([^()]+?) \d+ AST\)")[0]
    shots["HOME"] = shots["HTM"] == TEAM

    # score situation for every shot (for the clutch filter)
    ctx = play_context(pbp, TEAM)
    shots = shots.merge(ctx[["gameId", "actionId", "MARGIN_BEFORE", "CLUTCH"]], on=["gameId", "actionId"], how="left")
    shots["CLUTCH"] = shots["CLUTCH"].fillna(False).astype(bool)

    # opponents' shots in our games = our defense
    opp_shots = all_shots[(all_shots["GAME_ID"].isin(our_game_ids)) & (all_shots["TEAM_ID"] != TEAM_ID)].copy()
    has_league = all_shots["TEAM_ID"].nunique() > 2

    flow = game_flow(pbp, TEAM)
    lu_season = lineup_stats(pbp, lineups, TEAM)
    lu_clutch = lineup_stats(pbp, lineups, TEAM, clutch_only=True)
    return dict(
        games=games, all_games=all_games, shots=shots, all_shots=all_shots, opp_shots=opp_shots,
        has_league=has_league, pbp=pbp, lineups=lineups, flow=flow, lu_season=lu_season, lu_clutch=lu_clutch,
        log=log, play_types=play_types, matchups=matchups,
    )


def refresh_data():
    """Run the collector, then reload everything."""
    import update
    update.main()
    st.cache_data.clear()


# ---------------------------------------------------------------------------
# Court drawing (Plotly, so charts are hoverable)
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
    if "ASSISTER" not in df:
        df = df.assign(ASSISTER="-")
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


def zone_table(df, league=None):
    """Shots by zone. If league shots are given, add league FG% and the difference."""
    z = df.groupby("SHOT_ZONE_BASIC").agg(
        att=("SHOT_MADE_FLAG", "size"), made=("SHOT_MADE_FLAG", "sum"), value=("VALUE", "first"),
    )
    z["FG%"] = z["made"] / z["att"]
    z["Pts/shot"] = z["FG%"] * z["value"]
    z["Share"] = z["att"] / z["att"].sum()
    fmt = {"FG%": "{:.1%}", "Pts/shot": "{:.2f}", "Share": "{:.1%}"}
    if league is not None and len(league):
        lg = league.groupby("SHOT_ZONE_BASIC")["SHOT_MADE_FLAG"].mean()
        z["League FG%"] = lg
        z["vs League"] = z["FG%"] - z["League FG%"]
        fmt |= {"League FG%": "{:.1%}", "vs League": "{:+.1%}"}
    z = z.drop(columns=["value", "made"]).sort_values("att", ascending=False)
    styled = z.style.format(fmt, na_rep="-").background_gradient(subset=["Pts/shot"], cmap="RdYlGn", vmin=0.7, vmax=1.4)
    if "vs League" in z:
        styled = styled.background_gradient(subset=["vs League"], cmap="RdYlGn", vmin=-0.08, vmax=0.08)
    return styled


def small_sample(n, limit=100):
    if n < limit:
        st.caption(f"Only {n} shots: small sample, don't read too much into it (rule #5).")


# ---------------------------------------------------------------------------
# The app
# ---------------------------------------------------------------------------

if not DB_PATH.exists():
    st.error("No database yet. Run `python update.py` in Terminal first.")
    st.stop()

D = load_data()
games, shots, log = D["games"], D["shots"], D["log"]
players = shots["PLAYER_NAME"].value_counts().index.tolist()
name_to_id = shots.drop_duplicates("PLAYER_NAME").set_index("PLAYER_NAME")["PLAYER_ID"].to_dict()
league = D["all_shots"] if D["has_league"] else None

with st.sidebar:
    st.title("🍀 Celtics Lab")
    wins = (games["WL"] == "W").sum()
    st.metric("Record", f"{wins}-{len(games) - wins}")
    last_run = log["ran_at"].iloc[0] if len(log) else "never"
    st.caption(f"Data last updated: {last_run}")
    if st.button("🔄 Pull latest games", width="stretch"):
        with st.spinner("Talking to NBA.com... (a few minutes the first time)"):
            refresh_data()
        st.rerun()
    st.divider()
    situation = st.radio(
        "Situation", ["All minutes", "Clutch only"],
        help="Clutch = last 5 minutes of the 4th quarter or overtime, score within 5. "
             "Applies to Shot Chart, Lineups, Players and Compare.",
    )
    if not D["has_league"]:
        st.warning("Only Celtics shots so far. Run `python update.py` to pull all 30 teams "
                   "and unlock league averages + the Defense tab.")

CLUTCH = situation == "Clutch only"
if CLUTCH:
    shots = shots[shots["CLUTCH"]]
    st.info(f"🔥 **Clutch mode:** only the last 5 minutes of close games "
            f"({shots['GAME_ID'].nunique()} games, {len(shots)} Celtics shots). Small samples, so treat it as a lead, not a verdict.")

tabs = st.tabs(["📊 Season", "🏀 Game", "🎯 Shot Chart", "👥 Lineups", "🧠 Schemes", "📋 Scouting",
                "🛡️ Defense", "🧑 Players", "⚔️ Compare"])
(tab_season, tab_game, tab_shots, tab_lineups, tab_schemes, tab_scout,
 tab_defense, tab_players, tab_compare) = tabs

# ---------- Season ----------
with tab_season:
    c1, c2, c3, c4 = st.columns(4)
    home, road = games[games["HOME"]], games[~games["HOME"]]
    c1.metric("Home", f"{(home['WL'] == 'W').sum()}-{(home['WL'] == 'L').sum()}", f"{home['PLUS_MINUS'].mean():+.1f} per game")
    c2.metric("Road", f"{(road['WL'] == 'W').sum()}-{(road['WL'] == 'L').sum()}", f"{road['PLUS_MINUS'].mean():+.1f} per game")
    lu = D["lu_season"]
    off_rtg = lu["PTS_FOR"].sum() / lu["POSS"].sum() * 100
    def_rtg = lu["PTS_AGAINST"].sum() / lu["POSS"].sum() * 100
    c3.metric("Offensive rating", f"{off_rtg:.1f}", help="Points scored per 100 possessions")
    c4.metric("Defensive rating", f"{def_rtg:.1f}", f"Net {off_rtg - def_rtg:+.1f}", help="Points allowed per 100 possessions")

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
        pd.to_datetime(g["GAME_DATE"]).dt.strftime("%b %d") + "  " + g["MATCHUP"].str.replace("BOS ", "")
        + "  (" + g["WL"] + " " + g["PTS"].astype(str) + "-" + (g["PTS"] - g["PLUS_MINUS"]).astype(int).astype(str) + ")"
    )
    label = st.selectbox("Pick a game", g["LABEL"])
    game = g[g["LABEL"] == label].iloc[0]
    gid = game["GAME_ID"]

    flow = D["flow"][D["flow"]["gameId"] == gid]
    if flow.empty:
        st.info("No play-by-play for this game yet. Run `python update.py`.")
    else:
        st.subheader("How the game went")
        fig = go.Figure(go.Scatter(
            x=flow["T"] / 60, y=flow["MARGIN"], mode="lines", line=dict(shape="hv", color=INK, width=2),
            fill="tozeroy", fillcolor="rgba(42,157,143,0.15)",
            customdata=flow[["US", "THEM", "period"]],
            hovertemplate="Q%{customdata[2]}, %{x:.1f} min in<br>BOS %{customdata[0]:.0f} - %{customdata[1]:.0f}<extra></extra>",
        ))
        for q in [12, 24, 36]:
            fig.add_vline(x=q, line=dict(color="#bbb", dash="dot"))
        fig.add_hline(y=0, line=dict(color="#888"))
        fig.update_layout(height=300, margin=dict(t=10), xaxis_title="Minutes into the game",
                          yaxis_title="Celtics lead (+) / trail (-)")
        st.plotly_chart(fig, width="stretch", key="flow_chart")
        biggest_lead, biggest_hole = flow["MARGIN"].max(), flow["MARGIN"].min()
        m1, m2, m3 = st.columns(3)
        m1.metric("Final", f"{game['WL']} {game['PTS']}-{int(game['PTS'] - game['PLUS_MINUS'])}")
        m2.metric("Biggest lead", f"{biggest_lead:+.0f}")
        m3.metric("Biggest deficit", f"{biggest_hole:+.0f}")

        left, right = st.columns([3, 2])
        with left:
            st.subheader("Shots")
            who = st.radio("Show", ["Celtics", "Opponent"], horizontal=True, key="game_who")
            gs = shots[shots["GAME_ID"] == gid] if who == "Celtics" else D["opp_shots"][D["opp_shots"]["GAME_ID"] == gid]
            if gs.empty:
                st.info("No opponent shots yet: run `python update.py` to pull all 30 teams.")
            else:
                st.markdown(f"**{gs['SHOT_MADE_FLAG'].sum()}/{len(gs)} ({gs['SHOT_MADE_FLAG'].mean():.1%})**")
                st.plotly_chart(shot_chart(gs, 520), width="stretch", key="game_shot_chart")
        with right:
            st.subheader("Lineups this game")
            lg = lineup_stats(D["pbp"][D["pbp"]["gameId"] == gid], D["lineups"][D["lineups"]["gameId"] == gid], TEAM)
            st.dataframe(
                lg[lg["MIN"] >= 1].sort_values("MIN", ascending=False)[["LINEUP", "MIN", "PTS_FOR", "PTS_AGAINST", "PLUS_MINUS"]]
                .style.format({"MIN": "{:.1f}", "PTS_FOR": "{:.0f}", "PTS_AGAINST": "{:.0f}", "PLUS_MINUS": "{:+.0f}"})
                .background_gradient(subset=["PLUS_MINUS"], cmap="RdYlGn", vmin=-8, vmax=8),
                hide_index=True, width="stretch", height=480,
            )

# ---------- Shot Chart ----------
with tab_shots:
    f1, f2, f3, f4 = st.columns(4)
    who = f1.selectbox("Player", ["Whole team"] + players)
    quarters = f2.multiselect("Quarter", sorted(shots["PERIOD"].unique()), placeholder="All quarters")
    kind = f3.radio("Shots", ["All", "2s", "3s"], horizontal=True)
    where = f4.radio("Games", ["All", "Home", "Road"], horizontal=True)

    lo, hi = shots["DATE"].min().date(), shots["DATE"].max().date()
    dates = st.slider("Date range", min_value=lo, max_value=hi, value=(lo, hi))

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
                        + ("*vs League* compares to every NBA shot from that zone." if league is not None else ""))
            st.dataframe(zone_table(df, league), width="stretch")
            small_sample(len(df))
            if df["ASSISTER"].notna().any():
                st.markdown("**Who set up the makes**")
                st.dataframe(df["ASSISTER"].value_counts().rename("assists").head(8), width="stretch")

# ---------- Lineups ----------
with tab_lineups:
    st.subheader("Lineup leaderboard")
    st.markdown(
        "Every five-man group Boston has used. **Net rating** = points scored minus points allowed "
        "per 100 possessions. +5 is very good, +10 is elite. Click a column to sort."
    )
    min_minutes = st.slider("Minimum minutes together", 0, 60, 3 if CLUTCH else 15)
    lu_src = D["lu_clutch"] if CLUTCH else D["lu_season"]
    if CLUTCH:
        st.caption("Clutch minutes only. Drop the slider low: nobody has many clutch minutes.")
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
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Shots", len(sel))
        m2.metric("FG%", f"{sel['SHOT_MADE_FLAG'].mean():.1%}")
        three = sel[sel["VALUE"] == 3]
        m3.metric("3PT%", f"{three['SHOT_MADE_FLAG'].mean():.1%}" if len(three) else "-")
        pps = (sel["SHOT_MADE_FLAG"] * sel["VALUE"]).mean()
        rest_pps = (rest["SHOT_MADE_FLAG"] * rest["VALUE"]).mean() if len(rest) else 0
        m4.metric("Points per shot", f"{pps:.2f}", f"{pps - rest_pps:+.2f} vs. all other shots")

        left, right = st.columns([3, 2])
        with left:
            st.plotly_chart(shot_chart(sel), width="stretch", key="lineup_tab_chart")
        with right:
            st.markdown("**By zone**")
            st.dataframe(zone_table(sel, league), width="stretch")
        small_sample(len(sel))

# ---------- Schemes ----------
with tab_schemes:
    pt = D["play_types"]
    if pt.empty:
        st.info("No play type data yet. Run `python update.py` to pull it.")
    else:
        st.markdown(
            "**How Boston plays**, from NBA.com's Synergy play type data: every possession is tagged with the "
            "action that ended it (pick-and-roll, isolation, spot-up...). **Frequency** = how often they run it. "
            "**PPP** = points per possession. **Percentile** = rank vs. the league (100 = best)."
        )
        teams_pt = pt[pt["LEVEL"] == "team"].copy()
        teams_pt["PLAY"] = play_name(teams_pt["PLAY_TYPE"])
        off_pt = teams_pt[teams_pt["TYPE_GROUPING"].str.lower() == "offensive"]
        def_pt = teams_pt[teams_pt["TYPE_GROUPING"].str.lower() == "defensive"]

        def profile(df, team):
            mine = df[df["TEAM_ABBREVIATION"] == team].set_index("PLAY")
            lg = df.groupby("PLAY").apply(lambda x: x["PTS"].sum() / x["POSS"].sum(), include_groups=False)
            return pd.DataFrame({
                "Frequency": mine["POSS_PCT"], "PPP": mine["PPP"], "League PPP": lg,
                "Percentile": mine["PERCENTILE"] * 100,
            }).dropna(subset=["Frequency"]).sort_values("Frequency", ascending=False)

        def bar_vs_league(prof, title, key, lower_is_better=False):
            better = (prof["PPP"] < prof["League PPP"]) if lower_is_better else (prof["PPP"] > prof["League PPP"])
            fig = go.Figure()
            fig.add_trace(go.Bar(y=prof.index, x=prof["PPP"], orientation="h", name="Boston",
                                 marker_color=[GREEN if b else RED for b in better]))
            fig.add_trace(go.Scatter(y=prof.index, x=prof["League PPP"], mode="markers", name="League average",
                                     marker=dict(symbol="line-ns", size=18, line=dict(width=3, color=INK))))
            fig.update_layout(title=title, height=420, margin=dict(t=40, l=10), xaxis_title="Points per possession",
                              yaxis=dict(autorange="reversed"), legend=dict(orientation="h", y=-0.15))
            st.plotly_chart(fig, width="stretch", key=key)

        fmt = {"Frequency": "{:.1%}", "PPP": "{:.2f}", "League PPP": "{:.2f}", "Percentile": "{:.0f}"}
        a, b = st.columns(2)
        with a:
            st.subheader("Offense")
            prof_o = profile(off_pt, TEAM)
            bar_vs_league(prof_o, "Boston offense: green = better than league", "pt_off")
            st.dataframe(prof_o.style.format(fmt), width="stretch")
        with b:
            st.subheader("Defense")
            prof_d = profile(def_pt, TEAM)
            bar_vs_league(prof_d, "Boston defense: green = holds teams below league", "pt_def", lower_is_better=True)
            st.dataframe(prof_d.style.format(fmt), width="stretch")

        st.divider()
        st.subheader("Matchup preview: Boston vs. an opponent")
        opps = sorted(t for t in teams_pt["TEAM_ABBREVIATION"].unique() if t != TEAM)
        opp = st.selectbox("Opponent", opps, key="scheme_opp")
        x, y = st.columns(2)
        with x:
            st.markdown(f"**When Boston has the ball**: Boston offense vs. {opp} defense")
            bo, od = profile(off_pt, TEAM), profile(def_pt, opp)
            t = pd.DataFrame({"BOS runs it": bo["Frequency"], "BOS PPP": bo["PPP"], f"{opp} allows": od["PPP"]}).dropna()
            t["Edge"] = t["BOS PPP"] - t[f"{opp} allows"]
            st.dataframe(t.sort_values("BOS runs it", ascending=False).style
                         .format({"BOS runs it": "{:.1%}", "BOS PPP": "{:.2f}", f"{opp} allows": "{:.2f}", "Edge": "{:+.2f}"})
                         .background_gradient(subset=["Edge"], cmap="RdYlGn", vmin=-0.25, vmax=0.25), width="stretch")
        with y:
            st.markdown(f"**When {opp} has the ball**: {opp} offense vs. Boston defense")
            oo, bd = profile(off_pt, opp), profile(def_pt, TEAM)
            t = pd.DataFrame({f"{opp} runs it": oo["Frequency"], f"{opp} PPP": oo["PPP"], "BOS allows": bd["PPP"]}).dropna()
            t["BOS edge"] = t[f"{opp} PPP"] - t["BOS allows"]
            st.dataframe(t.sort_values(f"{opp} runs it", ascending=False).style
                         .format({f"{opp} runs it": "{:.1%}", f"{opp} PPP": "{:.2f}", "BOS allows": "{:.2f}", "BOS edge": "{:+.2f}"})
                         .background_gradient(subset=["BOS edge"], cmap="RdYlGn", vmin=-0.25, vmax=0.25), width="stretch")
        st.caption("Edge = how much better one side's number is. Green means Boston has the advantage in that action.")

        st.divider()
        st.subheader("Who runs what")
        ppl = pt[(pt["LEVEL"] == "player") & (pt["TEAM_ABBREVIATION"] == TEAM)].copy()
        if ppl.empty:
            st.info("No player play type data yet.")
        else:
            ppl["PLAY"] = play_name(ppl["PLAY_TYPE"])
            choice = st.selectbox("Play type", list(prof_o.index), key="who_runs")
            w = ppl[ppl["PLAY"] == choice].sort_values("POSS", ascending=False)
            st.dataframe(w[["PLAYER_NAME", "GP", "POSS", "PPP", "FG_PCT", "TOV_POSS_PCT", "PERCENTILE"]]
                         .rename(columns={"TOV_POSS_PCT": "TOV%", "FG_PCT": "FG%"})
                         .style.format({"POSS": "{:.0f}", "PPP": "{:.2f}", "FG%": "{:.1%}", "TOV%": "{:.1%}", "PERCENTILE": "{:.0%}"}),
                         hide_index=True, width="stretch")

    st.divider()
    st.subheader("Who guards whom")
    mu = D["matchups"]
    if mu.empty:
        st.info("No matchup data yet. Run `python update.py` to pull it.")
    else:
        st.markdown(
            "NBA.com tracks who was guarding whom on every possession. A player guarded by **lots of "
            "different defenders** is usually a sign of **switching**. One defender taking most of the "
            "possessions means a **set matchup**."
        )
        side = st.radio("View", ["Boston on defense", "Boston on offense"], horizontal=True, key="mu_side")
        m = mu[mu["SIDE"] == ("defense" if side == "Boston on defense" else "offense")]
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
        pick = st.selectbox("Break down one player", per_off.index, key="mu_pick")
        detail = m[m["OFF_PLAYER_NAME"] == pick].sort_values("PARTIAL_POSS", ascending=False)
        st.dataframe(
            detail[["DEF_PLAYER_NAME", "GP", "PARTIAL_POSS", "PLAYER_PTS", "MATCHUP_FGM", "MATCHUP_FGA", "MATCHUP_FG3M", "MATCHUP_FG3A"]]
            .rename(columns={"DEF_PLAYER_NAME": "Defender", "PARTIAL_POSS": "Possessions", "PLAYER_PTS": "Points allowed"}),
            hide_index=True, width="stretch",
        )

    with st.expander("What about positioning and spacing on the floor?"):
        st.markdown(
            "True positioning (where all 10 players stand on every frame) comes from optical tracking "
            "cameras. The NBA and its teams have it, but it isn't public. Two ways to get closer:\n\n"
            "1. **What's here now:** play types (which actions), shot locations (where shots come from), "
            "lineups (who's out there) and matchups (who guards whom, switching).\n"
            "2. **Later on the roadmap:** computer vision on game video to track player positions yourself. "
            "That's Phase 6, and it's where this project gets really unique."
        )

# ---------- Defense ----------
with tab_defense:
    opp_shots = D["opp_shots"]
    if opp_shots.empty:
        st.info("No opponent shots yet. Run `python update.py` (it now pulls all 30 teams).")
    else:
        st.markdown("Every shot opponents took **against Boston**, compared to how the whole league shoots from each zone.")
        d1, d2 = st.columns(2)
        opp_pick = d1.selectbox("Opponent", ["All opponents"] + sorted(opp_shots["TEAM_NAME"].unique()), key="def_opp")
        kind_d = d2.radio("Shots", ["All", "2s", "3s"], horizontal=True, key="def_kind")
        od = opp_shots if opp_pick == "All opponents" else opp_shots[opp_shots["TEAM_NAME"] == opp_pick]
        if kind_d != "All":
            od = od[od["VALUE"] == (2 if kind_d == "2s" else 3)]
        m1, m2, m3 = st.columns(3)
        m1.metric("Opponent FG%", f"{od['SHOT_MADE_FLAG'].mean():.1%}")
        lg_fg = league["SHOT_MADE_FLAG"].mean() if league is not None else None
        if lg_fg is not None:
            m2.metric("League FG%", f"{lg_fg:.1%}")
        m3.metric("Opponent pts/shot", f"{(od['SHOT_MADE_FLAG'] * od['VALUE']).mean():.2f}")
        left, right = st.columns([3, 2])
        with left:
            st.plotly_chart(shot_chart(od), width="stretch", key="def_chart")
        with right:
            st.markdown("**Where opponents shoot against Boston**. For defense, **red in vs League is good** "
                        "(opponents shooting worse than usual).")
            st.dataframe(zone_table(od, league), width="stretch")
            small_sample(len(od))

# ---------- Players ----------
with tab_players:
    st.markdown("Every Celtic's shooting profile. Click a column header to sort.")
    rows = []
    for name, grp in shots.groupby("PLAYER_NAME"):
        threes = grp[grp["VALUE"] == 3]
        corner = grp[grp["SHOT_ZONE_BASIC"].str.contains("Corner")]
        rim = grp[grp["SHOT_ZONE_BASIC"] == "Restricted Area"]
        rows.append({
            "Player": name,
            "Shots": len(grp),
            "FG%": grp["SHOT_MADE_FLAG"].mean(),
            "3PA": len(threes),
            "3P%": threes["SHOT_MADE_FLAG"].mean() if len(threes) else None,
            "Corner 3%": corner["SHOT_MADE_FLAG"].mean() if len(corner) else None,
            "Rim FG%": rim["SHOT_MADE_FLAG"].mean() if len(rim) else None,
            "% of shots that are 3s": len(threes) / len(grp),
            "Pts/shot": (grp["SHOT_MADE_FLAG"] * grp["VALUE"]).mean(),
        })
    table = pd.DataFrame(rows).sort_values("Shots", ascending=False)
    pct_cols = ["FG%", "3P%", "Corner 3%", "Rim FG%", "% of shots that are 3s"]
    st.dataframe(
        table.style.format({c: "{:.1%}" for c in pct_cols} | {"Pts/shot": "{:.2f}"}, na_rep="-"),
        hide_index=True, width="stretch", height=560,
    )

    st.divider()
    st.subheader("Trends: rolling 10 games")
    st.markdown("Is a player heating up or cooling off? Each point is the average of his last 10 games "
                "(all minutes, even in clutch mode). **eFG%** counts a made three as 1.5 makes, so it's fair to shooters.")
    season_shots = D["shots"]
    who_t = st.selectbox("Player", players, key="trend_player")

    def per_game(df):
        g = df.groupby(["GAME_ID", "DATE"]).agg(
            FGA=("SHOT_MADE_FLAG", "size"), FGM=("SHOT_MADE_FLAG", "sum"),
            FG3A=("VALUE", lambda v: (v == 3).sum()),
            FG3M=("SHOT_MADE_FLAG", lambda m: (m * (df.loc[m.index, "VALUE"] == 3)).sum()),
        ).reset_index().sort_values("DATE")
        r = g[["FGA", "FGM", "FG3A", "FG3M"]].rolling(10, min_periods=3).sum()
        g["eFG%"] = (r["FGM"] + 0.5 * r["FG3M"]) / r["FGA"]
        g["3P%"] = r["FG3M"] / r["FG3A"]
        g["Shots per game"] = g["FGA"].rolling(10, min_periods=3).mean()
        return g

    pg_player, pg_team = per_game(season_shots[season_shots["PLAYER_NAME"] == who_t]), per_game(season_shots)
    t1, t2 = st.columns(2)
    with t1:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=pg_player["DATE"], y=pg_player["eFG%"], name=f"{who_t} eFG%", line=dict(color=GREEN, width=3)))
        fig.add_trace(go.Scatter(x=pg_player["DATE"], y=pg_player["3P%"], name=f"{who_t} 3P%", line=dict(color="#e9c46a", width=2)))
        fig.add_trace(go.Scatter(x=pg_team["DATE"], y=pg_team["eFG%"], name="Team eFG%", line=dict(color="#999", dash="dot")))
        fig.update_layout(height=340, margin=dict(t=30), yaxis_tickformat=".0%", title="Shooting (rolling 10 games)",
                          legend=dict(orientation="h", y=-0.2))
        st.plotly_chart(fig, width="stretch", key="trend_eff")
    with t2:
        fig = go.Figure(go.Bar(x=pg_player["DATE"], y=pg_player["FGA"], name="Shots that game", marker_color="#cfd8dc"))
        fig.add_trace(go.Scatter(x=pg_player["DATE"], y=pg_player["Shots per game"], name="Rolling average",
                                 line=dict(color=INK, width=3)))
        fig.update_layout(height=340, margin=dict(t=30), title="Shot volume", legend=dict(orientation="h", y=-0.2))
        st.plotly_chart(fig, width="stretch", key="trend_vol")

# ---------- Compare ----------
with tab_compare:
    st.markdown("Two Celtics, side by side. Same filters as the sidebar (clutch mode works here too).")
    c1, c2 = st.columns(2)
    pa = c1.selectbox("Player A", players, index=0, key="cmp_a")
    pb = c2.selectbox("Player B", players, index=1 if len(players) > 1 else 0, key="cmp_b")

    def profile_row(df):
        made = df[df["SHOT_MADE_FLAG"] == 1]
        threes = df[df["VALUE"] == 3]
        return {
            "Shots": len(df),
            "FG%": df["SHOT_MADE_FLAG"].mean(),
            "3P%": threes["SHOT_MADE_FLAG"].mean() if len(threes) else float("nan"),
            "eFG%": (df["SHOT_MADE_FLAG"].sum() + 0.5 * threes["SHOT_MADE_FLAG"].sum()) / len(df) if len(df) else float("nan"),
            "Pts per shot": (df["SHOT_MADE_FLAG"] * df["VALUE"]).mean(),
            "Share of shots: rim": (df["SHOT_ZONE_BASIC"] == "Restricted Area").mean(),
            "Share of shots: mid-range": (df["SHOT_ZONE_BASIC"] == "Mid-Range").mean(),
            "Share of shots: 3s": (df["VALUE"] == 3).mean(),
            "Makes that were assisted": made["ASSISTER"].notna().mean() if len(made) else float("nan"),
        }

    da, db = shots[shots["PLAYER_NAME"] == pa], shots[shots["PLAYER_NAME"] == pb]
    comp = pd.DataFrame({pa: profile_row(da), pb: profile_row(db)})
    fmt_rows = {r: "{:.0f}" if r == "Shots" else ("{:.2f}" if r == "Pts per shot" else "{:.1%}") for r in comp.index}
    shown = comp.copy().astype(object)
    for r in comp.index:
        for col in comp.columns:
            v = comp.loc[r, col]
            shown.loc[r, col] = "-" if pd.isna(v) else fmt_rows[r].format(v)
    st.table(shown)

    s1, s2 = st.columns(2)
    for col, name, df, key in [(s1, pa, da, "cmp_chart_a"), (s2, pb, db, "cmp_chart_b")]:
        with col:
            st.markdown(f"**{name}**: {df['SHOT_MADE_FLAG'].sum()}/{len(df)}")
            st.plotly_chart(shot_chart(df, 480), width="stretch", key=key)

    st.markdown("**Zone by zone**")
    za = da.groupby("SHOT_ZONE_BASIC")["SHOT_MADE_FLAG"].agg(["size", "mean"])
    zb = db.groupby("SHOT_ZONE_BASIC")["SHOT_MADE_FLAG"].agg(["size", "mean"])
    zz = pd.DataFrame({f"{pa} att": za["size"], f"{pa} FG%": za["mean"], f"{pb} att": zb["size"], f"{pb} FG%": zb["mean"]})
    st.dataframe(zz.style.format({f"{pa} FG%": "{:.1%}", f"{pb} FG%": "{:.1%}", f"{pa} att": "{:.0f}", f"{pb} att": "{:.0f}"},
                                 na_rep="-"), width="stretch")

    pt = D["play_types"]
    if not pt.empty and not CLUTCH:
        ppl = pt[(pt["LEVEL"] == "player") & (pt["PLAYER_NAME"].isin([pa, pb]))].copy()
        if not ppl.empty:
            ppl["PLAY"] = play_name(ppl["PLAY_TYPE"])
            st.markdown("**How they get their points** (season play types: bar = possessions, label = points per possession)")
            fig = go.Figure()
            for name, color in [(pa, GREEN), (pb, "#264653")]:
                part = ppl[ppl["PLAYER_NAME"] == name]
                fig.add_trace(go.Bar(x=part["PLAY"], y=part["POSS"], name=name, marker_color=color,
                                     text=part["PPP"].map("{:.2f}".format), textposition="outside"))
            fig.update_layout(barmode="group", height=380, margin=dict(t=20), yaxis_title="Possessions",
                              legend=dict(orientation="h", y=1.1))
            st.plotly_chart(fig, width="stretch", key="cmp_pt")

# ---------- Scouting ----------
with tab_scout:
    ag = D["all_games"].copy()

    @st.cache_data
    def team_ratings(ag):
        """Offensive / defensive / net rating for every team from box scores."""
        ag = ag.copy()
        ag["POSS"] = ag["FGA"] - ag["OREB"] + ag["TOV"] + 0.44 * ag["FTA"]
        opp = ag[["GAME_ID", "TEAM_ID", "PTS", "POSS"]].rename(
            columns={"TEAM_ID": "OPP_ID", "PTS": "OPP_PTS", "POSS": "OPP_POSS"})
        m = ag.merge(opp, on="GAME_ID")
        m = m[m["TEAM_ID"] != m["OPP_ID"]]
        t = m.groupby("TEAM_ABBREVIATION").agg(
            TEAM=("TEAM_NAME", "first"), GP=("GAME_ID", "nunique"), W=("WL", lambda s: (s == "W").sum()),
            PTS=("PTS", "sum"), OPP_PTS=("OPP_PTS", "sum"), POSS=("POSS", "sum"), OPP_POSS=("OPP_POSS", "sum"),
        )
        t["ORTG"] = t["PTS"] / t["POSS"] * 100
        t["DRTG"] = t["OPP_PTS"] / t["OPP_POSS"] * 100
        t["NET"] = t["ORTG"] - t["DRTG"]
        t["PACE"] = (t["POSS"] + t["OPP_POSS"]) / 2 / t["GP"]
        for col, asc in [("ORTG", False), ("DRTG", True), ("NET", False), ("PACE", False)]:
            t[col + "_RANK"] = t[col].rank(ascending=asc).astype(int)
        return t

    ratings = team_ratings(ag)
    opps = [t for t in ratings.sort_values("NET", ascending=False).index if t != TEAM]
    opp = st.selectbox("Scout an opponent", opps, format_func=lambda t: f"{t}: {ratings.loc[t, 'TEAM']}", key="scout_opp")
    r, b = ratings.loc[opp], ratings.loc[TEAM]

    st.header(f"Scouting report: {r['TEAM']}")
    m = st.columns(5)
    m[0].metric("Record", f"{r['W']}-{r['GP'] - r['W']}")
    m[1].metric(f"Offense (#{r['ORTG_RANK']} in NBA)", f"{r['ORTG']:.1f}", help="Points scored per 100 possessions")
    m[2].metric(f"Defense (#{r['DRTG_RANK']} in NBA)", f"{r['DRTG']:.1f}", help="Points allowed per 100 possessions")
    m[3].metric(f"Net rating (#{r['NET_RANK']})", f"{r['NET']:+.1f}")
    m[4].metric(f"Pace (#{r['PACE_RANK']} fastest)", f"{r['PACE']:.1f}", help="Possessions per game")
    st.caption(f"Boston for comparison: offense {b['ORTG']:.1f} (#{b['ORTG_RANK']}), defense {b['DRTG']:.1f} "
               f"(#{b['DRTG_RANK']}), net {b['NET']:+.1f} (#{b['NET_RANK']}), pace {b['PACE']:.1f}.")

    h2h = games[games["OPP"] == opp]
    if len(h2h):
        st.markdown("**Already played this season:** " + ", ".join(
            f"{pd.to_datetime(row.GAME_DATE):%b %d} {row.WL} {row.PTS}-{int(row.PTS - row.PLUS_MINUS)}" for row in h2h.itertuples()))

    # ---- keys to the game, written from the play type data ----
    pt = D["play_types"]
    if not pt.empty:
        tp = pt[pt["LEVEL"] == "team"].copy()
        tp["PLAY"] = play_name(tp["PLAY_TYPE"])
        grp = tp["TYPE_GROUPING"].str.lower()
        off_, def_ = tp[grp == "offensive"], tp[grp == "defensive"]

        def side(df, team):
            return df[df["TEAM_ABBREVIATION"] == team].set_index("PLAY")[["POSS_PCT", "PPP"]]

        bo, od = side(off_, TEAM), side(def_, opp)
        oo, bd = side(off_, opp), side(def_, TEAM)
        attack = pd.DataFrame({"freq": bo["POSS_PCT"], "edge": bo["PPP"] - od["PPP"]}).dropna()
        attack["score"] = attack["freq"] * attack["edge"]
        threat = pd.DataFrame({"freq": oo["POSS_PCT"], "edge": oo["PPP"] - bd["PPP"]}).dropna()
        threat["score"] = threat["freq"] * threat["edge"]

        st.subheader("Keys to the game")
        k1, k2 = st.columns(2)
        with k1:
            st.markdown("**🟢 Where Boston should attack**")
            for play, row in attack.sort_values("score", ascending=False).head(3).iterrows():
                st.markdown(f"- **{play}**: Boston scores {bo.loc[play, 'PPP']:.2f} per possession "
                            f"({row['freq']:.0%} of their offense), {opp} allows {od.loc[play, 'PPP']:.2f}.")
        with k2:
            st.markdown(f"**🔴 What {opp} will try to do**")
            for play, row in oo.sort_values("POSS_PCT", ascending=False).head(3).iterrows():
                st.markdown(f"- **{play}**: {row['POSS_PCT']:.0%} of their offense at {row['PPP']:.2f} per possession. "
                            f"Boston allows {bd.loc[play, 'PPP']:.2f} on it." if play in bd.index else f"- **{play}**")
        worst = threat.sort_values("score", ascending=False).head(1)
        if len(worst) and worst["edge"].iloc[0] > 0:
            p = worst.index[0]
            st.warning(f"⚠️ Biggest danger: **{p}**. {opp} is better at it ({oo.loc[p, 'PPP']:.2f}) than Boston "
                       f"usually allows ({bd.loc[p, 'PPP']:.2f}), and they run it {oo.loc[p, 'POSS_PCT']:.0%} of the time.")

    # ---- their shooting ----
    st.subheader(f"How {opp} shoots")
    their = D["all_shots"][D["all_shots"]["TEAM_ABBREVIATION"] == opp] if "TEAM_ABBREVIATION" in D["all_shots"] else pd.DataFrame()
    if their.empty and "TEAM_NAME" in D["all_shots"]:
        their = D["all_shots"][D["all_shots"]["TEAM_NAME"] == r["TEAM"]]
    if their.empty:
        st.info("No shots for this team yet. Run `python update.py` to pull all 30 teams.")
    else:
        left, right = st.columns([3, 2])
        with left:
            st.plotly_chart(shot_chart(their.assign(ASSISTER="-"), 540), width="stretch", key="scout_chart")
        with right:
            st.markdown("**By zone vs. the league**")
            st.dataframe(zone_table(their, league), width="stretch")
        st.markdown("**Who takes their shots**")
        top = their.groupby("PLAYER_NAME").agg(
            Shots=("SHOT_MADE_FLAG", "size"), FG=("SHOT_MADE_FLAG", "mean"),
            Threes=("VALUE", lambda v: (v == 3).sum()),
            ThreePct=("SHOT_MADE_FLAG", lambda m: m[their.loc[m.index, "VALUE"] == 3].mean()),
            Rim=("SHOT_ZONE_BASIC", lambda z: (z == "Restricted Area").mean()),
        ).sort_values("Shots", ascending=False).head(8)
        st.dataframe(top.rename(columns={"FG": "FG%", "ThreePct": "3P%", "Threes": "3PA", "Rim": "Share at rim"})
                     .style.format({"FG%": "{:.1%}", "3P%": "{:.1%}", "Share at rim": "{:.0%}"}), width="stretch")

    with st.expander("League table (every team's ratings)"):
        st.dataframe(ratings.sort_values("NET", ascending=False)[["TEAM", "GP", "W", "ORTG", "DRTG", "NET", "PACE"]]
                     .style.format({"ORTG": "{:.1f}", "DRTG": "{:.1f}", "NET": "{:+.1f}", "PACE": "{:.1f}"}),
                     width="stretch")
