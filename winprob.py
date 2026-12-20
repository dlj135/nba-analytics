"""
winprob.py - win probability: "given the score and the clock, how often does the home team win?"

How it works (a logistic regression, trained on every play in the database):
  1. For every play in every game, record the situation:
       - home team's lead (negative if trailing)
       - seconds left in the game
       - who has the ball (worked out from the play-by-play: possession())
       - how good each team was coming in (average point margin in their earlier games)
     ...and whether the home team ended up winning.
  2. Fit a model that turns a situation into a probability between 0 and 1.
     A logistic regression adds up weighted features and squashes the total
     through an S-curve:  probability = 1 / (1 + e^-(total)).
  3. The features are built so the model can learn basketball sense:
       - a 10-point lead means a lot more with 2 minutes left than with 40
         (lead / sqrt(minutes left + 1) grows as time runs out; a second version with
         0.1 in place of 1 keeps growing through the last minute)
       - having the ball is worth about a point, so it gets the same two clocks
       - home court and the pregame talent gap matter early, fade late
         (both are multiplied by the share of the game still left)

Run it:   python winprob.py
          Trains on every game with play-by-play, tests on the newest 20% of games
          it didn't train on, prints how accurate it is, saves data/winprob.json.
The app uses data/winprob.json (and trains it automatically if it's missing).

Tested and left out (2026-12-19): timeouts left, team fouls and free throws still to come.
On 5 blocks of unseen games none of them beat luck once the model knew who had the ball.
"""

import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_DIR = Path(__file__).parent
DB_PATH = PROJECT_DIR / "data" / "nba.db"
MODEL_PATH = PROJECT_DIR / "data" / "winprob.json"
FEATURES = ["home_edge", "lead", "lead_late", "lead_end", "ball", "ball_end", "talent_gap"]
V1_FEATURES = ["home_edge", "lead", "lead_late", "talent_gap"]  # kept so versions.py can compare
MODEL_VERSION = "winprob-v2"  # bump when the features change
PBP_COLUMNS = (  # what game_states() needs from play_by_play
    "gameId, actionId, period, clock, scoreHome, scoreAway, description, actionType, subType, teamTricode, location"
)


# ---------- building the situations ----------


def is_home(team_games):
    """Home team rows. Usually 'BOS vs. NYK' = home, but NBA.com sometimes writes the
    home team's row as 'NYK @ BOS' (it happened with 'SAS @ BOS' and 'DEN @ IND'),
    so a row that ends with '@ <its own team>' is home too."""
    tg = team_games
    return tg["MATCHUP"].str.contains("vs.") | (tg["MATCHUP"].str[-3:] == tg["TEAM_ABBREVIATION"])


def pregame_strength(team_games):
    """Each team's average point margin in its games BEFORE this one (shrunk toward 0 early on)."""
    tg = team_games.sort_values("GAME_DATE").copy()
    grp = tg.groupby(["SEASON_ID", "TEAM_ID"])["PLUS_MINUS"]
    prior_sum = grp.cumsum() - tg["PLUS_MINUS"]
    prior_n = grp.cumcount()
    avg = (prior_sum / prior_n.replace(0, np.nan)).fillna(0)
    tg["STRENGTH"] = avg * prior_n / (prior_n + 5)  # few games played = trust it less
    return tg[["GAME_ID", "TEAM_ID", "STRENGTH"]]


def possession(df):
    """
    Who has the ball after each play: 1 home, -1 away, 0 nobody yet (a live rebound, a jump ball, the start of a
    quarter). Needs plays in order. Plays that don't change it (subs, timeouts, replays) keep the last answer.
    """
    side = df["location"].map({"h": 1.0, "v": -1.0}).fillna(0.0)
    kind, sub = df["actionType"], df["subType"].fillna("")
    shot = sub.str.extract(r"(\d) of (\d)").astype(float)
    last_shot = (shot[0] == shot[1]) & ~sub.str.contains("Flagrant")  # after a flagrant the same team keeps the ball
    missed = df["description"].fillna("").str.startswith("MISS")
    technical = sub.str.contains("Technical")
    free_throw = (kind == "Free Throw") & ~technical
    ball = pd.Series(
        np.select(
            [
                kind.isin(["Missed Shot", "period", "Jump Ball"]) | (free_throw & last_shot & missed),
                kind.isin(["Made Shot", "Turnover"])
                | ((kind == "Foul") & ~technical)  # offensive or defensive, the other team has it next
                | (free_throw & last_shot),
                (kind == "Rebound") | free_throw,
            ],
            [0.0, -side, side],
            default=np.nan,
        ),
        index=df.index,
    )
    return ball.groupby(df["gameId"]).ffill().fillna(0.0)


def game_states(pbp, team_games):
    """One row per play: situation from the home team's point of view, plus who won."""
    tg = team_games.copy()
    tg["HOME"] = is_home(tg)
    strength = pregame_strength(tg)
    tg = tg.merge(strength, on=["GAME_ID", "TEAM_ID"])
    home = tg[tg["HOME"]].set_index("GAME_ID")
    away = tg[~tg["HOME"]].set_index("GAME_ID")
    info = pd.DataFrame(
        {
            "HOME_TEAM": home["TEAM_ABBREVIATION"],
            "AWAY_TEAM": away["TEAM_ABBREVIATION"],
            "HOME_WON": (home["WL"] == "W").astype(int),
            "TALENT": home["STRENGTH"] - away["STRENGTH"],
        }
    ).dropna()

    df = pbp[pbp["gameId"].isin(info.index)].sort_values(["gameId", "actionId"]).copy()
    for col in ["scoreHome", "scoreAway"]:
        df[col] = pd.to_numeric(df[col].replace("", np.nan), errors="coerce")
        df[col] = df.groupby("gameId")[col].ffill().fillna(0)
    clock = df["clock"].str.extract(r"PT(\d+)M([\d.]+)S").astype(float)
    left_in_period = clock[0] * 60 + clock[1]
    df["SECS_LEFT"] = np.where(df["period"] <= 4, (4 - df["period"]) * 720 + left_in_period, left_in_period)
    df["LEAD"] = df["scoreHome"] - df["scoreAway"]
    df["BALL"] = possession(df)
    df = df.join(info, on="gameId")
    return df[
        [
            "gameId",
            "actionId",
            "period",
            "clock",
            "SECS_LEFT",
            "scoreHome",
            "scoreAway",
            "LEAD",
            "BALL",
            "HOME_TEAM",
            "AWAY_TEAM",
            "TALENT",
            "HOME_WON",
            "description",
        ]
    ]


def features(states):
    share_left = (states["SECS_LEFT"] / 2880).clip(0, 1)
    late = 1 / np.sqrt(states["SECS_LEFT"] / 60 + 1)
    end = 1 / np.sqrt(states["SECS_LEFT"] / 60 + 0.1)
    return pd.DataFrame(
        {
            "home_edge": share_left,  # home court, fades out
            "lead": states["LEAD"],  # the score
            "lead_late": states["LEAD"] * late,  # the score, weighted by urgency
            "lead_end": states["LEAD"] * end,  # the same, for the last minute
            "ball": states["BALL"] * late,  # who has the ball
            "ball_end": states["BALL"] * end,
            "talent_gap": states["TALENT"] * share_left,  # who's better, fades out
        }
    )[FEATURES]


# ---------- fitting and predicting ----------


def fit(states, names=FEATURES, ridge=1.0, iters=25):
    """Logistic regression by Newton's method (what libraries like scikit-learn do under the hood)."""
    X = features(states)[names].to_numpy(float)
    y = states["HOME_WON"].to_numpy(float)
    w = np.zeros(X.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-(X @ w)))
        grad = X.T @ (p - y) + ridge * w
        hess = (X * (p * (1 - p))[:, None]).T @ X + ridge * np.eye(len(w))
        step = np.linalg.solve(hess, grad)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return dict(zip(names, w.tolist()))


def predict(states, coef):
    """Home team's win probability for every row."""
    X = features(states)[list(coef)].to_numpy(float)
    w = np.array(list(coef.values()))
    p = 1 / (1 + np.exp(-(X @ w)))
    # game over: the winner is 100%
    done = (states["SECS_LEFT"].to_numpy() <= 0) & (states["LEAD"].to_numpy() != 0)
    p[done] = (states["LEAD"].to_numpy()[done] > 0).astype(float)
    return p


def pregame(home_strength, away_strength, coef):
    """Home team's chance to win before tip-off: tied game, 48 minutes left."""
    one = pd.DataFrame({"SECS_LEFT": [2880.0], "LEAD": [0.0], "BALL": [0.0], "TALENT": [home_strength - away_strength]})
    return float(predict(one, coef)[0])


def current_strength(team_games, season_id_):
    """Each team's strength right now (same formula the model trains on), for upcoming games."""
    tg = team_games[team_games["SEASON_ID"] == season_id_]
    g = tg.groupby("TEAM_ABBREVIATION")["PLUS_MINUS"].agg(["sum", "count"])
    return (g["sum"] / g["count"] * g["count"] / (g["count"] + 5)).to_dict()


# ---------- checking it ----------


def evaluate(states, coef):
    """Brier score (lower is better; always guessing 50% scores 0.25) and a calibration table."""
    p = predict(states, coef)
    y = states["HOME_WON"].to_numpy()
    brier = float(np.mean((p - y) ** 2))
    bins = pd.cut(p, np.linspace(0, 1, 11), include_lowest=True)
    calib = (
        pd.DataFrame({"predicted": p, "actual": y})
        .groupby(bins, observed=True)
        .agg(plays=("actual", "size"), predicted=("predicted", "mean"), actual=("actual", "mean"))
    )
    half = states["SECS_LEFT"].between(1430, 1450)
    acc_half = float(((p[half] > 0.5) == (y[half] == 1)).mean()) if half.any() else float("nan")
    return brier, calib, acc_half


def load_all(conn):
    pbp = pd.read_sql(f"SELECT {PBP_COLUMNS} FROM play_by_play", conn)
    tg = pd.read_sql("SELECT * FROM team_games WHERE WL IS NOT NULL", conn)
    return game_states(pbp, tg)


def train_and_save(verbose=True):
    conn = sqlite3.connect(DB_PATH)
    states = load_all(conn)
    conn.close()

    # test on the newest 20% of games, train on the rest
    order = states.drop_duplicates("gameId").sort_values("gameId")["gameId"].tolist()
    cut = int(len(order) * 0.8)
    train_ids, test_ids = set(order[:cut]), set(order[cut:])
    coef_test = fit(states[states["gameId"].isin(train_ids)])
    brier, calib, acc_half = evaluate(states[states["gameId"].isin(test_ids)], coef_test)

    coef = fit(states)  # final model uses every game
    MODEL_PATH.write_text(
        json.dumps(
            {
                "coef": coef,
                "games": len(order),
                "plays": int(len(states)),
                "test_brier": brier,
                "test_halftime_accuracy": acc_half,
            },
            indent=2,
        )
    )
    if verbose:
        print(f"Trained on {len(order):,} games ({len(states):,} plays).")
        print(f"Test on {len(test_ids)} unseen games: Brier score {brier:.3f} (coin flip = 0.250, lower is better)")
        print(f"At halftime, the team favored by the model won {acc_half:.1%} of the time.")
        print("\nCalibration (when it says X%, does it happen X% of the time?):")
        print(calib.round(3).to_string())
        print(f"\nSaved {MODEL_PATH.relative_to(PROJECT_DIR)}")
    return coef


def load_model():
    """Model coefficients, training them first if they're missing or from a version with other features."""
    if not MODEL_PATH.exists() or set(json.loads(MODEL_PATH.read_text())["coef"]) != set(FEATURES):
        train_and_save(verbose=False)
    return json.loads(MODEL_PATH.read_text())


if __name__ == "__main__":
    train_and_save()
