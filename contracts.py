"""
contracts.py - player salaries and contracts, and team payrolls.

Source: Basketball-Reference's contract pages, one per team, at most once a week. Their terms: credit them (the app
does), go easy on the site, don't build a replacement for it, and don't feed the data to an AI. So ask.py blocks this
table from the question box.

Why not their single all-players page: when two teams pay a player, it shows the combined amount on both teams' rows,
so payrolls come out too high (by $22.5M for one team). The team pages split it correctly.

Only what's stored: one row per player, team and season. Payrolls are added up when needed.

Run it:    python contracts.py      counts from the saved contracts, and any name it couldn't match
"""

import re
import time

import pandas as pd
import requests
from bs4 import BeautifulSoup
from nba_api.stats.static import teams

import db
from injuries import HEADERS, plain

URL = "https://www.basketball-reference.com/contracts/{team}.html"
WAIT = 4  # seconds between pages. Their robots.txt asks for at least 3
TEAM_CODES = {"BKN": "BRK", "CHA": "CHO", "PHX": "PHO"}  # NBA.com's -> theirs. The other 27 are the same
OPTIONS = {"salary-pl": "Player", "salary-tm": "Team"}  # how the page colors a year that's an option

# Set by the league every summer: add the new season when the NBA announces it.
# 2026-27: nba.com/news/nba-salary-cap-2026-27-season
CAP_LINES = {
    "2026-27": {
        "Salary cap": 164_961_000,
        "Luxury tax": 200_428_000,
        "First apron": 209_015_000,
        "Second apron": 221_686_000,
    }
}


def fetch(team):
    r = requests.get(URL.format(team=TEAM_CODES.get(team, team)), headers=HEADERS, timeout=30)
    r.raise_for_status()
    r.encoding = "utf-8"  # they don't say so in the reply, and accents break without it
    return r.text


def parse(html, team):
    """One team's page -> one row per player and season. Raises an error if it doesn't add up to the page's own totals."""
    table = BeautifulSoup(html, "html.parser").find("table", id="contracts")
    if table is None:
        raise ValueError(f"no contracts table on the {team} page: the layout may have changed")
    seasons = {
        th["data-stat"]: th.get_text(strip=True)
        for th in table.find("thead").find_all("th")
        if re.fullmatch(r"y\d", th.get("data-stat") or "")
    }
    rows, totals = [], {}
    for tr in table.find_all("tr"):
        link = tr.find("a", href=re.compile(r"/players/\w/"))
        for cell in tr.find_all("td"):
            dollars = re.sub(r"\D", "", cell.get_text())
            if cell.get("data-stat") not in seasons or not dollars:
                continue  # not a salary, or not under contract that year
            season = db.season_id(seasons[cell["data-stat"]])
            if link is None:  # the "Team Totals" row
                totals[season] = int(dollars)
                continue
            rows.append(
                {
                    "BREF_ID": re.search(r"/([^/]+)\.html", link["href"]).group(1),
                    "PLAYER_NAME": link.get_text(strip=True),
                    "TEAM_ABBREVIATION": team,
                    "SEASON_ID": season,
                    "SALARY": int(dollars),
                    "OPTION": next((OPTIONS[c] for c in cell.get("class", []) if c in OPTIONS), ""),
                }
            )
    df = pd.DataFrame(rows)
    if df.empty or df.groupby("SEASON_ID")["SALARY"].sum().to_dict() != totals:
        raise ValueError(f"the {team} salaries don't add up to the page's own totals")
    return df


def collect():
    """Every team's contracts, about 2 minutes. One bad page raises an error, so a partial pull is never saved."""
    pages = []
    for team in sorted(t["abbreviation"] for t in teams.get_teams()):
        pages.append(parse(fetch(team), team))
        time.sleep(WAIT)
    return pd.concat(pages, ignore_index=True)


def _key(name):
    """'Ronald Holland II' -> 'ronald holland': the two sites disagree on dots, accents and Jr."""
    return re.sub(r" (jr|sr|ii|iii|iv)$", "", re.sub(r"[.']", "", plain(name)))


SPELLINGS = {"ron holland": "ronald holland"}  # their name -> NBA.com's


def match(df, players):
    """Add PLAYER_ID. Empty when nobody, or more than one player, has that name: no guessing."""
    people = pd.DataFrame(
        {
            "KEY": [_key(f"{a} {b}") for a, b in zip(players["PLAYER_FIRST_NAME"], players["PLAYER_LAST_NAME"])],
            "ID": players["PERSON_ID"],
            "LAST": pd.to_numeric(players["TO_YEAR"]),
        }
    )
    recent = people[people["LAST"] >= people["LAST"].max() - 2]  # first, so a father isn't mistaken for his son
    ids = {}
    for group in (people, recent):
        ids.update(group.drop_duplicates("KEY", keep=False).set_index("KEY")["ID"])
    keys = df["PLAYER_NAME"].map(_key).replace(SPELLINGS)
    return df.assign(PLAYER_ID=keys.map(ids).astype("Int64"))


def payroll(df, season):
    """
    One row per team, biggest payroll first: PAYROLL, PLAYERS, ROOM (cap minus payroll) and STATUS.
    An estimate: the page doesn't have everything that counts against the cap (like cap holds).
    """
    now = df[df["SEASON_ID"] == db.season_id(season)]
    out = now.groupby("TEAM_ABBREVIATION").agg(PAYROLL=("SALARY", "sum"), PLAYERS=("BREF_ID", "nunique"))
    lines = CAP_LINES.get(season)
    if lines:
        out["ROOM"] = lines["Salary cap"] - out["PAYROLL"]
        crossed = [[name for name, line in lines.items() if total > line] for total in out["PAYROLL"]]
        out["STATUS"] = [f"Over the {c[-1].lower()}" if c else "Under the cap" for c in crossed]
    return out.sort_values("PAYROLL", ascending=False)


if __name__ == "__main__":
    saved = db.contracts()
    if saved.empty:
        print("No contracts saved yet. Run python update.py")
    else:
        people = saved.drop_duplicates("BREF_ID")
        print(
            f"{len(people)} players on {saved['TEAM_ABBREVIATION'].nunique()} teams, pulled {saved['PULLED_AT'].max()}"
        )
        lost = people[people["PLAYER_ID"].isna()]["PLAYER_NAME"].tolist()
        print(f"Not matched to an NBA.com player: {', '.join(lost) or 'nobody'}")
