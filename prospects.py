"""
prospects.py - the next draft class, ranked.

Source: Ultimate Big Board's free CSV download, which combines about 20 public mock drafts and big boards. They ask for
credit (the app gives it). It has no open license: fine for private use, check before any public release.

Every new version of the board is kept, so over time we'll see who rose and fell.

Run it:    python prospects.py      the newest saved board, and the double entries it dropped
"""

import io
from datetime import datetime
from difflib import SequenceMatcher

import pandas as pd
import requests

import db
from injuries import HEADERS, plain

URL = "https://ultimatebigboard.com/board-export.php"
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


if __name__ == "__main__":
    board = db.prospects()
    if board.empty:
        print("No prospects saved yet. Run python update.py")
    else:
        top = board["RANK"].max()
        gaps = sorted(set(range(1, top + 1)) - set(board["RANK"]))
        print(f"{board['DRAFT_YEAR'].iloc[0]} draft, board of {board['BOARD_DATE'].iloc[0][:10]}: {len(board)} players")
        print(f"Listed twice, dropped: ranks {', '.join(map(str, gaps)) or 'none'}")
        print(board.head(10)[["RANK", "PLAYER_NAME", "POSITION", "SCHOOL"]].to_string(index=False))
