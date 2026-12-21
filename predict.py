"""
predict.py - pregame predictions: who wins, by how much, and why.

Separate from winprob.py on purpose. winprob.py answers "who wins from HERE?" during a
game. This answers "who wins tonight?" before tip-off, using things that matter before a
game starts:

  strength_gap   each team's average point margin in earlier games this season
                 (trusted less in the first few weeks)
  form_gap       average margin over each team's last 10 games (who's hot)
  rest_gap       days of rest, capped at 3 (a back-to-back = 0 days)
  b2b            whether each team is on the second night of a back-to-back
  missing_gap    value of the regulars each team is missing (availability.py): past games
                 from who didn't play, upcoming games from the official injury report
  home court     built into the model's starting point

Two models, both trained on every finished game in the database:
  - win model: logistic regression -> chance the home team wins
  - margin model: linear regression -> projected point margin (like a point spread)

Everything a game's features use comes from BEFORE that game, so the model never
peeks at the answer.

Run it:   python predict.py
          Walk-forward test: for each week, train only on games before that week,
          predict the week, and score it. Prints the track record.
"""

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_DIR = Path(__file__).parent
DB_PATH = PROJECT_DIR / "data" / "nba.db"
FEATURES = ["home", "strength_gap", "form_gap", "rest_gap", "home_b2b", "away_b2b", "missing_gap"]


# ---------- building one row per game ----------


def _is_home(tg):
    return tg["MATCHUP"].str.contains("vs.") | (tg["MATCHUP"].str[-3:] == tg["TEAM_ABBREVIATION"])


def team_history(team_games):
    """For every team-game: the team's numbers going INTO that game."""
    tg = team_games.copy()
    tg["DATE"] = pd.to_datetime(tg["GAME_DATE"])
    tg = tg.sort_values("DATE")
    grp = tg.groupby(["SEASON_ID", "TEAM_ID"])
    n = grp.cumcount()
    prior_sum = grp["PLUS_MINUS"].cumsum() - tg["PLUS_MINUS"]
    tg["STRENGTH"] = (prior_sum / n.replace(0, np.nan)).fillna(0) * n / (n + 5)
    tg["FORM"] = grp["PLUS_MINUS"].transform(lambda s: s.shift(1).rolling(10, min_periods=3).mean()).fillna(0)
    tg["REST"] = (grp["DATE"].diff().dt.days - 1).clip(0, 3).fillna(3)
    tg["PTS_FOR"] = grp["PTS"].transform(lambda s: s.shift(1).expanding().mean())
    tg["PTS_AGAINST"] = (
        (tg["PTS"] - tg["PLUS_MINUS"])
        .groupby([tg["SEASON_ID"], tg["TEAM_ID"]])
        .transform(lambda s: s.shift(1).expanding().mean())
    )
    tg["HOME"] = _is_home(tg)
    tg["GP"] = n
    return tg


def game_rows(team_games, missing=None):
    """
    One row per finished game, home team's point of view.
    missing: availability.team_missing(past_absences(...)), indexed by (GAME_ID, TEAM_ABBREVIATION).
    """
    tg = team_history(team_games)
    if missing is not None and len(missing):
        mv = missing["MISSING_VALUE"]
        tg["MISSING"] = [mv.get((g, t), 0.0) for g, t in zip(tg["GAME_ID"], tg["TEAM_ABBREVIATION"])]
    else:
        tg["MISSING"] = 0.0
    h = tg[tg["HOME"]].set_index("GAME_ID")
    a = tg[~tg["HOME"]].set_index("GAME_ID")
    df = pd.DataFrame(
        {
            "DATE": h["DATE"],
            "SEASON_ID": h["SEASON_ID"],
            "HOME_TEAM": h["TEAM_ABBREVIATION"],
            "AWAY_TEAM": a["TEAM_ABBREVIATION"],
            "home": 1.0,
            "strength_gap": h["STRENGTH"] - a["STRENGTH"],
            "form_gap": h["FORM"] - a["FORM"],
            "rest_gap": h["REST"] - a["REST"],
            "home_b2b": (h["REST"] == 0).astype(float),
            "away_b2b": (a["REST"] == 0).astype(float),
            "missing_gap": h["MISSING"] - a["MISSING"],
            "HOME_MISSING": h["MISSING"],
            "AWAY_MISSING": a["MISSING"],
            "HOME_PTS": h["PTS"],
            "AWAY_PTS": a["PTS"],
            "HOME_WON": (h["WL"] == "W").astype(int),
            "MARGIN": h["PLUS_MINUS"],
            "MIN_GP": np.minimum(h["GP"], a["GP"]),
        }
    ).dropna(subset=["AWAY_TEAM"])
    return df.sort_values("DATE")


# ---------- the two models ----------
#
# Starting points ("priors") from basketball common knowledge. With only a few hundred
# games, a model fit from scratch can learn silly things (like "being on a back-to-back
# helps"). So each weight starts at a sensible value and the data nudges it from there.
# The more games in the database, the more the data wins.

WIN_PRIOR = {
    "home": 0.20,
    "strength_gap": 0.10,
    "form_gap": 0.03,
    "rest_gap": 0.05,
    "home_b2b": -0.15,
    "away_b2b": 0.15,
    "missing_gap": -0.035,  # per point of Game Score missing: a star out (~15) = about -0.5
}  # logit points
MARGIN_PRIOR = {
    "home": 2.5,
    "strength_gap": 0.9,
    "form_gap": 0.2,
    "rest_gap": 0.5,
    "home_b2b": -1.5,
    "away_b2b": 1.5,
    "missing_gap": -0.35,  # a star out (~15 Game Score above replacement) = about 5 points
}  # points


def fit_win(df, prior_weight=40.0, features=FEATURES):
    """Logistic regression (Newton's method, like winprob.py), pulled toward WIN_PRIOR (0 for an input it doesn't list)."""
    X = df[features].to_numpy(float)
    y = df["HOME_WON"].to_numpy(float)
    w0 = np.array([WIN_PRIOR.get(f, 0.0) for f in features])
    w = w0.copy()
    for _ in range(30):
        p = 1 / (1 + np.exp(-(X @ w)))
        grad = X.T @ (p - y) + prior_weight * (w - w0)
        hess = (X * (p * (1 - p))[:, None]).T @ X + prior_weight * np.eye(len(w))
        step = np.linalg.solve(hess, grad)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return dict(zip(features, w.tolist()))


def fit_margin(df, prior_weight=400.0, features=FEATURES):
    """Linear regression for the point margin, pulled toward MARGIN_PRIOR (0 for an input it doesn't list)."""
    X = df[features].to_numpy(float)
    y = df["MARGIN"].to_numpy(float)
    w0 = np.array([MARGIN_PRIOR.get(f, 0.0) for f in features])
    w = np.linalg.solve(X.T @ X + prior_weight * np.eye(X.shape[1]), X.T @ y + prior_weight * w0)
    return dict(zip(features, w.tolist()))


def win_chance(df, coef):  # coef from fit_win: its keys are the inputs used
    return 1 / (1 + np.exp(-(df[list(coef)].to_numpy(float) @ np.array(list(coef.values())))))


def margin(df, coef):
    return df[list(coef)].to_numpy(float) @ np.array(list(coef.values()))


def explain(row, coef):
    """How much each factor pushed the prediction, in 'logit points' (positive = helps home)."""
    names = {
        "home": "Home court",
        "strength_gap": "Season strength",
        "form_gap": "Recent form (last 10)",
        "rest_gap": "Rest advantage",
        "home_b2b": "Home team on back-to-back",
        "away_b2b": "Away team on back-to-back",
        "missing_gap": "Injuries / players out",
    }
    return {names[f]: row[f] * coef[f] for f in FEATURES}


def train(team_games, missing=None):
    rows = game_rows(team_games, missing)
    rows = rows[rows["MIN_GP"] >= 3]  # skip each season's first few games: no history yet
    return fit_win(rows), fit_margin(rows), rows


# ---------- track record ----------


def backtest(team_games, min_train=150, missing=None, extra=None, features=FEATURES):
    """
    Walk forward a week at a time: train on everything before, predict the week.
    extra: more inputs to try (a table indexed by GAME_ID, built from earlier games only), used when `features` names them.
    """
    rows = game_rows(team_games, missing)
    if extra is not None:
        rows = rows.join(extra).fillna({c: 0.0 for c in extra.columns})  # 0 = nothing known yet
    rows = rows[rows["MIN_GP"] >= 3]
    rows["WEEK"] = rows["DATE"].dt.to_period("W").dt.start_time
    out = []
    for week, wk in rows.groupby("WEEK"):
        past = rows[rows["DATE"] < week]
        if len(past) < min_train:
            continue
        wc, mc = fit_win(past, features=features), fit_margin(past, features=features)
        wk = wk.copy()
        wk["P_HOME"] = win_chance(wk, wc)
        wk["PRED_MARGIN"] = margin(wk, mc)
        out.append(wk)
    return pd.concat(out) if out else pd.DataFrame()


def summarize(bt):
    if bt.empty:
        return None
    correct = (bt["P_HOME"] > 0.5) == (bt["HOME_WON"] == 1)
    return {
        "games": len(bt),
        "accuracy": float(correct.mean()),
        "brier": float(np.mean((bt["P_HOME"] - bt["HOME_WON"]) ** 2)),
        "margin_error": float(np.mean(np.abs(bt["PRED_MARGIN"] - bt["MARGIN"]))),
        "home_baseline": float(max(bt["HOME_WON"].mean(), 1 - bt["HOME_WON"].mean())),
    }


# ---------- upcoming games ----------


def upcoming_rows(schedule, team_games, season_id, missing=None):
    """
    Feature rows for games that haven't been played yet.
    missing: availability.team_missing(upcoming_absences(...)), indexed by team. The injury
    report only covers the next game or two, so it's applied to each team's NEXT game only.
    """
    sch = schedule.copy()
    if sch.empty or not {"homeTeam_teamTricode", "awayTeam_teamTricode", "gameStatus"} <= set(sch.columns):
        return pd.DataFrame()
    date_col = "gameDateEst" if "gameDateEst" in sch else "gameDate"
    sch["DATE"] = pd.to_datetime(sch[date_col].astype(str).str[:10], errors="coerce")
    sch = sch[sch["gameId"].astype(str).str.startswith("002")]
    up = sch[sch["gameStatus"].astype(int) == 1].sort_values("DATE")
    if up.empty:
        return up

    tg = team_history(team_games[team_games["SEASON_ID"] == season_id])
    # current strength / form INCLUDING each team's most recent game
    g = tg.groupby("TEAM_ABBREVIATION")
    n = g.size()
    strength = g["PLUS_MINUS"].mean() * n / (n + 5)
    form = g["PLUS_MINUS"].apply(lambda s: s.tail(10).mean())
    ppg = g["PTS"].mean()
    papg = (tg["PTS"] - tg["PLUS_MINUS"]).groupby(tg["TEAM_ABBREVIATION"]).mean()

    # rest: days since the previous game, using the schedule for games not played yet
    played = tg[["TEAM_ABBREVIATION", "DATE"]].rename(columns={"TEAM_ABBREVIATION": "T"})
    sched_long = pd.concat(
        [
            up[["homeTeam_teamTricode", "DATE"]].rename(columns={"homeTeam_teamTricode": "T"}),
            up[["awayTeam_teamTricode", "DATE"]].rename(columns={"awayTeam_teamTricode": "T"}),
        ]
    )
    all_dates = pd.concat([played, sched_long]).drop_duplicates().sort_values("DATE")
    all_dates["PREV"] = all_dates.groupby("T")["DATE"].shift(1)
    rest = all_dates.set_index(["T", "DATE"])["PREV"]

    mv = missing["MISSING_VALUE"] if missing is not None and len(missing) else pd.Series(dtype=float)
    names = missing["MISSING_NAMES"] if missing is not None and len(missing) else pd.Series(dtype=str)
    next_game = pd.concat(
        [
            up[["homeTeam_teamTricode", "gameId"]].set_axis(["T", "G"], axis=1),
            up[["awayTeam_teamTricode", "gameId"]].set_axis(["T", "G"], axis=1),
        ]
    ).drop_duplicates("T")
    next_game = set(zip(next_game["T"], next_game["G"]))

    def out_for(t, g):
        return (float(mv.get(t, 0.0)), names.get(t, "")) if (t, g) in next_game else (0.0, "")

    def rest_days(t, d):
        prev = rest.get((t, d))
        return 3.0 if pd.isna(prev) else float(min(max((d - prev).days - 1, 0), 3))

    rows = []
    for r in up.itertuples():
        h, a, d = r.homeTeam_teamTricode, r.awayTeam_teamTricode, r.DATE
        hr, ar = rest_days(h, d), rest_days(a, d)
        (hm, hn), (am, an) = out_for(h, r.gameId), out_for(a, r.gameId)
        rows.append(
            {
                "GAME_ID": r.gameId,
                "DATE": d,
                "TIP": getattr(r, "gameStatusText", ""),
                "HOME_TEAM": h,
                "AWAY_TEAM": a,
                "home": 1.0,
                "strength_gap": strength.get(h, 0) - strength.get(a, 0),
                "form_gap": form.get(h, 0) - form.get(a, 0),
                "rest_gap": hr - ar,
                "home_b2b": float(hr == 0),
                "away_b2b": float(ar == 0),
                "missing_gap": hm - am,
                "HOME_MISSING": hm,
                "AWAY_MISSING": am,
                "HOME_OUT": hn,
                "AWAY_OUT": an,
                "HOME_REST": hr,
                "AWAY_REST": ar,
                "HOME_PPG": ppg.get(h, np.nan),
                "AWAY_PPG": ppg.get(a, np.nan),
                "HOME_PAPG": papg.get(h, np.nan),
                "AWAY_PAPG": papg.get(a, np.nan),
                "HOME_FORM": form.get(h, 0),
                "AWAY_FORM": form.get(a, 0),
            }
        )
    return pd.DataFrame(rows)


# ---------- learning from itself: live picks, frozen before tip-off ----------

MODEL_VERSION = "pregame-v2"  # bump when the features change, so the track record can be split by version


CALIBRATE_AFTER = 200  # live graded games before auto-tuning switches on


def calibration_fit(graded, min_games=CALIBRATE_AFTER):
    """
    Auto-tuning from the live record. Once enough picks have been graded, learn how to correct
    the model's percentages: p_fixed = sigmoid(a * logit(p) + b) (Platt scaling).
      a < 1: the model has been too sure of itself, so pull its percentages toward 50%
      a > 1: it's been too timid, so push them out
      b: a lean toward home or away it keeps getting wrong
    Pulled toward "change nothing" (a=1, b=0) so a few hundred games can't overcorrect.
    Returns None until there are enough games.
    """
    if graded is None or len(graded) < min_games:
        return None
    raw = graded["P_RAW"] if "P_RAW" in graded and graded["P_RAW"].notna().all() else graded["P_HOME"]
    p = np.clip(raw.to_numpy(float), 0.02, 0.98)
    X = np.c_[np.log(p / (1 - p)), np.ones(len(p))]
    y = graded["HOME_WON"].to_numpy(float)
    w0, w = np.array([1.0, 0.0]), np.array([1.0, 0.0])
    for _ in range(30):
        q = 1 / (1 + np.exp(-(X @ w)))
        grad = X.T @ (q - y) + 50.0 * (w - w0)
        hess = (X * (q * (1 - q))[:, None]).T @ X + 50.0 * np.eye(2)
        step = np.linalg.solve(hess, grad)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return {"a": float(w[0]), "b": float(w[1]), "games": len(p)}


def apply_calibration(p, cal):
    if not cal:
        return p
    p = np.clip(np.asarray(p, float), 0.001, 0.999)
    return 1 / (1 + np.exp(-(cal["a"] * np.log(p / (1 - p)) + cal["b"])))


def log_rows(up, win_coef, margin_coef, made_at, cal=None):
    """The picks as they stand right now, ready to save to predictions_log (raw and auto-tuned)."""
    raw = win_chance(up, win_coef)
    p = apply_calibration(raw, cal)
    m = margin(up, margin_coef)
    return pd.DataFrame(
        {
            "GAME_ID": up["GAME_ID"].astype(str),
            "DATE": up["DATE"].dt.strftime("%Y-%m-%d"),
            "HOME_TEAM": up["HOME_TEAM"],
            "AWAY_TEAM": up["AWAY_TEAM"],
            "P_HOME": p,
            "P_RAW": raw,
            "PRED_MARGIN": m,
            "HOME_MISSING": up["HOME_MISSING"],
            "AWAY_MISSING": up["AWAY_MISSING"],
            "made_at": made_at,
            "model": MODEL_VERSION,
        }
    )


def grade_live(log, team_games):
    """
    Score every saved pick against the final result. Uses each game's LAST pick made on or
    before game day (the morning run, with the latest injury report), never one made after.
    """
    if log is None or log.empty:
        return pd.DataFrame()
    lg = log.copy()
    lg["made_day"] = pd.to_datetime(lg["made_at"]).dt.strftime("%Y-%m-%d")
    lg = lg[lg["made_day"] <= lg["DATE"]].sort_values("made_at").groupby("GAME_ID").tail(1)
    res = game_rows(team_games)[["HOME_WON", "MARGIN", "HOME_PTS", "AWAY_PTS"]]
    res.index = res.index.astype(str)
    g = lg.merge(res, left_on="GAME_ID", right_index=True)
    g["RIGHT"] = ((g["P_HOME"] >= 0.5) == (g["HOME_WON"] == 1)).astype(int)
    return g.sort_values("DATE")


def live_summary(graded):
    if graded is None or graded.empty:
        return None
    return {
        "games": len(graded),
        "days": graded["DATE"].nunique(),
        "since": graded["DATE"].min(),
        "accuracy": float(graded["RIGHT"].mean()),
        "brier": float(((graded["P_HOME"] - graded["HOME_WON"]) ** 2).mean()),
        "margin_error": float((graded["PRED_MARGIN"] - graded["MARGIN"]).abs().mean()),
    }


def calibration_table(graded):
    """When the favorite was given X%, how often did the favorite win? The check fine-tuning will use."""
    if graded is None or graded.empty:
        return pd.DataFrame()
    fav_p = np.where(graded["P_HOME"] >= 0.5, graded["P_HOME"], 1 - graded["P_HOME"])
    fav_won = np.where(graded["P_HOME"] >= 0.5, graded["HOME_WON"], 1 - graded["HOME_WON"])
    b = pd.cut(fav_p, [0.5, 0.6, 0.7, 0.8, 1.0], include_lowest=True)
    return (
        pd.DataFrame({"p": fav_p, "won": fav_won})
        .groupby(b, observed=True)
        .agg(Games=("won", "size"), Said=("p", "mean"), Happened=("won", "mean"))
    )


def upcoming_margins(team_games, player_games, schedule, season_id, injuries=None):
    """Predicted home margin for each upcoming game (GAME_ID -> points), the same way the live picks make it.
    Props use it to expect garbage time in lopsided games (#151)."""
    import availability

    missing = availability.team_missing(availability.past_absences(player_games, team_games))
    missing_next = availability.team_missing(availability.upcoming_absences(player_games, team_games, injuries))
    _, mc, _ = train(team_games, missing)
    up = upcoming_rows(schedule, team_games, season_id, missing_next)
    return pd.Series(np.asarray(margin(up, mc)), index=up["GAME_ID"]) if len(up) else pd.Series(dtype=float)


def projected_scores(up, pred_margin):
    """Projected total from both teams' scoring and defense, split by the projected margin."""
    total = (up["HOME_PPG"] + up["AWAY_PAPG"]) / 2 + (up["AWAY_PPG"] + up["HOME_PAPG"]) / 2
    home = total / 2 + pred_margin / 2
    return home.round(), (total - home).round()


if __name__ == "__main__":
    conn = sqlite3.connect(DB_PATH)
    tg = pd.read_sql("SELECT * FROM team_games WHERE WL IS NOT NULL", conn)
    try:
        import availability

        pg = pd.read_sql("SELECT * FROM player_games WHERE WL IS NOT NULL", conn)
        missing = availability.team_missing(availability.past_absences(pg, tg))
    except Exception:  # no player box scores yet
        missing = None
    conn.close()
    if missing is not None:
        base = summarize(backtest(tg))
        if base:
            print(
                f"Without injuries: {base['accuracy']:.1%} right, Brier {base['brier']:.3f}, "
                f"margin miss {base['margin_error']:.2f}"
            )
    bt = backtest(tg, missing=missing)
    s = summarize(bt)
    if s is None:
        print("Not enough games yet for a fair test.")
    else:
        print(f"Walk-forward test on {s['games']} games (each predicted using only earlier games):")
        print(
            f"  Picked the winner:      {s['accuracy']:.1%}  (always picking the home team: {s['home_baseline']:.1%})"
        )
        print(f"  Brier score:            {s['brier']:.3f}  (coin flip = 0.250, lower is better)")
        print(f"  Average margin miss:    {s['margin_error']:.1f} points")
        wc, mc, rows = train(tg, missing)
        print("\nWin model weights (positive = helps the home team):")
        for k, v in wc.items():
            print(f"  {k:<13} {v:+.3f}")
