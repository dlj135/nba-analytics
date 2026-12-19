"""
draft_value.py - what a draft pick is worth, and who beat or missed it.

How a player is judged: Game Score above what a replacement (an end-of-bench player) would give in the same minutes,
added up over his first four NBA seasons. Four, because that's how long a first-round rookie deal lasts. It's counted from
his first season, not draft day, so players who arrive late from overseas are treated fairly.

Scores are on a scale where 100 = the typical first pick. Each season is adjusted for how much the league scored.

Weak spots: Game Score sees little of defense, shortened seasons count for a bit less, and pay isn't in it.

Run it:    python draft_value.py      the curve next to published ones, and whether four seasons say much about a career
"""

import numpy as np
import pandas as pd

import db
from availability import REPLACEMENT, game_score

SEASONS = 4
LEAGUE_RATE = 0.39  # an average player's Game Score per minute these days; older seasons are scaled to it
OUTCOMES = {"Star": 30, "Starter": 150, "Rotation": 300}  # his best season's rank in the league: 1, 5 and 10 per team
MISSED = "Didn't stick"
GROUPS = {"No. 1": (1, 1), "No. 2 to 5": (2, 5), "No. 6 to 14": (6, 14), "No. 15 to 30": (15, 30), "Round 2": (31, 60)}


def season_values(totals):
    """One row per player and season, with VALUE (Game Score above replacement) and RANK in the league that season."""
    df = totals.assign(YEAR=totals["SEASON_ID"].str[1:].astype(int), GMSC=game_score(totals))
    league = df.groupby("YEAR")[["GMSC", "MIN"]].sum()
    scale = LEAGUE_RATE / (league["GMSC"] / league["MIN"])
    df["VALUE"] = df["GMSC"] * df["YEAR"].map(scale) - REPLACEMENT * df["MIN"]
    df["RANK"] = df.groupby("YEAR")["VALUE"].rank(ascending=False)
    return df


def judge(draft, totals):
    """
    One row per pick, for every draft old enough: WORTH, EXPECTED (the curve at that pick), OVER (the gap) and OUTCOME.
    A player who never made it is worth 0, and nobody is worth less: a team can always stop playing him.
    """
    values = season_values(totals)
    newest = values["YEAR"].max() - SEASONS  # the season going on now doesn't count as done
    df = draft[(draft["OVERALL_PICK"] > 0) & draft["YEAR"].between(values["YEAR"].min(), newest)]
    df = df[["YEAR", "OVERALL_PICK", "PERSON_ID", "PLAYER_NAME", "TEAM"]].rename(columns={"OVERALL_PICK": "PICK"})
    first = values.groupby("PLAYER_ID")["YEAR"].transform("min")
    early = values[values["YEAR"] < first + SEASONS].groupby("PLAYER_ID")
    df["RAW"] = df["PERSON_ID"].map(early["VALUE"].sum()).fillna(0).clip(lower=0)
    best = df["PERSON_ID"].map(early["RANK"].min())
    df["OUTCOME"] = np.select([best <= top for top in OUTCOMES.values()], list(OUTCOMES), MISSED)

    slope, start = np.polyfit(np.log(df["PICK"]), df["RAW"], 1)  # at pick 1 the log is 0, so `start` is the first pick
    df["WORTH"] = 100 * df["RAW"] / start
    df["EXPECTED"] = (100 + 100 * slope / start * np.log(df["PICK"])).clip(lower=0)
    df["OVER"] = df["WORTH"] - df["EXPECTED"]
    return df.drop(columns="RAW").reset_index(drop=True)


def by_pick(judged):
    """One row per pick number: the curve, the real average, the middle half of players, and how many there are."""
    g = judged.groupby("PICK")
    return pd.DataFrame(
        {
            "EXPECTED": g["EXPECTED"].first(),
            "AVERAGE": g["WORTH"].mean(),
            "LOW": g["WORTH"].quantile(0.25),
            "HIGH": g["WORTH"].quantile(0.75),
            "PLAYERS": g.size(),
        }
    )


def outcomes(judged):
    """Share of each outcome per group of picks, plus PLAYERS."""
    rows = {}
    for name, (low, high) in GROUPS.items():
        group = judged[judged["PICK"].between(low, high)]
        rows[name] = {o: (group["OUTCOME"] == o).mean() for o in [*OUTCOMES, MISSED]} | {"PLAYERS": len(group)}
    return pd.DataFrame(rows).T


if __name__ == "__main__":
    totals = db.season_totals()
    if totals.empty:
        raise SystemExit("No season totals saved yet. Run python update.py")
    judged = judge(db.draft(), totals)
    print(f"{len(judged):,} picks, {judged['YEAR'].min()} to {judged['YEAR'].max()}")

    # Win Shares in the first four years, 1977-2005 drafts (Kubatko, 2009): 26.5 - 6.3 x ln(pick)
    table = by_pick(judged).loc[[1, 2, 3, 5, 10, 14, 20, 30, 45, 60]]
    table["WIN SHARES STUDY"] = (100 * (26.5 - 6.3 * np.log(table.index)) / 26.5).round(0)
    print(table.round(0).to_string())
    print((outcomes(judged) * [100, 100, 100, 100, 1]).round(0).to_string())

    # do the first four seasons say anything about the rest? (drafts with time for a full career)
    values = season_values(totals)
    first = values.groupby("PLAYER_ID")["YEAR"].transform("min")
    later = values[values["YEAR"] >= first + SEASONS].groupby("PLAYER_ID")["VALUE"].sum()
    old = judged[judged["YEAR"] <= 2010]
    print(
        f"First four seasons vs. the rest of the career: r = {old['WORTH'].corr(old['PERSON_ID'].map(later).fillna(0)):.2f}"
    )
