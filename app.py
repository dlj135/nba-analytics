"""
app.py - the Celtics Lab dashboard.

Point-and-click version of the notebooks. No cells, no code: pick filters,
everything updates.

Run it:   streamlit run app.py
Stop it:  Ctrl+C in Terminal
"""
import sqlite3
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from lineups import build_lineups

PROJECT_DIR = Path(__file__).parent
DB_PATH = PROJECT_DIR / "data" / "nba.db"
TEAM = "BOS"
TEAM_ID = 1610612738

st.set_page_config(page_title="Celtics Lab", page_icon="🍀", layout="wide")


# ---------------------------------------------------------------------------
# Loading data (cached, so it only reads the database once per refresh)
# ---------------------------------------------------------------------------

@st.cache_data
def load_data():
    conn = sqlite3.connect(DB_PATH)
    games = pd.read_sql(
        f"SELECT * FROM team_games WHERE TEAM_ABBREVIATION = '{TEAM}' ORDER BY GAME_DATE", conn
    )
    shots = pd.read_sql("SELECT * FROM shots", conn)
    pbp = pd.read_sql("SELECT * FROM play_by_play", conn)
    log = pd.read_sql("SELECT * FROM update_log ORDER BY ran_at DESC", conn)
    conn.close()

    # home or road: "BOS vs. X" = home, "BOS @ X" = road
    games["HOME"] = games["MATCHUP"].str.contains("vs.")
    games["OPP"] = games["MATCHUP"].str[-3:]

    # attach the five Celtics on the floor to every shot (same trick as lineups.ipynb)
    lineups = build_lineups(pbp, TEAM_ID)
    fg = pbp[pbp["isFieldGoal"] == 1].copy()
    clock = fg["clock"].str.extract(r"PT(\d+)M(\d+)")
    fg["MIN_LEFT"] = clock[0].astype(int)
    fg["SEC_LEFT"] = clock[1].astype(int)
    shots = (
        shots.merge(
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
    shots["VALUE"] = shots["SHOT_TYPE"].str[0].astype(int)  # "3PT Field Goal" -> 3
    shots["HOME"] = shots["HTM"] == TEAM
    shots["DATE"] = pd.to_datetime(shots["GAME_DATE"], format="%Y%m%d")
    return games, shots, log


def refresh_data():
    """Run the collector, then reload everything."""
    import update
    update.main()
    st.cache_data.clear()


# ---------------------------------------------------------------------------
# Court drawing (Plotly version of court.py, so charts are hoverable)
# ---------------------------------------------------------------------------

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


def _arc(cx, cy, r, start_deg, end_deg, steps=60):
    import math
    pts = []
    for i in range(steps + 1):
        a = math.radians(start_deg + (end_deg - start_deg) * i / steps)
        pts.append(f"{cx + r * math.cos(a):.1f},{cy + r * math.sin(a):.1f}")
    return "M " + " L ".join(pts)


def shot_chart(df, height=620):
    fig = court_figure(height)
    for made, name, color, symbol in [(0, "Miss", "#d1495b", "x"), (1, "Make", "#2a9d8f", "circle")]:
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


def zone_table(df):
    z = df.groupby("SHOT_ZONE_BASIC").agg(
        att=("SHOT_MADE_FLAG", "size"),
        made=("SHOT_MADE_FLAG", "sum"),
        value=("VALUE", "first"),
    )
    z["FG%"] = z["made"] / z["att"]
    z["Pts/shot"] = z["FG%"] * z["value"]
    z["Share"] = z["att"] / z["att"].sum()
    return (
        z.drop(columns="value").sort_values("att", ascending=False)
        .style.format({"FG%": "{:.1%}", "Pts/shot": "{:.2f}", "Share": "{:.1%}"})
        .background_gradient(subset=["Pts/shot"], cmap="RdYlGn", vmin=0.7, vmax=1.4)
    )


# ---------------------------------------------------------------------------
# The app
# ---------------------------------------------------------------------------

if not DB_PATH.exists():
    st.error("No database yet. Run `python update.py` in Terminal first.")
    st.stop()

games, shots, log = load_data()
players = shots["PLAYER_NAME"].value_counts().index.tolist()
name_to_id = shots.drop_duplicates("PLAYER_NAME").set_index("PLAYER_NAME")["PLAYER_ID"].to_dict()

with st.sidebar:
    st.title("🍀 Celtics Lab")
    wins = (games["WL"] == "W").sum()
    st.metric("Record", f"{wins}-{len(games) - wins}")
    last_run = log["ran_at"].iloc[0] if len(log) else "never"
    st.caption(f"Data last updated: {last_run}")
    if st.button("🔄 Pull latest games", width="stretch"):
        with st.spinner("Talking to NBA.com... (about a minute)"):
            refresh_data()
        st.rerun()

tab_overview, tab_shots, tab_lineups, tab_players = st.tabs(
    ["📊 Season", "🎯 Shot Chart", "👥 Lineups", "🧑 Players"]
)

# ---------- Season ----------
with tab_overview:
    c1, c2, c3, c4 = st.columns(4)
    home, road = games[games["HOME"]], games[~games["HOME"]]
    c1.metric("Home", f"{(home['WL'] == 'W').sum()}-{(home['WL'] == 'L').sum()}", f"{home['PLUS_MINUS'].mean():+.1f} per game")
    c2.metric("Road", f"{(road['WL'] == 'W').sum()}-{(road['WL'] == 'L').sum()}", f"{road['PLUS_MINUS'].mean():+.1f} per game")
    c3.metric("Points per game", f"{games['PTS'].mean():.1f}")
    c4.metric("3PT%", f"{games['FG3M'].sum() / games['FG3A'].sum():.1%}")

    st.subheader("Every game, by point margin")
    margin = go.Figure(go.Bar(
        x=games["GAME_DATE"], y=games["PLUS_MINUS"],
        marker_color=["#2a9d8f" if v > 0 else "#d1495b" for v in games["PLUS_MINUS"]],
        customdata=games[["MATCHUP", "PTS"]],
        hovertemplate="%{x}<br>%{customdata[0]}<br>%{customdata[1]} pts, %{y:+} margin<extra></extra>",
    ))
    margin.add_trace(go.Scatter(
        x=games["GAME_DATE"], y=games["PLUS_MINUS"].rolling(5, min_periods=1).mean(),
        mode="lines", name="5-game average", line=dict(color="#222", width=2),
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
            st.markdown("**By zone**: points per shot = FG% x shot value. Green is good.")
            st.dataframe(zone_table(df), width="stretch")
            if df["ASSISTER"].notna().any():
                st.markdown("**Who set up the makes**")
                st.dataframe(
                    df["ASSISTER"].value_counts().rename("assists").head(8),
                    width="stretch",
                )

# ---------- Lineups ----------
with tab_lineups:
    st.markdown(
        "Pick who must be **on** the floor and who must be **off**. "
        "Every shot taken under those conditions shows up below."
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
            st.dataframe(zone_table(sel), width="stretch")
            st.markdown("**Most-used lineups in this selection**")
            st.dataframe(
                sel.groupby("LINEUP").agg(shots=("SHOT_MADE_FLAG", "size"), fg_pct=("SHOT_MADE_FLAG", "mean"))
                .sort_values("shots", ascending=False).head(8)
                .style.format({"fg_pct": "{:.1%}"}),
                width="stretch",
            )
        if len(sel) < 100:
            st.caption("Under 100 shots: small sample, don't read too much into it (rule #5).")

# ---------- Players ----------
with tab_players:
    st.markdown("Every Celtic's shooting profile. Click a column header to sort.")
    rows = []
    for name, g in shots.groupby("PLAYER_NAME"):
        threes = g[g["VALUE"] == 3]
        corner = g[g["SHOT_ZONE_BASIC"].str.contains("Corner")]
        rim = g[g["SHOT_ZONE_BASIC"] == "Restricted Area"]
        rows.append({
            "Player": name,
            "Shots": len(g),
            "FG%": g["SHOT_MADE_FLAG"].mean(),
            "3PA": len(threes),
            "3P%": threes["SHOT_MADE_FLAG"].mean() if len(threes) else None,
            "Corner 3%": corner["SHOT_MADE_FLAG"].mean() if len(corner) else None,
            "Rim FG%": rim["SHOT_MADE_FLAG"].mean() if len(rim) else None,
            "% of shots that are 3s": len(threes) / len(g),
            "Pts/shot": (g["SHOT_MADE_FLAG"] * g["VALUE"]).mean(),
        })
    table = pd.DataFrame(rows).sort_values("Shots", ascending=False)
    pct_cols = ["FG%", "3P%", "Corner 3%", "Rim FG%", "% of shots that are 3s"]
    st.dataframe(
        table.style.format({c: "{:.1%}" for c in pct_cols} | {"Pts/shot": "{:.2f}"}, na_rep="-"),
        hide_index=True, width="stretch", height=560,
    )
