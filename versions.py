"""
versions.py - did the last change to each model really help? Old version against new, on the same games.

Each version learns from earlier games only and is graded on later ones it never saw.

Run it:   python versions.py      (a minute or two) prints the table and saves data/model_versions.json,
which the Track record page shows. update.py redoes it once a week, or right away when a model changes.

When a model changes: bump its MODEL_VERSION, and make "before" here the version you're replacing.
"""

import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

import availability
import predict
import projections
import winprob

SAVED = Path(__file__).parent / "data" / "model_versions.json"
CURRENT = [predict.MODEL_VERSION, projections.MODEL_VERSION, winprob.MODEL_VERSION]


def _row(model, change, versions, measure, games, before, after, digits):
    return {
        "Model": model,
        "Change": change,
        "Versions": versions,
        "Measure": measure,
        "Games": int(games),
        "Before": round(float(before), digits),
        "After": round(float(after), digits),
    }


def picks(team_games, missing):
    """v1 didn't know who was out. Both walk forward a week at a time over the same games."""
    old = predict.summarize(predict.backtest(team_games))
    new = predict.summarize(predict.backtest(team_games, missing=missing))
    if not old or not new or old["games"] != new["games"]:
        return []
    what = ("Game picks", "Knows who's out", "pregame-v1 to v2")
    return [
        _row(*what, "Winners missed", new["games"], 1 - old["accuracy"], 1 - new["accuracy"], 3),
        _row(*what, "Brier score", new["games"], old["brier"], new["brier"], 4),
        _row(*what, "Margin miss, points", new["games"], old["margin_error"], new["margin_error"], 2),
    ]


def props(player_games, team_games, missing):
    """v3 didn't expect starters to sit in garbage time when a game looks lopsided (#151). Learns on the first half of
    the games, graded on the second."""
    dates = projections.player_features(player_games)["DATE"].sort_values()
    cut = dates.iloc[len(dates) // 2]
    absorb = projections.fit_absorb(player_games, team_games, missing, before=cut)
    base = projections.backtest(player_games, team_games, missing=missing, absorb=absorb)
    early = base[base["DATE"] < cut]
    line = projections.fit_minutes(early)
    learned = projections.correct_minutes(early, line)
    usage = projections.fit_usage(learned, learned)
    v2 = projections.backtest(player_games, team_games, usage_k=usage, missing=missing, absorb=absorb, min_line=line)
    v3 = projections.return_adjust(v2, projections.fit_return(v2[v2["DATE"] < cut]))
    v3 = projections.set_spread(v3, predict.backtest(team_games, missing=missing)["PRED_MARGIN"])  # pregame picks
    graded = []
    for blowout in (None, projections.fit_blowout(v3[v3["DATE"] < cut].dropna(subset=["SPREAD"]))):
        bt = projections.blowout_adjust(v3, blowout)
        late = bt[bt["DATE"] >= cut]
        report = projections.summarize(late, projections.fit_spread(bt[bt["DATE"] < cut])).set_index("Stat")
        graded.append((late, report))
    (old, old_report), (new, new_report) = graded
    what = ("Props", "Starters sit in expected blowouts", "props-v3 to v4")
    games = new["GAME_ID"].nunique()
    rows = [
        _row(
            *what,
            "Minutes miss",
            games,
            (old["MIN"] - old["PROJ_MIN"]).abs().mean(),
            (new["MIN"] - new["PROJ_MIN"]).abs().mean(),
            3,
        )
    ]
    for stat in ("Points", "Rebounds", "Assists"):
        rows.append(_row(*what, f"{stat} miss", games, old_report["Avg miss"][stat], new_report["Avg miss"][stat], 3))
    name = "Over/under Brier"
    rows.append(
        _row(*what, "Points over/under Brier", games, old_report[name]["Points"], new_report[name]["Points"], 4)
    )
    return rows


def win_probability(states):
    """v1 didn't know who had the ball. Learns on the first 80% of games, graded on the newest 20%."""
    order = np.sort(states["gameId"].unique())
    newest = states["gameId"].isin(order[int(len(order) * 0.8) :])
    test = states[newest]
    old, new = (winprob.predict(test, winprob.fit(states[~newest], f)) for f in (winprob.V1_FEATURES, winprob.FEATURES))
    won, close = test["HOME_WON"].to_numpy(), (test["period"] >= 4) & (test["LEAD"].abs() <= 8)
    what = ("Win probability", "Knows who has the ball, sharper late clock", "winprob-v1 to v2")
    rows = []
    for label, plays in (
        ("Brier, whole game", np.ones(len(test), dtype=bool)),
        ("Brier, last 5 minutes, within 8", (close & (test["SECS_LEFT"] <= 300)).to_numpy()),
        ("Brier, last minute, within 8", (close & (test["SECS_LEFT"] <= 60)).to_numpy()),
    ):
        games = test.loc[plays, "gameId"].nunique()
        a, b = (np.mean((p[plays] - won[plays]) ** 2) for p in (old, new))
        rows.append(_row(*what, label, games, a, b, 4))
    return rows


def due(days=7):
    """True if there's no table yet, it's a week old, or a model has changed since."""
    if not SAVED.exists():
        return True
    d = json.loads(SAVED.read_text())
    return d["versions"] != CURRENT or datetime.now() - datetime.fromisoformat(d["made_at"]) > pd.Timedelta(days=days)


def load():
    """(the table, when it was made), or (None, None) before the first run."""
    if not SAVED.exists():
        return None, None
    d = json.loads(SAVED.read_text())
    return pd.DataFrame(d["rows"]), d["made_at"]


def run(conn):
    pg = pd.read_sql("SELECT * FROM player_games WHERE WL IS NOT NULL", conn)
    tg = pd.read_sql("SELECT * FROM team_games WHERE WL IS NOT NULL", conn)
    missing = availability.team_missing(availability.past_absences(pg, tg))
    rpg, rtg = projections.recent_seasons(pg), projections.recent_seasons(tg)  # props learn from the last 3 (#157)
    props_missing = availability.team_missing(availability.past_absences(rpg, rtg))
    rows = picks(tg, missing) + props(rpg, rtg, props_missing) + win_probability(winprob.load_all(conn))
    made_at = datetime.now().isoformat(timespec="seconds")
    SAVED.write_text(json.dumps({"made_at": made_at, "versions": CURRENT, "rows": rows}, indent=1))
    return pd.DataFrame(rows)


if __name__ == "__main__":
    import sqlite3

    print(run(sqlite3.connect(winprob.DB_PATH)).to_string(index=False))
