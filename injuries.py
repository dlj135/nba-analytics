"""
injuries.py - the NBA's official injury report.

Teams must report every player who's out, doubtful, questionable or probable, and the
league posts it as a PDF every 15 minutes on game days:
    https://official.nba.com/nba-injury-report-2026-27-season/
This finds the newest report, reads the PDF, and turns it into rows:

    game_date, matchup, team, player, status, reason

Statuses: Out, Doubtful, Questionable, Probable, Available.

Used by update.py (saves each report it reads into the `injuries` table) and by the app
(projections drop players who are out and give their minutes to teammates).

Personal, non-commercial use of a public league document. One request per run, not a crawl.
"""
import io
import re
import unicodedata
from datetime import datetime, timedelta

import pandas as pd
import requests

LIST_URL = "https://official.nba.com/nba-injury-report-{season}-season/"
PDF_URL = "https://ak-static.cms.nba.com/referee/injury/Injury-Report_{stamp}.pdf"
HEADERS = {"User-Agent": "Mozilla/5.0 (personal NBA analytics project)"}

STATUSES = ["Out", "Doubtful", "Questionable", "Probable", "Available"]
TEAM_NAMES = [
    "Atlanta Hawks", "Boston Celtics", "Brooklyn Nets", "Charlotte Hornets", "Chicago Bulls",
    "Cleveland Cavaliers", "Dallas Mavericks", "Denver Nuggets", "Detroit Pistons", "Golden State Warriors",
    "Houston Rockets", "Indiana Pacers", "LA Clippers", "Los Angeles Clippers", "Los Angeles Lakers",
    "Memphis Grizzlies", "Miami Heat", "Milwaukee Bucks", "Minnesota Timberwolves", "New Orleans Pelicans",
    "New York Knicks", "Oklahoma City Thunder", "Orlando Magic", "Philadelphia 76ers", "Phoenix Suns",
    "Portland Trail Blazers", "Sacramento Kings", "San Antonio Spurs", "Toronto Raptors", "Utah Jazz",
    "Washington Wizards",
]

# full name (as written in the injury report and by sportsbooks) -> the 3-letter code used everywhere else
TEAM_CODES = dict(zip(TEAM_NAMES, [
    "ATL", "BOS", "BKN", "CHA", "CHI", "CLE", "DAL", "DEN", "DET", "GSW", "HOU", "IND", "LAC", "LAC", "LAL",
    "MEM", "MIA", "MIL", "MIN", "NOP", "NYK", "OKC", "ORL", "PHI", "PHX", "POR", "SAC", "SAS", "TOR", "UTA", "WAS",
]))

_DATE = re.compile(r"^(\d{2}/\d{2}/\d{4})\s+")
_TIME = re.compile(r"^(\d{1,2}:\d{2})\s*\(ET\)\s+")
_MATCHUP = re.compile(r"^([A-Z]{2,3}@[A-Z]{2,3})\s+")
_PLAYER = re.compile(
    r"^(?P<player>[A-Z][\w'.\- ]*?,\s*[A-Z][\w'.\- ]*?)\s+(?P<status>" + "|".join(STATUSES) + r")\b\s*(?P<reason>.*)$"
)


# ---------- finding the newest report ----------

def latest_pdf_url(season="2026-27", now=None):
    """Newest report link from the league's page; if that fails, try recent 15-minute time slots."""
    try:
        html = requests.get(LIST_URL.format(season=season), headers=HEADERS, timeout=20).text
        links = re.findall(r"https?://[^\"'\s]+Injury-Report_[^\"'\s]+\.pdf", html)
        if links:
            return sorted(set(links), key=_stamp_time)[-1]
    except requests.RequestException:
        pass
    now = now or datetime.now()
    t = now.replace(minute=now.minute - now.minute % 15, second=0, microsecond=0)
    for _ in range(4 * 12):  # look back up to 12 hours
        for stamp in (t.strftime("%Y-%m-%d_%I_%M%p"), t.strftime("%Y-%m-%d_%I%p")):
            url = PDF_URL.format(stamp=stamp)
            try:
                if requests.head(url, headers=HEADERS, timeout=10).status_code == 200:
                    return url
            except requests.RequestException:
                pass
        t -= timedelta(minutes=15)
    return None


def _stamp_time(url):
    m = re.search(r"Injury-Report_(\d{4}-\d{2}-\d{2})_(\d{2})(?:_(\d{2}))?(AM|PM)", url)
    if not m:
        return datetime.min
    d, h, mi, ap = m.groups()
    return datetime.strptime(f"{d} {h}:{mi or '00'} {ap}", "%Y-%m-%d %I:%M %p")


# ---------- reading it ----------

def parse_text(text):
    """Turn the report's text into rows. Values like date, matchup and team carry down
    from the row above, the way they do in the printed table."""
    rows = []
    date = time_ = matchup = team = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("Injury Report:", "Page ", "Game Date")):
            continue
        if m := _DATE.match(line):
            date, line = m.group(1), line[m.end():]
        if m := _TIME.match(line):
            time_, line = m.group(1), line[m.end():]
        if m := _MATCHUP.match(line):
            matchup, line = m.group(1), line[m.end():]
        for name in TEAM_NAMES:
            if line.startswith(name):
                team, line = name, line[len(name):].strip()
                break
        if "NOT YET SUBMITTED" in line:
            continue
        if m := _PLAYER.match(line):
            last, first = [p.strip() for p in m.group("player").split(",", 1)]
            rows.append({
                "game_date": date, "game_time": time_, "matchup": matchup, "team": TEAM_CODES.get(team, team),
                "player": f"{first} {last}", "status": m.group("status"),
                "reason": m.group("reason").strip(),
            })
    return pd.DataFrame(rows, columns=["game_date", "game_time", "matchup", "team", "player", "status", "reason"])


def fetch_report(season="2026-27"):
    """Download and parse the newest report. Returns (rows, report_url)."""
    import pdfplumber  # only needed here, so the rest of the project works without it

    url = latest_pdf_url(season)
    if url is None:
        return pd.DataFrame(), None
    pdf_bytes = requests.get(url, headers=HEADERS, timeout=30).content
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    df = parse_text(text)
    df["report_url"] = url
    df["report_time"] = _stamp_time(url).isoformat()
    return df, url


# ---------- matching names to the rest of the database ----------

def plain(name):
    """'Nikola Jokić' -> 'nikola jokic'. The report and the stats don't always agree on accents."""
    return unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower().strip()


def latest(injuries):
    """Only the rows from the newest report collected."""
    if injuries.empty:
        return injuries
    return injuries[injuries["report_time"] == injuries["report_time"].max()]


if __name__ == "__main__":
    # quick check: python injuries.py
    df, url = fetch_report()
    if url is None:
        print("Couldn't find a report. Off day, or the league page changed.")
    else:
        print(url)
        print(df.drop(columns=["report_url"]).to_string(index=False))
        print(f"\n{len(df)} players. If this looks wrong, the PDF layout may have changed: tell Claude.")
