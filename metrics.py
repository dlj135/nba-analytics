"""
metrics.py - turns play-by-play + lineups into analyst numbers.

    game_flow(pbp, team_tricode)       score margin over time, every game
    lineup_stats(pbp, lineups, team)   points, possessions, and net rating per 5-man unit
    play_context(pbp, team)            score + clock situation for every play (clutch or not)

Clutch (the NBA's definition): last 5 minutes of the 4th quarter or overtime,
with the score within 5 points.

How possessions are counted (the standard estimate analysts use):
    possessions = FGA - offensive rebounds + turnovers + 0.44 x FTA
(0.44 because not every free throw ends a possession: and-ones, 3-shot fouls, techs.)

Net rating = (points scored - points allowed) per 100 possessions.
+5 is very good, +10 is elite, negative means the other team wins those minutes.
"""

import numpy as np
import pandas as pd


def _game_seconds(pbp):
    """Seconds since tip-off for every play. Quarters are 12 min, overtimes 5."""
    clock = pbp["clock"].str.extract(r"PT(\d+)M([\d.]+)S").astype(float)
    left_in_period = clock[0] * 60 + clock[1]
    period = pbp["period"]
    start = np.where(period <= 4, (period - 1) * 720, 4 * 720 + (period - 5) * 300)
    length = np.where(period <= 4, 720, 300)
    return start + (length - left_in_period)


def _with_scores(pbp, team):
    """Add running team / opponent scores and who-is-who columns to play-by-play."""
    df = pbp.sort_values(["gameId", "actionId"]).copy()
    df["T"] = _game_seconds(df)

    # Is our team home or away in this game? location 'h' / 'v' on our own plays tells us.
    side = df[df["teamTricode"] == team].groupby("gameId")["location"].agg(lambda s: s.mode().iloc[0])
    df["WE_ARE_HOME"] = df["gameId"].map(side) == "h"

    for col in ["scoreHome", "scoreAway"]:
        df[col] = pd.to_numeric(df[col].replace("", np.nan), errors="coerce")
        df[col] = df.groupby("gameId")[col].ffill().fillna(0)
    df["US"] = np.where(df["WE_ARE_HOME"], df["scoreHome"], df["scoreAway"])
    df["THEM"] = np.where(df["WE_ARE_HOME"], df["scoreAway"], df["scoreHome"])
    # score BEFORE this play happened (what the players were facing)
    df["MARGIN_BEFORE"] = df.groupby("gameId")["US"].shift(1).fillna(0) - df.groupby("gameId")["THEM"].shift(1).fillna(
        0
    )
    secs_left = df["clock"].str.extract(r"PT(\d+)M([\d.]+)S").astype(float)
    df["SECS_LEFT"] = secs_left[0] * 60 + secs_left[1]
    df["CLUTCH"] = (df["period"] >= 4) & (df["SECS_LEFT"] <= 300) & (df["MARGIN_BEFORE"].abs() <= 5)
    df["OPP"] = df["gameId"].map(
        df[(df["teamTricode"] != team) & (df["teamTricode"] != "")]
        .groupby("gameId")["teamTricode"]
        .agg(lambda s: s.mode().iloc[0])
    )
    return df


def game_flow(pbp, team):
    """One row per scoring change: game, seconds since tip, our score, their score, margin."""
    df = _with_scores(pbp, team)
    flow = df[["gameId", "OPP", "T", "period", "US", "THEM"]].copy()
    flow["MARGIN"] = flow["US"] - flow["THEM"]
    return flow.drop_duplicates(["gameId", "US", "THEM"])


def play_context(pbp, team):
    """gameId, actionId, margin before the play, seconds left in the period, clutch yes/no."""
    df = _with_scores(pbp, team)
    return df[["gameId", "actionId", "MARGIN_BEFORE", "SECS_LEFT", "CLUTCH"]]


def _possessions(pbp, lineups, team):
    """Per-play frame with points, seconds and possessions for both sides, plus who was on the floor."""
    df = _with_scores(pbp, team).merge(
        lineups[["gameId", "actionId", "LINEUP", "LINEUP_IDS"]], on=["gameId", "actionId"], how="left"
    )
    ours = df["teamTricode"] == team
    theirs = (df["teamTricode"] != team) & (df["teamTricode"] != "")

    # points scored on each play (change in score)
    df["PTS_US"] = df.groupby("gameId")["US"].diff().fillna(df["US"]).clip(lower=0)
    df["PTS_THEM"] = df.groupby("gameId")["THEM"].diff().fillna(df["THEM"]).clip(lower=0)

    # time each lineup spent on the floor = gap until the next play
    df["SECS"] = (df.groupby("gameId")["T"].shift(-1) - df["T"]).clip(lower=0).fillna(0)

    # possession pieces
    is_fga = df["isFieldGoal"] == 1
    is_fta = df["actionType"] == "Free Throw"
    is_tov = df["actionType"] == "Turnover"
    is_reb = df["actionType"] == "Rebound"
    is_miss = (df["actionType"] == "Missed Shot") | (is_fta & df["description"].str.startswith("MISS"))
    # offensive rebound = same team that just missed gets the board
    last_miss_team = df["teamTricode"].where(is_miss).groupby(df["gameId"]).ffill()
    is_oreb = is_reb & (df["teamTricode"] == last_miss_team)

    df["POSS_US"] = (ours & is_fga) * 1.0 - (ours & is_oreb) + (ours & is_tov) + 0.44 * (ours & is_fta)
    df["POSS_THEM"] = (theirs & is_fga) * 1.0 - (theirs & is_oreb) + (theirs & is_tov) + 0.44 * (theirs & is_fta)
    return df


def _summarize(df, by):
    out = df.groupby(by).agg(
        MIN=("SECS", lambda s: s.sum() / 60),
        PTS_FOR=("PTS_US", "sum"),
        PTS_AGAINST=("PTS_THEM", "sum"),
        POSS_FOR=("POSS_US", "sum"),
        POSS_AGAINST=("POSS_THEM", "sum"),
        GAMES=("gameId", "nunique"),
    )
    out["POSS"] = (out["POSS_FOR"] + out["POSS_AGAINST"]) / 2
    out["PLUS_MINUS"] = out["PTS_FOR"] - out["PTS_AGAINST"]
    out["OFF_RTG"] = out["PTS_FOR"] / out["POSS_FOR"].replace(0, np.nan) * 100
    out["DEF_RTG"] = out["PTS_AGAINST"] / out["POSS_AGAINST"].replace(0, np.nan) * 100
    out["NET_RTG"] = out["OFF_RTG"] - out["DEF_RTG"]
    return out.drop(columns=["POSS_FOR", "POSS_AGAINST"]).reset_index()


def lineup_stats(pbp, lineups, team, clutch_only=False):
    """
    Net rating for every lineup our team used.
    clutch_only=True counts only clutch minutes (time is still measured correctly,
    because the math runs on the full game first and filters at the end).
    """
    df = _possessions(pbp, lineups, team)
    if clutch_only:
        df = df[df["CLUTCH"]]
    return _summarize(df, "LINEUP")


def on_off(pbp, lineups, team, player_id, clutch_only=False):
    """Team ratings with one player on the floor vs. off it."""
    df = _possessions(pbp, lineups, team)
    if clutch_only:
        df = df[df["CLUTCH"]]
    df["ON"] = df["LINEUP_IDS"].apply(lambda ids: isinstance(ids, tuple) and player_id in ids)
    out = _summarize(df, "ON")
    out["ON"] = out["ON"].map({True: "On the floor", False: "Off the floor"})
    return out.set_index("ON")


def lineup_stats_by_game(pbp, lineups, team, game_id):
    """Same as lineup_stats, for one game."""
    one = pbp[pbp["gameId"] == game_id]
    return lineup_stats(one, lineups[lineups["gameId"] == game_id], team)


def on_off_all(pbp, lineups, team):
    """
    On/off for every player at once: team net rating with him on the floor vs. on the bench.
    Same math as on_off(), done in one pass. Returns one row per player id.
    """
    df = _possessions(pbp, lineups, team)
    cols = ["SECS", "PTS_US", "PTS_THEM", "POSS_US", "POSS_THEM"]
    total = df[cols].sum()
    ex = df[df["LINEUP_IDS"].apply(lambda x: isinstance(x, tuple))].explode("LINEUP_IDS")
    on = ex.groupby("LINEUP_IDS")[cols].sum()
    off = total - on

    def net(t):
        return (t["PTS_US"] / t["POSS_US"].replace(0, np.nan) - t["PTS_THEM"] / t["POSS_THEM"].replace(0, np.nan)) * 100

    out = pd.DataFrame({"MIN_ON": on["SECS"] / 60, "MIN_OFF": off["SECS"] / 60, "NET_ON": net(on), "NET_OFF": net(off)})
    out["SWING"] = out["NET_ON"] - out["NET_OFF"]
    out.index.name = "PLAYER_ID"
    return out.reset_index()


# ---------------------------------------------------------------------------
# Whole-season team numbers, from the box scores (all_games: one row per team per game)
# ---------------------------------------------------------------------------

FACTORS = ["Shooting (eFG%)", "Turnovers (per 100 poss.)", "Offensive rebound %", "Free throws (FTM per FGA)"]
PYTHAG = 13  # how strongly points turn into wins: the best fit on 2024-25 and 2025-26 (off by about 3 wins)


def season_factors(all_games):
    """
    Dean Oliver's Four Factors for the season. Returns (own, allowed): one row per team, one
    column per factor. "allowed" is what opponents did against them.
    """
    cols = ["FGM", "FG3M", "FGA", "FTM", "FTA", "OREB", "DREB", "TOV"]
    both = _with_opponent(all_games, cols)
    tot = both.groupby("TEAM_ABBREVIATION")[cols + [f"OPP_{c}" for c in cols]].sum().astype(float)

    def factors(us, them):
        poss = tot[f"{us}FGA"] - tot[f"{us}OREB"] + tot[f"{us}TOV"] + 0.44 * tot[f"{us}FTA"]
        values = [
            (tot[f"{us}FGM"] + 0.5 * tot[f"{us}FG3M"]) / tot[f"{us}FGA"],
            tot[f"{us}TOV"] / poss * 100,
            tot[f"{us}OREB"] / (tot[f"{us}OREB"] + tot[f"{them}DREB"]),
            tot[f"{us}FTM"] / tot[f"{us}FGA"],
        ]
        return pd.DataFrame(dict(zip(FACTORS, values)))

    return factors("", "OPP_"), factors("OPP_", "")


def player_ranks(player_games):
    """
    Where every player ranks in the league, 1 = highest. One row per player who qualifies, empty
    where he hasn't shot enough.

    To be ranked he has to have played 70% of his team's games, the NBA's own rule. Shooting numbers also need
    5 shots a game (2 threes a game for 3P%), so two lucky makes can't lead the league.
    """
    cols = ["MIN", "PTS", "REB", "AST", "STL", "BLK", "FGM", "FGA", "FG3M", "FG3A", "FTA"]
    tot = player_games.groupby("PLAYER_ID")[cols].sum().astype(float)
    games = player_games.groupby("PLAYER_ID")["GAME_ID"].nunique()
    team = player_games.sort_values("GAME_DATE").groupby("PLAYER_ID")["TEAM_ID"].last()
    team_games = team.map(player_games.groupby("TEAM_ID")["GAME_ID"].nunique())
    shoots, shoots3 = tot["FGA"] / games >= 5, tot["FG3A"] / games >= 2
    values = pd.DataFrame({c: tot[c] / games for c in ["MIN", "PTS", "REB", "AST"]})
    values["STOCKS"] = (tot["STL"] + tot["BLK"]) / games
    values["TS"] = (tot["PTS"] / (2 * (tot["FGA"] + 0.44 * tot["FTA"]))).where(shoots)
    values["FG"] = (tot["FGM"] / tot["FGA"]).where(shoots)
    values["EFG"] = ((tot["FGM"] + 0.5 * tot["FG3M"]) / tot["FGA"]).where(shoots)
    values["FG3"] = (tot["FG3M"] / tot["FG3A"]).where(shoots3)
    return values[games >= 0.7 * team_games].rank(ascending=False, method="min")


ALL_TIME = {
    "PTS": "Points",
    "REB": "Rebounds",
    "AST": "Assists",
    "STL": "Steals",
    "BLK": "Blocks",
    "FG3M": "Threes made",
    "GP": "Games",
}


def all_time(careers, this_season, stat):
    """
    The all-time list for one stat, and how each active player is climbing it.

    careers      one row per player, career totals     this_season  player_games of the season being played
    Adds PLACE (ties share one), ACTIVE, PACE (a game, this season), and for active players the next name up:
    NEXT, NEED (to pass him, not tie) and GAMES (how many at this season's pace; empty if he isn't adding any).
    """
    out = careers.dropna(subset=[stat]).sort_values([stat, "PLAYER_NAME"], ascending=[False, True])
    out = out[out[stat] > 0].reset_index(drop=True)
    out["PLACE"] = out[stat].rank(ascending=False, method="min").astype(int)
    games = this_season.groupby("PLAYER_ID")["GAME_ID"].nunique()
    pace = games / games if stat == "GP" else this_season.groupby("PLAYER_ID")[stat].sum() / games
    out["ACTIVE"] = out["PLAYER_ID"].isin(games.index)
    out["PACE"] = out["PLAYER_ID"].map(pace).astype(float)
    higher = out.drop_duplicates(stat, keep="first")  # one name per total, highest first
    above = higher[[stat, "PLAYER_NAME"]].shift(1).set_index(higher[stat])
    out["NEXT"] = out[stat].map(above["PLAYER_NAME"]).where(out["ACTIVE"])
    out["NEED"] = (out[stat].map(above[stat]) - out[stat] + 1).where(out["ACTIVE"])
    out["GAMES"] = np.ceil(out["NEED"] / out["PACE"].where(out["PACE"] > 0))
    return out


def shot_defense(all_games):
    """How opponents shoot against each team: FG% and points per shot, on all shots, 2s and 3s."""
    t = _with_opponent(all_games, ["FGM", "FGA", "FG3M", "FG3A"])
    t = t.groupby("TEAM_ABBREVIATION")[["OPP_FGM", "OPP_FGA", "OPP_FG3M", "OPP_FG3A"]].sum().astype(float)
    two, two_a = t["OPP_FGM"] - t["OPP_FG3M"], t["OPP_FGA"] - t["OPP_FG3A"]
    fg = {"All": t["OPP_FGM"] / t["OPP_FGA"], "2s": two / two_a, "3s": t["OPP_FG3M"] / t["OPP_FG3A"]}
    pps = {"All": (2 * two + 3 * t["OPP_FG3M"]) / t["OPP_FGA"], "2s": 2 * fg["2s"], "3s": 3 * fg["3s"]}
    return pd.DataFrame(fg), pd.DataFrame(pps)


def luck(all_games):
    """
    Record vs. the record their points say they should have. Columns: W, L, XW (expected wins),
    LUCK (wins above expected), CLOSE_W, CLOSE_L (games decided by 5 or less).
    """
    g = all_games[["TEAM_ABBREVIATION", "WL", "PTS", "PLUS_MINUS"]].copy()
    g["OPP_PTS"] = g["PTS"] - g["PLUS_MINUS"]
    g["W"], g["L"] = g["WL"] == "W", g["WL"] == "L"
    close = g["PLUS_MINUS"].abs() <= 5
    g["CLOSE_W"], g["CLOSE_L"] = g["W"] & close, g["L"] & close
    t = g.groupby("TEAM_ABBREVIATION")[["W", "L", "PTS", "OPP_PTS", "CLOSE_W", "CLOSE_L"]].sum()
    share = 1 / (1 + (t["OPP_PTS"] / t["PTS"]).astype(float) ** PYTHAG)
    t["XW"] = share * (t["W"] + t["L"])
    t["LUCK"] = t["W"] - t["XW"]
    return t


def _with_opponent(all_games, cols):
    """Put each team's opponent's numbers (OPP_...) on the same row."""
    g = all_games[["GAME_ID", "TEAM_ABBREVIATION", *cols]]
    opp = g.rename(columns={c: f"OPP_{c}" for c in cols} | {"TEAM_ABBREVIATION": "OPP_TEAM"})
    both = g.merge(opp, on="GAME_ID")
    return both[both["TEAM_ABBREVIATION"] != both["OPP_TEAM"]]
