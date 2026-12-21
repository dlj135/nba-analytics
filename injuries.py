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
    "Atlanta Hawks",
    "Boston Celtics",
    "Brooklyn Nets",
    "Charlotte Hornets",
    "Chicago Bulls",
    "Cleveland Cavaliers",
    "Dallas Mavericks",
    "Denver Nuggets",
    "Detroit Pistons",
    "Golden State Warriors",
    "Houston Rockets",
    "Indiana Pacers",
    "LA Clippers",
    "Los Angeles Clippers",
    "Los Angeles Lakers",
    "Memphis Grizzlies",
    "Miami Heat",
    "Milwaukee Bucks",
    "Minnesota Timberwolves",
    "New Orleans Pelicans",
    "New York Knicks",
    "Oklahoma City Thunder",
    "Orlando Magic",
    "Philadelphia 76ers",
    "Phoenix Suns",
    "Portland Trail Blazers",
    "Sacramento Kings",
    "San Antonio Spurs",
    "Toronto Raptors",
    "Utah Jazz",
    "Washington Wizards",
]

# full name (as written in the injury report and by sportsbooks) -> the 3-letter code used everywhere else
TEAM_CODES = dict(
    zip(
        TEAM_NAMES,
        [
            "ATL",
            "BOS",
            "BKN",
            "CHA",
            "CHI",
            "CLE",
            "DAL",
            "DEN",
            "DET",
            "GSW",
            "HOU",
            "IND",
            "LAC",
            "LAC",
            "LAL",
            "MEM",
            "MIA",
            "MIL",
            "MIN",
            "NOP",
            "NYK",
            "OKC",
            "ORL",
            "PHI",
            "PHX",
            "POR",
            "SAC",
            "SAS",
            "TOR",
            "UTA",
            "WAS",
        ],
    )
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

COLUMNS = ["game_date", "game_time", "matchup", "team", "player", "status", "reason"]
REASON_STARTS = (
    "Injury/Illness",
    "G League",
    "Not With Team",
    "Personal",
    "Trade",
    "League",
    "Rest",
    "Health",
    "Concussion",
    "Suspension",
)
HEADER_WORDS = ["Game", "Game", "Matchup", "Team", "Player", "Current", "Reason"]  # first word of each column


def parse_pdf(pdf):
    """
    Turn the report into rows, using where each word sits on the page.

    The report is a table, and plain text extraction scrambles it two ways: it squashes
    spaces ("GoldenStateWarriors"), and long reasons wrap onto lines above and below the
    player's line. So this reads word positions instead:
      - x position -> which column a word belongs to (from the header row)
      - a line with a status (Out, Questionable...) is a player's row
      - reason words on other lines belong to the nearest player row
      - date, time, matchup and team carry down from the row above, like the printed table
    """
    rows, starts, carry = [], None, {"game_date": None, "game_time": None, "matchup": None, "team": None}
    for page in pdf.pages:
        words = page.extract_words(x_tolerance=1)  # tight tolerance keeps the spaces
        header = [w for w in words if w["text"] == "Matchup"]
        if header:  # the column header is only printed on page 1; later pages reuse it
            head_top = header[0]["top"]
            head = sorted((w for w in words if abs(w["top"] - head_top) < 2), key=lambda w: w["x0"])
            found, i = [], 0
            for w in head:  # match header words to columns in order
                if i < len(HEADER_WORDS) and w["text"] == HEADER_WORDS[i]:
                    found.append(w["x0"] - 3)
                    i += 1
            if len(found) == len(COLUMNS):
                starts = found
        else:
            title = [w for w in words if w["text"] == "Report:"]
            head_top = title[0]["top"] if title else -1
        if starts is None:
            continue

        # group words into lines, then into cells
        footer = {round(w["top"]) for w in words if w["text"] == "Page"}  # "Page 3 of 10"
        lines = {}
        for w in words:
            if w["top"] <= head_top + 2 or any(abs(w["top"] - f) < 2 for f in footer):
                continue
            key = next((k for k in lines if abs(k - w["top"]) < 2), w["top"])
            col = max(j for j, x in enumerate(starts) if w["x0"] >= x) if w["x0"] >= starts[0] else 0
            lines.setdefault(key, {}).setdefault(COLUMNS[col], []).append(w)
        tops = sorted(lines)
        cells = {
            t: {c: " ".join(w["text"] for w in sorted(ws, key=lambda w: w["x0"])) for c, ws in lines[t].items()}
            for t in tops
        }

        anchors = [t for t in tops if cells[t].get("status", "").split(" ")[0] in STATUSES and cells[t].get("player")]
        # wrapped reason lines belong to the nearest player row whose own line has no reason
        # (a row with its reason on its own line is a one-line cell, so nothing wraps into it)
        extra = {t: [] for t in anchors}
        open_rows = [a for a in anchors if not cells[a].get("reason")] or anchors
        for t in tops:
            r = cells[t].get("reason")
            if t in anchors or not r or not anchors or "NOT YET SUBMITTED" in r:
                continue
            if t < anchors[0] and rows and not r.startswith(REASON_STARTS):
                rows[-1]["reason"] += " " + r  # the end of a reason that ran over from the last page
            else:
                extra[min(open_rows, key=lambda a: abs(a - t))].append((t, r))

        for t in tops:
            c = cells[t]
            for k in carry:
                if c.get(k):
                    carry[k] = c[k]
            if t not in anchors:
                continue
            parts = sorted(extra[t] + ([(t, c["reason"])] if c.get("reason") else []))
            reason = re.sub(r"\s+", " ", " ".join(r for _, r in parts)).replace(" /", "/").replace("/ ", "/").strip()
            last, _, first = c["player"].rpartition(",")  # "Udeh, Jr., Ernest": the first name follows the last comma
            rows.append(
                {
                    **carry,
                    "team": TEAM_CODES.get(carry["team"], carry["team"]),
                    "game_time": (carry["game_time"] or "").replace(" (ET)", ""),
                    "player": f"{first.strip()} {last.strip()}".strip(),
                    "status": c["status"].split(" ")[0],
                    "reason": reason,
                }
            )
    return pd.DataFrame(rows, columns=COLUMNS)


def read_report(url):
    """Download and parse one report. Returns its rows, with report_url and report_time."""
    import pdfplumber  # only needed here, so the rest of the project works without it

    pdf_bytes = requests.get(url, headers=HEADERS, timeout=30).content
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        df = parse_pdf(pdf)
    df["report_url"] = url
    df["report_time"] = _stamp_time(url).isoformat()
    return df


def fetch_report(season="2026-27"):
    """Download and parse the newest report. Returns (rows, report_url)."""
    url = latest_pdf_url(season)
    if url is None:
        return pd.DataFrame(), None
    return read_report(url), url


# ---------- past reports (#156) ----------
# Backtests need what the report said before each game, not who ended up playing. Two a game day: late morning
# (for afternoon games) and 5 PM ET (before the evening games). Older seasons posted hourly ("05PM"), newer ones
# every 15 minutes ("05_00PM"), and a slot is sometimes skipped, so nearby times are tried too.
PAST_TARGETS = ("11:00", "17:00")  # ET


def report_url_near(day, target):
    """The report posted closest to `target` ("17:00") on `day`, within an hour. None if there isn't one."""
    import time

    base = datetime.strptime(f"{day} {target}", "%Y-%m-%d %H:%M")
    for minutes in (0, -15, 15, -30, 30, -45, 45, -60, 60):
        t = base + timedelta(minutes=minutes)
        stamps = [t.strftime("%Y-%m-%d_%I_%M%p")] + ([t.strftime("%Y-%m-%d_%I%p")] if t.minute == 0 else [])
        for stamp in stamps:
            url = PDF_URL.format(stamp=stamp)
            time.sleep(0.5)  # go slow: a public league site
            try:
                if requests.head(url, headers=HEADERS, timeout=10).status_code == 200:
                    return url
            except requests.RequestException:
                pass
    return None


# ---------- matching names to the rest of the database ----------


def plain(name):
    """'Nikola Jokić' -> 'nikola jokic'. The report and the stats don't always agree on accents."""
    return unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower().strip()


SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}


def name_key(name):
    """For matching a player's name across sources: plain(), minus suffixes and punctuation. 'Bobby Portis Jr.' and
    the report's 'Bobby Portis' -> 'bobby portis'. Only for names: plain() stays for free text (the question box)."""
    return " ".join(w for w in re.sub(r"[.,]", " ", plain(name)).split() if w not in SUFFIXES)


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
