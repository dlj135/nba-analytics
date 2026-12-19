"""
prospects.py - the next draft class: who they are, and how they're playing in college.

Ranking: Ultimate Big Board's free CSV download, which combines about 20 public mock drafts and big boards. They ask for
credit (the app gives it). It has no open license: fine for private use, check before any public release.

Every new version of the board is kept, so over time we'll see who rose and fell.

College stats: CollegeBasketballData.com. One request gets every college player, and only the ranked prospects are saved.
Their terms allow storing the numbers and showing them in an app, but not handing them out as a dataset.
Setup (one time): get a free key (1,000 requests a month) at https://collegebasketballdata.com/key and add a line to `.env`:
    CBBD_API_KEY=your_key_here

Run it:    python prospects.py      the newest saved board, and the double entries it dropped, who has no college stats
"""

import io
from datetime import datetime
from difflib import SequenceMatcher

import pandas as pd
import requests

import db
from contracts import _key
from injuries import HEADERS, plain
from odds import setting

URL = "https://ultimatebigboard.com/board-export.php"
STATS_URL = "https://api.collegebasketballdata.com/stats/player/season"
NICKNAMES = {"jojo tugler": "joseph tugler", "juni mobley": "john mobley"}  # the board's name -> the stats' name
COLUMNS = {"Rank": "RANK", "Player": "PLAYER_NAME", "Position": "POSITION", "School": "SCHOOL"}
COLUMNS |= {"DraftYear": "DRAFT_YEAR", "EligibleMocks": "SOURCES", "SnapshotGeneratedAt": "BOARD_DATE"}


def same_player(a, b):
    """Two spellings of one name? "Ivan Kharchenov" / "Ivan Kharchenkov" and "Nik" / "Nikolas Khamenia", but not twins."""
    (first_a, _, last_a), (first_b, _, last_b) = plain(a).partition(" "), plain(b).partition(" ")
    if first_a == first_b:
        swapped = sorted(last_a) == sorted(last_b)  # same letters, wrong order: "Ekezie" / "Ezekie"
        return swapped or SequenceMatcher(None, last_a, last_b).ratio() >= 0.8
    return last_a == last_b and (first_a.startswith(first_b) or first_b.startswith(first_a))


def drop_doubles(df):
    """The board sometimes lists a player twice under two spellings. Keep the better rank."""
    keep = []
    for r in df.sort_values("RANK").itertuples():
        if not any(k.SCHOOL == r.SCHOOL and same_player(k.PLAYER_NAME, r.PLAYER_NAME) for k in keep):
            keep.append(r)
    return df.loc[[k.Index for k in keep]]


def fetch(year):
    """The current board for one draft year. One request."""
    r = requests.get(URL, params={"league": "nba", "year": year}, headers=HEADERS, timeout=30)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.content.decode("utf-8")))
    if df.empty or not set(COLUMNS) <= set(df.columns) or (df["DraftYear"] != year).any():
        raise ValueError(f"that isn't the {year} board: the download may have changed")
    df = drop_doubles(df[list(COLUMNS)].rename(columns=COLUMNS))
    df["POSITION"] = df["POSITION"].replace("—", "")
    return df.assign(PULLED_AT=datetime.now().isoformat(timespec="seconds"))


def fetch_stats(year):
    """Season totals so far for every college player. `year` is when the season ends. One request."""
    r = requests.get(
        STATS_URL,
        params={"season": year},
        headers=HEADERS | {"Authorization": f"Bearer {setting('CBBD_API_KEY')}"},
        timeout=60,
    )
    r.raise_for_status()
    rows = r.json()
    if not rows:
        return pd.DataFrame()  # the college season hasn't started
    df = pd.json_normalize(rows)
    if (df["season"] != year).any():
        raise ValueError(f"those aren't {year} stats")
    return pd.DataFrame(
        {
            "COLLEGE_NAME": df["name"],
            "COLLEGE": df["team"],
            "GP": df["games"],
            "MIN": df["minutes"],
            "PTS": df["points"],
            "REB": df["rebounds.total"],
            "AST": df["assists"],
            "STL": df["steals"],
            "BLK": df["blocks"],
            "TOV": df["turnovers"],
            "FGM": df["fieldGoals.made"],
            "FGA": df["fieldGoals.attempted"],
            "FG3M": df["threePointFieldGoals.made"],
            "FG3A": df["threePointFieldGoals.attempted"],
            "FTM": df["freeThrows.made"],
            "FTA": df["freeThrows.attempted"],
        }
    )


def match(board, stats):
    """The college stats of everyone on the board. Left out when his school has nobody, or two players, by that name."""
    found = []
    for school, name in zip(board["SCHOOL"], board["PLAYER_NAME"]):
        team = stats[stats["COLLEGE"] == school.replace("’", "'")]
        key = NICKNAMES.get(_key(name), _key(name))
        him = team[team["COLLEGE_NAME"].map(_key) == key]
        if him.empty:
            him = team[[same_player(name, other) for other in team["COLLEGE_NAME"]]]
        if len(him) == 1:
            found.append({"PLAYER_NAME": name, "SCHOOL": school, **him.iloc[0]})
    return pd.DataFrame(found)


if __name__ == "__main__":
    board = db.prospects()
    if board.empty:
        print("No prospects saved yet. Run python update.py")
    else:
        top = board["RANK"].max()
        gaps = sorted(set(range(1, top + 1)) - set(board["RANK"]))
        print(f"{board['DRAFT_YEAR'].iloc[0]} draft, board of {board['BOARD_DATE'].iloc[0][:10]}: {len(board)} players")
        print(f"Listed twice, dropped: ranks {', '.join(map(str, gaps)) or 'none'}")
        if "GP" in board:
            none = board[board["GP"].isna()]
            print(f"College stats: {board['GP'].notna().sum()} players. None for {', '.join(none['PLAYER_NAME'])}")
        print(board.head(10)[["RANK", "PLAYER_NAME", "POSITION", "SCHOOL"]].to_string(index=False))
