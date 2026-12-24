"""
projections.py - player stat projections for upcoming games (points, rebounds, assists, threes).

For each player and game it estimates:
    minutes  x  production per minute  x  opponent  x  pace  x  home/away
and a spread around that number, so it can answer "what's the chance he scores 25+?"

The pieces, all using only games played BEFORE the one being projected:
  minutes      60% last 5 games, 40% season average. If teammates are ruled out on the
               injury report, their minutes are handed to the rest of the rotation
               (at most +4 per player, never past 38).
  per minute   70% season rate, 30% last 10 games (hot streaks count, but not too much)
  opponent     how much of that stat the opponent allows vs. league average (softened)
  pace         both teams' possessions per game vs. league average
  home/away    a small bump at home
  spread       how far real games land from projections, learned from the backtest:
               spread = c x sqrt(projection), one c per stat

Run it:   python projections.py
          Walk-forward test over every game in the database: how close the projections
          land, compared with simply using the season average, and whether "60% chance
          of the over" actually happens about 60% of the time.

Model estimates, not guarantees. Books have injury news, lineups and sharp money that
this doesn't.
"""

import math
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_DIR = Path(__file__).parent
DB_PATH = PROJECT_DIR / "data" / "nba.db"
STATS = {"PTS": "Points", "REB": "Rebounds", "AST": "Assists", "FG3M": "Threes"}
MAX_MIN_BOOST, MAX_MIN = 4.0, 38.0  # limits on extra minutes when teammates are out
MODEL_VERSION = "props-v4"  # bump when the method changes, so saved projections can be graded by version
# Props learn from the last 3 seasons only (#157): with 6, minutes got a hair better but points, assists and threes
# worse on the same 2025-26 games (older seasons, different game). Picks use every season.
PROPS_SEASONS = 3
BREAK_EVEN = 110 / 210  # share of over/under picks that must be right at standard -110 prices


def recent_seasons(df, n=PROPS_SEASONS):
    """Only the last n seasons of a player_games or team_games table."""
    keep = sorted(df["SEASON_ID"].unique())[-n:]
    return df[df["SEASON_ID"].isin(keep)]


MIN_ABSORB = 0.42  # share of missing minutes the regular rotation picks up (learned: fit_absorb)
DEFAULT_SPREAD = {"PTS": 1.35, "REB": 0.95, "AST": 0.95, "FG3M": 0.95}  # until a backtest sets them


# ---------- context: opponent defense and pace ----------


def team_context(team_games):
    """For every team-game: what that team ALLOWED and its pace, going into the game."""
    tg = team_games.copy()
    tg["DATE"] = pd.to_datetime(tg["GAME_DATE"])
    tg["POSS"] = tg["FGA"] - tg["OREB"] + tg["TOV"] + 0.44 * tg["FTA"]
    opp = tg[["GAME_ID", "TEAM_ID"] + list(STATS)].rename(
        columns={"TEAM_ID": "OPP_ID", **{s: f"OPP_{s}" for s in STATS}}
    )
    m = tg.merge(opp, on="GAME_ID")
    m = m[m["TEAM_ID"] != m["OPP_ID"]].sort_values("DATE")
    g = m.groupby(["SEASON_ID", "TEAM_ID"])
    out = m[["GAME_ID", "SEASON_ID", "TEAM_ID", "TEAM_ABBREVIATION", "DATE"]].copy()
    for s in STATS:  # what this team's opponents did, before this game
        out[f"ALLOW_{s}"] = g[f"OPP_{s}"].transform(lambda x: x.shift(1).expanding().mean())
    out["PACE"] = g["POSS"].transform(lambda x: x.shift(1).expanding().mean())
    # league averages to date (per team-game), same season
    lg = m.groupby("SEASON_ID")
    for s in STATS:
        out[f"LG_{s}"] = lg[s].transform(lambda x: x.shift(1).expanding().mean())
    out["LG_PACE"] = lg["POSS"].transform(lambda x: x.shift(1).expanding().mean())
    return out


def _soft(ratio, strength=0.6):
    """Soften a ratio so one bad defense doesn't double a projection: 1.20 -> ~1.12."""
    return np.power(ratio.fillna(1.0).clip(0.7, 1.4), strength)


# ---------- player history -> projections ----------


def player_features(player_games):
    """Per player-game: minutes and per-minute rates going INTO that game."""
    pg = player_games.copy()
    pg["DATE"] = pd.to_datetime(pg["GAME_DATE"])
    pg["MIN"] = pd.to_numeric(pg["MIN"], errors="coerce").fillna(0)
    pg = pg.sort_values(["PLAYER_ID", "DATE"])
    g = pg.groupby(["PLAYER_ID", "SEASON_ID"])
    min_season = g["MIN"].transform(lambda x: x.shift(1).expanding().mean())
    min_l5 = g["MIN"].transform(lambda x: x.shift(1).rolling(5, min_periods=1).mean())
    pg["PROJ_MIN"] = 0.6 * min_l5 + 0.4 * min_season
    pg["GP_BEFORE"] = g.cumcount()
    cum_min = g["MIN"].transform(lambda x: x.shift(1).cumsum())
    l10_min = g["MIN"].transform(lambda x: x.shift(1).rolling(10, min_periods=1).sum())
    pg["USG"] = pg["FGA"] + 0.44 * pg["FTA"] + pg["TOV"]  # possessions used (shots, trips to the line, turnovers)
    pg["RATE_USG"] = g["USG"].transform(lambda x: x.shift(1).cumsum()) / cum_min.replace(0, np.nan)
    for s in STATS:
        cum = g[s].transform(lambda x: x.shift(1).cumsum())
        l10 = g[s].transform(lambda x: x.shift(1).rolling(10, min_periods=1).sum())
        season_rate = cum / cum_min.replace(0, np.nan)
        l10_rate = l10 / l10_min.replace(0, np.nan)
        pg[f"RATE_{s}"] = 0.7 * season_rate + 0.3 * l10_rate.fillna(season_rate)
        pg[f"AVG_{s}"] = g[s].transform(lambda x: x.shift(1).expanding().mean())  # the naive baseline
        pg[f"L10_{s}"] = g[s].transform(lambda x: x.shift(1).rolling(10, min_periods=3).mean())
    first, last = pg["MATCHUP"].str[:3], pg["MATCHUP"].str[-3:]
    # "BOS vs. NYK" = home, "BOS @ NYK" = away; NBA Cup games sometimes list the team second
    pg["HOME"] = (pg["MATCHUP"].str.contains("vs.") & (first == pg["TEAM_ABBREVIATION"])) | (
        pg["MATCHUP"].str.contains("@") & (last == pg["TEAM_ABBREVIATION"])
    )
    pg["OPP"] = last.where(first == pg["TEAM_ABBREVIATION"], first)
    return pg


def apply_context(df, ctx, opp_col="OPP", team_col="TEAM_ABBREVIATION", game_col="GAME_ID"):
    """Multiply minutes x rate by opponent, pace and home factors."""
    opp_ctx = ctx.rename(columns={"TEAM_ABBREVIATION": opp_col})
    cols = [game_col, opp_col] + [f"ALLOW_{s}" for s in STATS] + ["PACE"] + [f"LG_{s}" for s in STATS] + ["LG_PACE"]
    df = df.merge(opp_ctx[cols].rename(columns={"PACE": "OPP_PACE"}), on=[game_col, opp_col], how="left")
    own = ctx[[game_col, "TEAM_ABBREVIATION", "PACE"]].rename(
        columns={"TEAM_ABBREVIATION": team_col, "PACE": "OWN_PACE"}
    )
    df = df.merge(own, on=[game_col, team_col], how="left")
    pace = _soft(((df["OWN_PACE"] + df["OPP_PACE"]) / 2) / df["LG_PACE"], 1.0)
    home = np.where(df["HOME"], 1.01, 0.99)
    for s in STATS:
        opp = _soft(df[f"ALLOW_{s}"] / df[f"LG_{s}"])
        df[f"PROJ_{s}"] = df["PROJ_MIN"] * df[f"RATE_{s}"] * opp * pace * home
    return df


def prob_over(mean, line, stat, spread=None):
    """
    Chance of going OVER a line (lines end in .5, so no pushes).

    Real stat lines are lopsided: a 20-point scorer has more 30-point nights than
    10-point ones, and his MEDIAN game is under his average. So instead of a bell curve,
    this uses the actual shape of past misses: z = (actual - projection) / sqrt(projection),
    stored as percentiles per stat. Without a fitted shape it falls back to a bell curve.
    """
    mean = np.maximum(np.asarray(mean, dtype=float), 0.3)
    z_line = (np.asarray(line, dtype=float) - mean) / np.sqrt(mean)
    q = (spread or {}).get(stat)
    if q is None:
        c = DEFAULT_SPREAD[stat]
        return 0.5 * (1 - np.vectorize(math.erf)(z_line / c / math.sqrt(2)))
    return 1 - np.interp(z_line, q, np.linspace(0, 1, len(q)))


# ---------- the honest test ----------


def absence_adjust(df, missing, usage_k=None, group=("GAME_ID", "TEAM_ABBREVIATION"), absorb=None):
    """
    Teammates out -> more minutes AND more shots for everyone else.

    minutes  `absorb` (learned from past games, ~40%) of the missing minutes, shared out by
             how much each player already plays (at most +4 each, never past 38). The rest
             goes to deep-bench guys who aren't projected.
    usage    the possessions the missing players would have used (shots, free throws,
             turnovers) become a share of what the healthy rotation uses; each stat's rate
             goes up by usage_k[stat] x that share. usage_k is learned from past games
             (fit_usage), so it's whatever the data says, not a guess.
    """
    df = df.copy()
    group = list(group)
    df = df.merge(missing[["MISSING_MIN", "MISSING_USG"]], left_on=group, right_index=True, how="left")
    df[["MISSING_MIN", "MISSING_USG"]] = df[["MISSING_MIN", "MISSING_USG"]].fillna(0)
    active_min = df.groupby(group)["PROJ_MIN"].transform("sum")
    active_usg = (df["RATE_USG"].fillna(0) * df["PROJ_MIN"]).groupby([df[c] for c in group]).transform("sum")
    absorb = MIN_ABSORB if absorb is None else absorb
    boost = (absorb * df["MISSING_MIN"] * df["PROJ_MIN"] / active_min.replace(0, np.nan)).fillna(0)
    new_min = (df["PROJ_MIN"] + boost.clip(upper=MAX_MIN_BOOST)).clip(upper=np.maximum(df["PROJ_MIN"], MAX_MIN))
    df["MIN_BOOST"] = new_min - df["PROJ_MIN"]
    df["USG_SHARE_OUT"] = (df["MISSING_USG"] / active_usg.replace(0, np.nan)).fillna(0).clip(upper=0.6)
    scale = new_min / df["PROJ_MIN"].replace(0, np.nan)
    for s in STATS:
        if f"PROJ_{s}" in df:
            k = (usage_k or {}).get(s, 0.0)
            df[f"PROJ_{s}"] = df[f"PROJ_{s}"] * scale.fillna(1) * (1 + k * df["USG_SHARE_OUT"])
    df["PROJ_MIN"] = new_min
    return df


def fit_absorb(player_games, team_games, missing, before=None):
    """Share of missing minutes the rotation actually picked up in past games (least squares)."""
    df = apply_context(player_features(player_games), team_context(team_games))
    df = df[df["MIN"] > 0].dropna(subset=["PROJ_MIN"])
    df = df.merge(missing[["MISSING_MIN"]], left_on=["GAME_ID", "TEAM_ABBREVIATION"], right_index=True, how="left")
    df["MISSING_MIN"] = df["MISSING_MIN"].fillna(0)
    x = df["MISSING_MIN"] * df["PROJ_MIN"] / df.groupby(["GAME_ID", "TEAM_ABBREVIATION"])["PROJ_MIN"].transform("sum")
    keep = (df["GP_BEFORE"] >= 5) & (df["PROJ_MIN"] >= 12) & (True if before is None else df["DATE"] < before)
    X = np.c_[np.ones(keep.sum()), x[keep]]
    coef = np.linalg.lstsq(X, (df["MIN"] - df["PROJ_MIN"])[keep], rcond=None)[0]
    return float(np.clip(coef[1], 0, 0.85))


def fit_minutes(base):
    """
    Straight line from projected to real minutes in past games: (intercept, slope). Big projections run
    high (a starter's recent minutes don't include the foul trouble, blowout or injury that's coming), so
    the line pulls them down a little.
    """
    slope, intercept = np.polyfit(base["PROJ_MIN"], base["MIN"], 1)
    return float(intercept), float(slope)


def correct_minutes(df, line):
    """Move projected minutes onto the fit_minutes line; every stat moves by the same share. No line = no change."""
    if not line:
        return df
    df = df.copy()
    new_min = line[0] + line[1] * df["PROJ_MIN"]
    scale = new_min / df["PROJ_MIN"]
    for s in STATS:
        df[f"PROJ_{s}"] = df[f"PROJ_{s}"] * scale
    df["PROJ_MIN"] = new_min
    return df


RETURNS = ("1st back, missed 1-2", "1st back, missed 3+", "2nd back, missed 3+")


def return_labels(played, team_games):
    """
    Which game back from an absence each player-game is (#152): "" or one of RETURNS. `played` = rows where he
    played (PLAYER_ID, SEASON_ID, TEAM_ABBREVIATION, DATE). Missed = his team's games since his previous one.
    """
    games = team_games[["SEASON_ID", "TEAM_ABBREVIATION", "GAME_DATE"]].drop_duplicates()
    games = games.assign(DATE=pd.to_datetime(games["GAME_DATE"])).sort_values("DATE")
    games["K"] = games.groupby(["SEASON_ID", "TEAM_ABBREVIATION"]).cumcount()  # the team's game number
    k = played[["PLAYER_ID", "SEASON_ID", "TEAM_ABBREVIATION", "DATE"]].merge(
        games.drop(columns="GAME_DATE"), on=["SEASON_ID", "TEAM_ABBREVIATION", "DATE"], how="left"
    )
    k.index = played.index
    k = k.sort_values("DATE")
    stint = [k["SEASON_ID"], k["PLAYER_ID"], k["TEAM_ABBREVIATION"]]  # counted per team: a trade starts over
    missed = (k["K"] - k.groupby(stint)["K"].shift() - 1).where(lambda x: x >= 1)
    last_abs = missed.groupby(stint).ffill()
    stretch = missed.notna().groupby(stint).cumsum()
    back = k.groupby([*stint, stretch]).cumcount()  # 0 = first game back
    label = np.select(
        [
            (stretch > 0) & (back == 0) & (last_abs <= 2),
            (stretch > 0) & (back == 0),
            (stretch > 0) & (back == 1) & (last_abs >= 3),
        ],
        RETURNS,
        "",
    )
    return pd.Series(label, index=k.index).reindex(played.index)


def fit_return(bt):
    """Share of projected minutes a returning player loses, per situation, from past games (minutes already corrected):
    total minutes played / total projected - 1. Totals, not an average of ratios, which small projections would swing."""
    out = {}
    for r in RETURNS:
        sub = bt[bt["RETURN"] == r]
        if len(sub) >= 50:
            out[r] = float(sub["MIN"].sum() / sub["PROJ_MIN"].sum() - 1)
    return out


def return_adjust(df, cut):
    """Lower minutes (and every stat by the same share) in the first games back. No cut = no change."""
    if not cut or "RETURN" not in df:
        return df
    df = df.copy()
    scale = 1 + df["RETURN"].map(cut).fillna(0.0)
    for col in ["PROJ_MIN", *(f"PROJ_{s}" for s in STATS)]:
        df[col] = df[col] * scale
    return df


BLOWOUT_FROM = 5  # points of expected margin before starters start losing garbage-time minutes


def set_spread(df, margins):
    """SPREAD = his team's predicted margin (+ = expected to win), from the home margins of the game picks."""
    m = df["GAME_ID"].astype(str).map(margins.rename(index=str)) if margins is not None else np.nan
    return df.assign(SPREAD=np.where(df["HOME"], m, -m))


def blowout_x(df):
    """How much garbage time to expect for each player: points of expected margin beyond BLOWOUT_FROM (either way),
    times how much of a starter he is (0 at 24 projected minutes, 1 at 34+). Bench gains were checked: not steady."""
    starter = ((df["PROJ_MIN"] - 24) / 10).clip(0, 1)
    return (starter * (df["SPREAD"].abs() - BLOWOUT_FROM).clip(lower=0)).fillna(0)


def fit_blowout(bt):
    """Share of minutes lost per point of blowout_x, from past games (least squares on minutes)."""
    x = bt["PROJ_MIN"] * blowout_x(bt)
    return float((x * (bt["MIN"] - bt["PROJ_MIN"])).sum() / max((x * x).sum(), 1e-9))


def blowout_adjust(df, b):
    """Starters' minutes (and every stat by the same share) cut in games expected to be lopsided. No b = no change."""
    if not b or "SPREAD" not in df:
        return df
    df = df.copy()
    scale = 1 + b * blowout_x(df)
    for col in ["PROJ_MIN", *(f"PROJ_{s}" for s in STATS)]:
        df[col] = df[col] * scale
    return df


def fit_usage(bt, base):
    """
    How much each stat rises per share of team usage that's out, from past games:
    least squares on (actual - projection) against projection x share. Clipped to 0-1.5.
    `base` = backtest rows with minutes already adjusted but no usage bump.
    """
    k = {}
    sub = base[base["USG_SHARE_OUT"] > 0]
    for s in STATS:
        x = sub[f"PROJ_{s}"] * sub["USG_SHARE_OUT"]
        k[s] = float(np.clip((x * (sub[s] - sub[f"PROJ_{s}"])).sum() / max((x * x).sum(), 1e-9), 0, 1.5))
    return k


def backtest(
    player_games,
    team_games,
    min_games=5,
    min_proj_min=12,
    usage_k=None,
    absences=True,
    missing=None,
    absorb=None,
    min_line=None,
    return_cut=None,
    margins=None,
    blowout=None,
):
    """
    Every player-game projected using only earlier games. margins: each game's predicted home margin from the
    walk-forward picks (GAME_ID -> points), for the blowout cut. With absences=True, teammates
    who sat that game (availability.py) shift minutes and usage, the way the injury report
    does for upcoming games. usage_k=None means minutes only.
    """
    pg = player_features(player_games)
    ctx = team_context(team_games)
    df = apply_context(pg, ctx)
    df = df[(df["MIN"] > 0)].dropna(subset=["PROJ_MIN"])
    df["RETURN"] = return_labels(df, team_games)
    if absences:
        import availability

        if missing is None:
            missing = availability.team_missing(availability.past_absences(player_games, team_games))
        if len(missing):
            df = absence_adjust(df, missing, usage_k, absorb=absorb)
    df = df[(df["GP_BEFORE"] >= min_games) & (df["PROJ_MIN"] >= min_proj_min)]
    df = return_adjust(correct_minutes(df.dropna(subset=[f"PROJ_{s}" for s in STATS]), min_line), return_cut)
    return blowout_adjust(set_spread(df, margins), blowout)


def fit_spread(bt):
    """The shape of past misses per stat, as 101 percentiles of z = (actual - proj) / sqrt(proj)."""
    out = {}
    for s in STATS:
        z = (bt[s] - bt[f"PROJ_{s}"]) / np.sqrt(bt[f"PROJ_{s}"].clip(lower=0.3))
        out[s] = [float(v) for v in np.quantile(z, np.linspace(0, 1, 101))]
    return out


def fitted_backtest(player_games, team_games, missing):
    """Every past player-game projected the way live props are: each learned step (minutes absorbed, the minutes line,
    the usage bump, the return cut) fitted on all past games, then applied. Returns (rows, the learned settings)."""
    absorb = fit_absorb(player_games, team_games, missing) if len(missing) else MIN_ABSORB
    base = backtest(player_games, team_games, missing=missing, absorb=absorb)
    min_line = fit_minutes(base) if len(base) > 200 else None
    base = correct_minutes(base, min_line)
    usage_k = fit_usage(base, base) if "USG_SHARE_OUT" in base else {}
    bt = backtest(
        player_games, team_games, usage_k=usage_k, missing=missing, absorb=absorb, min_line=min_line
    ).sort_values("DATE")
    return_cut = fit_return(bt)  # each cut is learned on the rows before it's applied, then applied
    bt = return_adjust(bt, return_cut)
    import predict  # the pregame margin each past game was picked with: earlier games only

    bt = set_spread(bt, predict.backtest(team_games, missing=missing)["PRED_MARGIN"])
    blowout = fit_blowout(bt.dropna(subset=["SPREAD"]))
    bt = blowout_adjust(bt, blowout)
    learned = {"usage_k": usage_k, "absorb": absorb, "min_line": min_line, "return_cut": return_cut, "blowout": blowout}
    return bt, learned


def train(player_games, team_games):
    """Fit the miss shapes on every past game and save them for the dashboard."""
    import json

    import availability

    player_games, team_games = recent_seasons(player_games), recent_seasons(team_games)
    missing = availability.team_missing(availability.past_absences(player_games, team_games))
    bt, learned = fitted_backtest(player_games, team_games, missing)
    spread = fit_spread(bt)
    # the honest report card (shape learned on the first half, graded on the second), saved so the
    # app can show it without re-running the whole test every time Props opens
    summary = []
    if len(bt) > 200:
        half = bt["DATE"].iloc[len(bt) // 2]
        summary = summarize(bt[bt["DATE"] >= half], fit_spread(bt[bt["DATE"] < half])).to_dict("records")
    (PROJECT_DIR / "data").mkdir(exist_ok=True)
    (PROJECT_DIR / "data" / "props_model.json").write_text(
        json.dumps(
            {
                "spread": spread,
                **learned,
                "games": len(bt),
                "summary": summary,
                "trained_at": pd.Timestamp.now().isoformat(timespec="seconds"),
            }
        )
    )
    return spread


def load_spread():
    import json

    f = PROJECT_DIR / "data" / "props_model.json"
    return json.loads(f.read_text())["spread"] if f.exists() else None


def load_usage_k():
    import json

    f = PROJECT_DIR / "data" / "props_model.json"
    return json.loads(f.read_text()).get("usage_k", {}) if f.exists() else {}


def load_report():
    """The saved report card: (summary table, player-games tested, when). Empty until update.py has run."""
    import json

    f = PROJECT_DIR / "data" / "props_model.json"
    if not f.exists():
        return pd.DataFrame(), 0, None
    d = json.loads(f.read_text())
    return pd.DataFrame(d.get("summary", [])), d.get("games", 0), d.get("trained_at")


def load_absorb():
    import json

    f = PROJECT_DIR / "data" / "props_model.json"
    return json.loads(f.read_text()).get("absorb", MIN_ABSORB) if f.exists() else MIN_ABSORB


def load_return_cut():
    import json

    f = PROJECT_DIR / "data" / "props_model.json"
    return json.loads(f.read_text()).get("return_cut") if f.exists() else None


def load_blowout():
    import json

    f = PROJECT_DIR / "data" / "props_model.json"
    return json.loads(f.read_text()).get("blowout") if f.exists() else None


def load_min_line():
    import json

    f = PROJECT_DIR / "data" / "props_model.json"
    return json.loads(f.read_text()).get("min_line") if f.exists() else None


def summarize(bt, spread):
    """Projection error vs. the season-average baseline, and calibration of over/under chances."""
    rows = []
    for s, label in STATS.items():
        err = (bt[s] - bt[f"PROJ_{s}"]).abs().mean()
        base = (bt[s] - bt[f"AVG_{s}"]).abs().mean()
        # test lines: each player's last-10 average, rounded to the nearest .5 below
        line = np.floor(bt[f"L10_{s}"].fillna(bt[f"AVG_{s}"])) + 0.5
        p = prob_over(bt[f"PROJ_{s}"].to_numpy(), line.to_numpy(), s, spread)
        hit = (bt[s].to_numpy() > line.to_numpy()).astype(float)
        brier = float(np.mean((p - hit) ** 2))
        lean = np.abs(p - 0.5) >= 0.08  # times the model leaned clearly one way
        lean_right = float(((p[lean] > 0.5) == (hit[lean] == 1)).mean()) if lean.any() else float("nan")
        rows.append(
            {
                "Stat": label,
                "Projections": len(bt),
                "Avg miss": err,
                "Season-avg miss": base,
                "Better by": base - err,
                "Over/under Brier": brier,
                "Clear leans": int(lean.sum()),
                "Leans right": lean_right,
            }
        )
    return pd.DataFrame(rows)


def calibration(bt, spread, stat="PTS"):
    line = np.floor(bt[f"L10_{stat}"].fillna(bt[f"AVG_{stat}"])) + 0.5
    p = prob_over(bt[f"PROJ_{stat}"].to_numpy(), line.to_numpy(), stat, spread)
    hit = (bt[stat].to_numpy() > line.to_numpy()).astype(float)
    bins = pd.cut(p, [0, 0.3, 0.4, 0.45, 0.5, 0.55, 0.6, 0.7, 1], include_lowest=True)
    return (
        pd.DataFrame({"p": p, "hit": hit})
        .groupby(bins, observed=True)
        .agg(n=("hit", "size"), predicted=("p", "mean"), actual=("hit", "mean"))
    )


# ---------- upcoming games ----------


def next_games(schedule, days=2):
    """Games not played yet in the next `days` days: GAME_ID, DATE, HOME_TEAM, AWAY_TEAM."""
    if schedule is None or schedule.empty or "homeTeam_teamTricode" not in schedule:
        return pd.DataFrame(columns=["GAME_ID", "DATE", "HOME_TEAM", "AWAY_TEAM"])
    sch = schedule.copy()
    date_col = "gameDateEst" if "gameDateEst" in sch else "gameDate"
    sch["DATE"] = pd.to_datetime(sch[date_col].astype(str).str[:10], errors="coerce")
    sch = sch[sch["gameId"].astype(str).str.startswith("002") & (sch["gameStatus"].astype(int) == 1)]
    if sch.empty:
        return pd.DataFrame(columns=["GAME_ID", "DATE", "HOME_TEAM", "AWAY_TEAM"])
    first = sch["DATE"].min()
    sch = sch[sch["DATE"] < first + pd.Timedelta(days=days)].sort_values("DATE")
    return sch.rename(
        columns={"gameId": "GAME_ID", "homeTeam_teamTricode": "HOME_TEAM", "awayTeam_teamTricode": "AWAY_TEAM"}
    )[["GAME_ID", "DATE", "HOME_TEAM", "AWAY_TEAM"]]


def upcoming(player_games, team_games, games, injuries=None, recent_days=21, margins=None):
    """
    Projections for every rotation player in upcoming `games` (from next_games()).
    injuries: rows from the newest injury report. Players listed Out or Doubtful are
    dropped; their minutes and usage shift to healthy teammates (absence_adjust).
    margins: predict.upcoming_margins(...), for the blowout cut. None = no cut.
    """
    from injuries import name_key  # local import keeps this module usable without pdfplumber

    # only the current season matters here; skipping the full history keeps this fast
    season = player_games[player_games["SEASON_ID"] == player_games["SEASON_ID"].max()].copy()
    season["DATE"] = pd.to_datetime(season["GAME_DATE"])
    season["MIN"] = pd.to_numeric(season["MIN"], errors="coerce").fillna(0)
    season = season[season["MIN"] > 0].sort_values("DATE")
    last_date = season["DATE"].max()
    roster = (
        season[season["DATE"] >= last_date - pd.Timedelta(days=recent_days)]
        .groupby("PLAYER_ID")
        .tail(1)[["PLAYER_ID", "PLAYER_NAME", "TEAM_ABBREVIATION"]]
    )

    # going into the next game = everything through each player's latest game
    sg = season.groupby("PLAYER_ID")
    nxt = pd.DataFrame(
        {"MIN_SEASON": sg["MIN"].mean(), "MIN_L5": sg["MIN"].apply(lambda x: x.tail(5).mean()), "GP": sg.size()}
    )
    tot_min, l10_min = sg["MIN"].sum(), sg["MIN"].apply(lambda x: x.tail(10).sum())
    for s in STATS:
        season_rate = sg[s].sum() / tot_min.replace(0, np.nan)
        l10_rate = sg[s].apply(lambda x: x.tail(10).sum()) / l10_min.replace(0, np.nan)
        nxt[f"RATE_{s}"] = 0.7 * season_rate + 0.3 * l10_rate.fillna(season_rate)
        nxt[f"AVG_{s}"] = sg[s].mean()
        nxt[f"L10_{s}"] = sg[s].apply(lambda x: x.tail(10).mean())
    nxt["PROJ_MIN"] = 0.6 * nxt["MIN_L5"] + 0.4 * nxt["MIN_SEASON"]
    nxt["RATE_USG"] = (sg["FGA"].sum() + 0.44 * sg["FTA"].sum() + sg["TOV"].sum()) / tot_min.replace(0, np.nan)
    roster = roster.merge(nxt, left_on="PLAYER_ID", right_index=True)

    roster["STATUS"], roster["REASON"] = "", ""
    if injuries is not None and len(injuries):
        inj = (
            injuries.drop_duplicates("player", keep="last")
            .assign(KEY=lambda d: d["player"].map(name_key))
            .set_index("KEY")
        )
        key = roster["PLAYER_NAME"].map(name_key)
        roster["STATUS"] = key.map(inj["status"]).fillna("")
        roster["REASON"] = key.map(inj["reason"]).fillna("")

    # share of his team's last 5 games each player played
    last5 = (
        season[["GAME_ID", "TEAM_ABBREVIATION", "DATE"]]
        .drop_duplicates("GAME_ID")
        .sort_values("DATE")
        .groupby("TEAM_ABBREVIATION")
        .tail(5)
    )
    recent_share = (season[season["GAME_ID"].isin(last5["GAME_ID"])].groupby("PLAYER_ID").size() / 5).clip(upper=1.0)
    rows, missing_rows = [], []
    for gm in games.itertuples():
        for team, opp, is_home in [(gm.HOME_TEAM, gm.AWAY_TEAM, True), (gm.AWAY_TEAM, gm.HOME_TEAM, False)]:
            r = roster[roster["TEAM_ABBREVIATION"] == team]
            if r.empty:
                continue
            out = r["STATUS"].isin(["Out", "Doubtful"])
            regulars_out = r[out & (r["MIN_L5"] >= 10)]
            active = r[~out].copy()
            # only minutes teammates aren't already absorbing: a player out for a while has
            # few recent games, so most of his minutes are already in everyone's L5 numbers
            recent = regulars_out["PLAYER_ID"].map(recent_share).fillna(1.0)
            missing_rows.append(
                {
                    "GAME_ID": gm.GAME_ID,
                    "TEAM_ABBREVIATION": team,
                    "MISSING_MIN": (regulars_out["PROJ_MIN"] * recent).sum(),
                    "MISSING_USG": (regulars_out["RATE_USG"].fillna(0) * regulars_out["PROJ_MIN"] * recent).sum(),
                }
            )
            active = active.assign(
                OPP=opp,
                HOME=is_home,
                GAME_ID=gm.GAME_ID,
                DATE=gm.DATE,
                TEAMMATES_OUT=", ".join(regulars_out["PLAYER_NAME"]),
            )
            rows.append(active)
    if not rows:
        return pd.DataFrame()
    df = pd.concat(rows, ignore_index=True)

    # opponent + pace, from each team's season so far
    tg = team_games[team_games["SEASON_ID"] == team_games["SEASON_ID"].max()].copy()
    tg["POSS"] = tg["FGA"] - tg["OREB"] + tg["TOV"] + 0.44 * tg["FTA"]
    vs = tg.merge(
        tg[["GAME_ID", "TEAM_ID"] + list(STATS)].rename(columns={"TEAM_ID": "OID", **{s: f"O_{s}" for s in STATS}}),
        on="GAME_ID",
    )
    vs = vs[vs["TEAM_ID"] != vs["OID"]]
    allow = vs.groupby("TEAM_ABBREVIATION")[[f"O_{s}" for s in STATS]].mean()
    pace = tg.groupby("TEAM_ABBREVIATION")["POSS"].mean()
    league = tg[list(STATS)].mean()
    pace_f = _soft(((df["TEAM_ABBREVIATION"].map(pace) + df["OPP"].map(pace)) / 2) / pace.mean(), 1.0)
    home = np.where(df["HOME"], 1.01, 0.99)
    for s in STATS:
        df[f"OPP_F_{s}"] = _soft(df["OPP"].map(allow[f"O_{s}"]) / league[s])
        df[f"PROJ_{s}"] = df["PROJ_MIN"] * df[f"RATE_{s}"] * df[f"OPP_F_{s}"] * pace_f * home
    df["PACE_F"] = pace_f
    df = df.drop(columns=["MIN_BOOST"], errors="ignore")
    missing = pd.DataFrame(missing_rows).set_index(["GAME_ID", "TEAM_ABBREVIATION"])
    df = absence_adjust(df, missing, load_usage_k(), absorb=load_absorb())
    df = correct_minutes(df[df["PROJ_MIN"] >= 8], load_min_line())
    df["RETURN"] = next_return(season, team_games, df)
    df = return_adjust(df, load_return_cut())
    df = blowout_adjust(set_spread(df, margins), load_blowout())
    return df.sort_values("PROJ_PTS", ascending=False).reset_index(drop=True)


def next_return(season, team_games, df):
    """return_labels for each player's next game (df: upcoming rows with PLAYER_ID, TEAM_ABBREVIATION, DATE): his
    past games plus that one, labelled together. A player on a new team since his last game isn't labelled."""
    nxt = df[["PLAYER_ID", "TEAM_ABBREVIATION", "DATE"]].assign(SEASON_ID=season["SEASON_ID"].max(), NEXT=True)
    past = season[season["PLAYER_ID"].isin(nxt["PLAYER_ID"])][["PLAYER_ID", "SEASON_ID", "TEAM_ABBREVIATION", "DATE"]]
    both = pd.concat([past.assign(NEXT=False), nxt], ignore_index=True)
    both["DATE"] = pd.to_datetime(both["DATE"])
    # the upcoming game isn't in team_games yet: add it so his team's games in between are counted
    upcoming = (
        nxt[["SEASON_ID", "TEAM_ABBREVIATION", "DATE"]]
        .drop_duplicates()
        .assign(GAME_DATE=lambda d: d["DATE"].astype(str))
    )
    tg = pd.concat([team_games[["SEASON_ID", "TEAM_ABBREVIATION", "GAME_DATE"]], upcoming.drop(columns="DATE")])
    labels = return_labels(both, tg)
    out = labels[both["NEXT"]]
    out.index = df.index
    return out


def compare_to_lines(proj, props, spread=None):
    """
    Put projections next to sportsbook props (odds.latest_props()).
    edge = model's over chance minus the market's fair over chance. Big edges usually mean
    the model is missing something (injury news, a role change), not free money.
    """
    from injuries import plain

    market_stat = {"player_points": "PTS", "player_rebounds": "REB", "player_assists": "AST", "player_threes": "FG3M"}
    if props is None or props.empty or proj.empty:
        return pd.DataFrame()
    p = props.copy()
    p["STAT"] = p["market"].map(market_stat)
    p["KEY"] = p["player"].map(plain)
    # match on name AND game day: a team can have two games in the window (back-to-back)
    p["DAY"] = pd.to_datetime(p["commence_time"], utc=True).dt.tz_convert("US/Eastern").dt.date
    pr = proj.assign(KEY=proj["PLAYER_NAME"].map(plain), DAY=pd.to_datetime(proj["DATE"]).dt.date)
    m = p.merge(pr, on=["KEY", "DAY"], how="inner")
    if m.empty:
        return m
    m["PROJ"] = [row[f"PROJ_{row['STAT']}"] for _, row in m.iterrows()]
    m["MODEL_OVER"] = [float(prob_over(row["PROJ"], row["line"], row["STAT"], spread)) for _, row in m.iterrows()]
    m["EDGE"] = m["MODEL_OVER"] - m["fair_over"]
    return m


def grade_vs_market(log, lines, player_games, spread=None):
    """
    The real test, once days of data pile up: for every prop that has a line, our saved
    projection (made before the game) and a final result, who called it better, us or the
    market? Uses the LAST line pulled before tip-off (closest thing to the closing line).
    Returns one row per prop with both chances and what happened.
    """
    import odds
    from injuries import plain

    if log is None or log.empty or lines is None or lines.empty:
        return pd.DataFrame()
    props = odds.latest_props(
        lines[pd.to_datetime(lines["pulled_at"], utc=True) < pd.to_datetime(lines["commence_time"], utc=True)]
    )
    if props.empty:
        return pd.DataFrame()
    market_stat = {"player_points": "PTS", "player_rebounds": "REB", "player_assists": "AST", "player_threes": "FG3M"}
    props["STAT"] = props["market"].map(market_stat)
    props["KEY"] = props["player"].map(plain)
    props["DAY"] = pd.to_datetime(props["commence_time"], utc=True).dt.tz_convert("US/Eastern").dt.date
    lg = log.sort_values("made_at").groupby(["GAME_ID", "PLAYER_ID"]).tail(1).copy()
    lg["KEY"], lg["DAY"] = lg["PLAYER_NAME"].map(plain), pd.to_datetime(lg["DATE"]).dt.date
    res = player_games[["GAME_ID", "PLAYER_ID"] + list(STATS)]
    m = props.merge(lg, on=["KEY", "DAY"]).merge(res, on=["GAME_ID", "PLAYER_ID"])
    if m.empty:
        return m
    m["PROJ"] = [r[f"PROJ_{r['STAT']}"] for _, r in m.iterrows()]
    m["ACTUAL"] = [r[r["STAT"]] for _, r in m.iterrows()]
    m["MODEL_OVER"] = [float(prob_over(r["PROJ"], r["line"], r["STAT"], spread)) for _, r in m.iterrows()]
    m["WENT_OVER"] = (m["ACTUAL"] > m["line"]).astype(int)
    m = m[m["ACTUAL"] != m["line"]]  # landed exactly on the line (a push): nobody was right or wrong
    return m[
        ["GAME_ID", "DAY", "PLAYER_NAME", "STAT", "line", "PROJ", "ACTUAL", "MODEL_OVER", "fair_over", "WENT_OVER"]
    ]


def market_summary(graded):
    """Brier scores (lower = better) for us vs. the market, plus how the big disagreements went."""
    if graded is None or graded.empty:
        return {}
    g = graded
    model_b = float(((g["MODEL_OVER"] - g["WENT_OVER"]) ** 2).mean())
    market_b = float(((g["fair_over"] - g["WENT_OVER"]) ** 2).mean())
    big = g[(g["MODEL_OVER"] - g["fair_over"]).abs() >= 0.10]
    big_right = (
        float(((big["MODEL_OVER"] > big["fair_over"]) == (big["WENT_OVER"] == 1)).mean()) if len(big) else float("nan")
    )
    return {
        "props": len(g),
        "days": g["DAY"].nunique(),
        "model_brier": model_b,
        "market_brier": market_b,
        "big_gaps": len(big),
        "big_gaps_model_right": big_right,
    }


def props_record(graded, by=None):
    """
    How often our side of the line was right: over when our chance beats the books' chance, under when it's lower.
    One row for everything, or one per gap size (by="gap", percentage points) or stat (by="stat").
    Expected = the average chance we gave our side, so an honest model has Hit rate close to Expected.
    """
    columns = ["Props", "Right", "Hit rate", "Expected"]
    if graded is None or graded.empty:
        return pd.DataFrame(columns=columns)
    gap = graded["MODEL_OVER"] - graded["fair_over"]
    g = pd.DataFrame(
        {
            "Right": ((gap > 0) == (graded["WENT_OVER"] == 1)).astype(int),
            "Chance": np.where(gap > 0, graded["MODEL_OVER"], 1 - graded["MODEL_OVER"]),
            "Group": "All",
        }
    )
    if by == "gap":
        labels = ["Under 5", "5 to 10", "10 to 20", "20 to 30", "30 or more"]
        g["Group"] = pd.cut(gap.abs(), [0, 0.05, 0.10, 0.20, 0.30, 1.01], labels=labels, right=False)
    elif by == "stat":
        g["Group"] = graded["STAT"].map({s: name.capitalize() for s, name in STATS.items()})
    return (
        g[gap != 0]
        .groupby("Group", observed=True)
        .agg(
            **{"Props": ("Right", "size"), "Right": ("Right", "sum"), "Hit rate": ("Right", "mean")},
            Expected=("Chance", "mean"),
        )
    )


def gap_trust(graded, tries=4000):
    """
    How much of our gap to the books to believe: 0 = go with the books, 1 = our chance is right as it stands.
    The best fit of (what happened - books' chance) = trust x gap, over every graded prop. The range (95%) redraws whole
    games, not props: props from one game hit and miss together, so counting them one by one would look too sure (#178).
    Display only, no projection uses it. None until there are 20 games.
    """
    if graded is None or graded.empty or graded["GAME_ID"].nunique() < 20:
        return None
    gap = graded["MODEL_OVER"] - graded["fair_over"]
    parts = pd.DataFrame({"top": (graded["WENT_OVER"] - graded["fair_over"]) * gap, "bottom": gap**2})
    games = parts.groupby(graded["GAME_ID"]).sum().to_numpy()
    if games[:, 1].sum() == 0:
        return None
    draws = np.random.default_rng(0).multinomial(len(games), np.full(len(games), 1 / len(games)), size=tries) @ games
    low, high = np.percentile(draws[:, 0] / draws[:, 1], [2.5, 97.5])
    return {"trust": games[:, 0].sum() / games[:, 1].sum(), "low": low, "high": high, "games": len(games)}


if __name__ == "__main__":
    conn = sqlite3.connect(DB_PATH)
    try:
        pg = pd.read_sql("SELECT * FROM player_games WHERE WL IS NOT NULL", conn)
    except Exception as err:
        raise SystemExit("No player_games table yet. Run `python update.py` first.") from err
    tg = pd.read_sql("SELECT * FROM team_games WHERE WL IS NOT NULL", conn)
    conn.close()
    # teammates out, tested honestly: learn on the first half of games, check on the second
    import availability

    missing = availability.team_missing(availability.past_absences(pg, tg))
    plain_bt = backtest(pg, tg, absences=False).sort_values("DATE")
    cut = plain_bt["DATE"].iloc[len(plain_bt) // 2]
    absorb_early = fit_absorb(pg, tg, missing, before=cut)
    base = backtest(pg, tg, missing=missing, absorb=absorb_early)
    k_early = fit_usage(base[base["DATE"] < cut], base[base["DATE"] < cut])
    adj = backtest(pg, tg, usage_k=k_early, missing=missing, absorb=absorb_early)
    late = adj[(adj["DATE"] >= cut) & (adj["USG_SHARE_OUT"] > 0.05)]
    keys = late.set_index(["GAME_ID", "PLAYER_ID"]).index
    pb = plain_bt[plain_bt.set_index(["GAME_ID", "PLAYER_ID"]).index.isin(keys)]
    print(
        f"Teammates out (learned before {cut.date()}): rotation picks up {absorb_early:.0%} of missing minutes; "
        "extra per-minute production: " + ", ".join(f"{STATS[s].lower()} +{v:.2f}" for s, v in k_early.items())
    )
    print(f"  {len(late):,} later player-games with a regular teammate out. Average miss:")
    for s in STATS:
        print(
            f"    {STATS[s]:<9} ignoring who sat {(pb[s] - pb[f'PROJ_{s}']).abs().mean():.3f}   "
            f"adjusted {(late[s] - late[f'PROJ_{s}']).abs().mean():.3f}"
        )
    print(
        f"    Minutes   ignoring who sat {(pb['MIN'] - pb['PROJ_MIN']).abs().mean():.2f}   "
        f"adjusted {(late['MIN'] - late['PROJ_MIN']).abs().mean():.2f}"
    )
    print()
    absorb = fit_absorb(pg, tg, missing)
    full = backtest(pg, tg, missing=missing, absorb=absorb)
    bt = backtest(pg, tg, usage_k=fit_usage(full, full), missing=missing, absorb=absorb).sort_values("DATE")
    # honest split: learn the miss shape on the first half, grade on the second half
    half = bt["DATE"].iloc[len(bt) // 2]
    early, late = bt[bt["DATE"] < half], bt[bt["DATE"] >= half]
    spread = fit_spread(early)
    print(f"Walk-forward test: {len(bt):,} player-games, each projected using only earlier games.")
    print(f"Over/under chances graded on the {len(late):,} games after {half.date()} (shape learned before that).\n")
    print(summarize(late, spread).round(3).to_string(index=False))
    print("\nPoints: when it says X% chance of the over, how often did it happen?")
    print(calibration(late, spread).round(3).to_string())
    train(pg, tg)
    print("\nSaved data/props_model.json (miss shapes from all games) for the dashboard.")
