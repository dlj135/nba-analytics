"""
ui.py - the look of NBA Lab: cards, rows, table colors, column names.

Everything here turns numbers into something to look at. No data loading and no Streamlit:
each function returns an HTML string (app.py shows it with st.html) or a table setting.
Names that come from data go through esc(), so a stray < can't break the page.
"""

import re
from html import escape as esc

from matplotlib.colors import LinearSegmentedColormap

CARD, LINE, TRACK = "#171d24", "#222a33", "#2b343e"
BLUE, GOLD, MUTED = "#6cb4ee", "#e0b36a", "#6b7785"

# Shown wherever the app gives a pick or a projection. Change it here only.
WARNING = (
    "Model estimates, not guarantees. You can lose money. Only bet what you can afford to lose, "
    "and only where it's legal for you. Need help? Call 1-800-GAMBLER (US)."
)

# ---------- table colors ----------
# Made for the dark theme: "average" is the card color, so only numbers that stand out light up.
# (The stock matplotlib maps fade to bright yellow or white in the middle, which glares.)
DIVERGE = LinearSegmentedColormap.from_list("nbalab_diverge", ["#a33d48", "#43282f", CARD, "#1f4238", "#2b8a68"])
DIVERGE_R = DIVERGE.reversed(name="nbalab_diverge_r")  # defense: low is good
GOOD = LinearSegmentedColormap.from_list("nbalab_good", [CARD, "#1f4238", "#2b8a68"])  # more = better

# ---------- column names ----------
# NBA.com's names -> what people call them. friendly() leaves anything not listed alone.
COLUMN_NAMES = {
    "GAME_DATE": "Date",
    "MATCHUP": "Matchup",
    "WL": "W/L",
    "PLAYER_NAME": "Player",
    "TEAM": "Team",
    "LINEUP": "Lineup",
    "GP": "Games",
    "W": "Wins",
    "MIN": "Min",
    "PTS": "Pts",
    "REB": "Reb",
    "AST": "Ast",
    "STL": "Stl",
    "BLK": "Blk",
    "TOV": "TO",
    "PF": "Fouls",
    "FGM": "FG made",
    "FGA": "FG att.",
    "FG3M": "3s made",
    "FG3A": "3s att.",
    "FTM": "FT made",
    "FTA": "FT att.",
    "FG_PCT": "FG%",
    "FG3_PCT": "3P%",
    "PLUS_MINUS": "+/-",
    "POSS": "Poss.",
    "PTS_FOR": "Scored",
    "PTS_AGAINST": "Allowed",
    "OFF_RTG": "Offense",
    "DEF_RTG": "Defense",
    "NET_RTG": "Net rating",
    "ORTG": "Offense",
    "DRTG": "Defense",
    "NET": "Net rating",
    "PACE": "Pace",
    "PPP": "Pts per poss.",
    "TOV_POSS_PCT": "Turnover %",
    "PERCENTILE": "Percentile",
}


ZONE_NAMES = {
    "Restricted Area": "At the rim",
    "In The Paint (Non-RA)": "Rest of paint",
    "Mid-Range": "Mid-range",
    "Above the Break 3": "Above-break 3",
    "Left Corner 3": "Left corner 3",
    "Right Corner 3": "Right corner 3",
}


def box_lines(df):
    """Box score rows the way a newspaper prints them: shooting as made-attempted, so +/- fits on screen."""
    out = df.copy()
    for name, made, tried in [("FG", "FGM", "FGA"), ("3P", "FG3M", "FG3A"), ("FT", "FTM", "FTA")]:
        out[name] = out[made].astype(int).astype(str) + "-" + out[tried].astype(int).astype(str)
    cols = ["MIN", "PTS", "REB", "AST", "STL", "BLK", "TOV", "FG", "3P", "FT", "PF", "PLUS_MINUS"]
    return friendly(out[[c for c in ["GAME_DATE", "Result", "PLAYER_NAME"] if c in out] + cols])


def friendly(df):
    """Rename NBA.com's column names to plain ones."""
    return df.rename(columns=COLUMN_NAMES)


def ask_columns(df):
    """Question box results: 'three_pct' -> 'Three pct', with 0-to-1 shares shown as percents. Returns (table, percents)."""
    share = re.compile(r"pct|percent|odds|frequency|true_shooting|_rate")
    percents = [c for c in df.select_dtypes("number") if share.search(c.lower()) and df[c].abs().max() <= 1.5]
    out = df.assign(**{c: df[c] * 100 for c in percents})
    names = {c: c.replace("_", " ").strip().capitalize() for c in df.columns}
    return out.rename(columns=names), [names[c] for c in percents]


# ---------- words and numbers ----------


def ordinal(n):
    """1 -> '1st', 12 -> '12th', 23 -> '23rd'."""
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def odds(p):
    """Chances from a simulation are never really 0% or 100%, so don't say so."""
    return "99%+" if p > 0.99 else "<1%" if p < 0.01 else f"{p:.0%}"


def spread(margin):
    """A projected margin, written the way a point spread is: +7.2 better -> '−7.0'."""
    half = round(abs(margin) * 2) / 2
    return "Pick'em" if half == 0 else f"{'−' if margin > 0 else '+'}{half:.1f}"


def money(dollars):
    """58456566 -> '$58.5M'"""
    return f"${dollars / 1e6:.1f}M"


def streak_words(results):
    """['L', 'W', 'W'] (oldest first) -> 'won 2 straight'."""
    if not results:
        return ""
    n = 1
    while n < len(results) and results[-n - 1] == results[-1]:
        n += 1
    won = results[-1] == "W"
    if n == 1:
        return "won their last game" if won else "lost their last game"
    return f"{'won' if won else 'lost'} {n} straight"


# ---------- styles ----------

CSS = f"""
<style>
.nl-grid {{ display: grid; gap: 12px; grid-template-columns: repeat(auto-fill, minmax(min(100%, 260px), 1fr)); }}
.nl-grid.four {{ grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); }}
.nl-grid.small {{ grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); }}
.nl-card {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 14px; padding: 16px; color: #e9edf1;
  font-size: 13px; line-height: 1.5; box-sizing: border-box; }}
.nl-tint {{ background: color-mix(in srgb, var(--accent) 16%, #141a20);
  border: 1px solid color-mix(in srgb, var(--accent) 35%, {LINE}); }}
.nl-big {{ font-family: 'Space Grotesk', Inter, sans-serif; font-weight: 700; letter-spacing: -0.01em; }}
.nl-row {{ display: flex; justify-content: space-between; align-items: baseline; gap: 10px; }}
.nl-dim {{ color: #a3adb8; font-size: 12px; }}
.nl-note {{ color: {GOLD}; font-size: 12px; line-height: 1.4; margin-top: 8px; }}
.nl-kicker {{ font-size: 12px; font-weight: 600; letter-spacing: .08em; text-transform: uppercase; color: #c9d2db; }}
.nl-bar {{ display: flex; height: 8px; border-radius: 4px; overflow: hidden; background: {BLUE}; margin: 10px 0 6px; }}
.nl-hero {{ display: flex; flex-wrap: wrap; align-items: center; gap: 24px; padding: 20px 24px; border-radius: 16px; }}
.nl-stats {{ display: flex; flex-wrap: wrap; gap: 28px; }}
.nl-prop {{ display: grid; gap: 6px 16px; align-items: center; margin-bottom: 10px; padding: 14px 18px;
  grid-template-columns: minmax(0, 1.5fr) minmax(0, 2fr) 64px 64px 64px; }}
.nl-prop.head {{ background: none; border: 0; padding: 0 18px; margin-bottom: 6px; color: #8b96a2; font-size: 12px; }}
.nl-prop .num {{ text-align: right; font-size: 18px; font-weight: 600; }}
.nl-prop .nl-note {{ grid-column: 1 / -1; margin-top: 0; }}
.nl-pill {{ display: inline-block; padding: 4px 8px; border-radius: 999px; font-size: 12px; font-weight: 600;
  background: {LINE}; color: #c9d2db; }}
.nl-pill.big {{ background: #3a2f1c; color: {GOLD}; }}
.nl-scale {{ position: relative; height: 18px; }}
.nl-scale i {{ position: absolute; display: block; }}
.nl-play {{ display: flex; flex-wrap: wrap; gap: 2px 14px; align-items: baseline; padding: 8px 0; border-bottom: 1px solid {LINE}; }}
.nl-play .when {{ color: #8b96a2; min-width: 84px; }}
.nl-play .score {{ min-width: 110px; }}
.nl-play .what {{ flex: 1; }}
@media (max-width: 640px) {{
  .nl-play .score {{ flex: 1; }}
  .nl-play .what {{ flex: 1 1 100%; order: 3; }}
  .nl-hero {{ padding: 16px 18px; gap: 14px; }}
  .nl-grid.four {{ grid-template-columns: 1fr 1fr; }}
  .nl-grid.small {{ grid-template-columns: 1fr 1fr; }}
  .nl-prop {{ grid-template-columns: 1fr 1fr 1fr; }}
  .nl-prop > :nth-child(1), .nl-prop > :nth-child(2) {{ grid-column: 1 / -1; }}
  .nl-prop.head {{ display: none; }}
  .nl-prop .num {{ text-align: left; }}
  .nl-prop .num::before {{ content: attr(data-label); display: block; font-size: 11px; font-weight: 400; color: #8b96a2; }}
}}
</style>
"""

# ---------- cards ----------


def grid(cards, size=""):
    """Cards side by side, wrapping on narrow screens. size: "" (3 across), "four" or "small"."""
    return f"<div class='nl-grid {size}'>{''.join(cards)}</div>"


def stat_card(label, value, sub=""):
    """One headline number: what it is, the number, and one line of context."""
    return (
        f"<div class='nl-card'><div class='nl-dim'>{esc(label)}</div>"
        f"<div class='nl-big' style='font-size:30px;line-height:1.3'>{esc(value)}</div>"
        f"<div class='nl-dim'>{esc(sub)}</div></div>"
    )


def hero(kicker, title, text, stats, accent):
    """The big tinted card at the top of a page. stats = [(label, value), ...]"""
    nums = "".join(
        f"<div><div class='nl-dim' style='color:#c9d2db'>{esc(k)}</div>"
        f"<div class='nl-big' style='font-size:30px;line-height:1.3'>{esc(v)}</div></div>"
        for k, v in stats
    )
    return (
        f"<section class='nl-hero nl-tint' style='--accent:{accent};color:#e9edf1'><div style='flex:1 1 260px'>"
        f"<div class='nl-kicker'>{esc(kicker)}</div>"
        f"<div class='nl-big' style='font-size:24px;font-weight:600;margin-top:4px'>{esc(title)}</div>"
        f"<div style='font-size:14px;color:#c9d2db;margin-top:4px'>{esc(text)}</div></div>"
        f"<div class='nl-stats'>{nums}</div></section>"
    )


def game_card(away, home, p_home, margin, tip, note=""):
    """
    One upcoming game: the pick, the spread and a win bar (grey = away, blue = home).
    margin is the home team's projected margin.
    """
    fav, p_fav = (home, p_home) if p_home >= 0.5 else (away, 1 - p_home)
    line = spread(abs(margin))
    if line != "Pick'em":  # the win and margin models can disagree in a near coin flip
        line = f"{home if margin > 0 else away} {line}"
    return (
        f"<article class='nl-card'>"
        f"<div class='nl-row nl-dim'><span>{esc(tip)}</span><span>{esc(line)}</span></div>"
        f"<div class='nl-row' style='margin-top:6px'><span class='nl-big' style='font-size:18px;font-weight:600'>"
        f"{esc(away)} <span style='color:#8b96a2;font-weight:500'>at</span> {esc(home)}</span>"
        f"<span style='font-size:14px;font-weight:600'>{esc(fav)} {p_fav:.0%}</span></div>"
        f"<div class='nl-bar' role='img' aria-label='{esc(home)} win chance {p_home:.0%}'>"
        f"<div style='width:{1 - p_home:.1%};background:{MUTED}'></div></div>"
        f"<div class='nl-row nl-dim'><span>{esc(away)} {1 - p_home:.0%}</span><span>{esc(home)} {p_home:.0%}</span></div>"
        + (f"<div class='nl-note'>{esc(note)}</div>" if note else "")
        + "</article>"
    )


def result_card(away, away_pts, home, home_pts):
    """A final score, winner in bold."""

    def side(name, pts, won):
        style = "font-weight:700" if won else "color:#8b96a2"
        return (
            f"<div class='nl-row' style='font-size:15px;{style}'><span>{esc(name)}</span><span>{int(pts)}</span></div>"
        )

    return (
        f"<article class='nl-card'>{side(away, away_pts, away_pts > home_pts)}"
        f"{side(home, home_pts, home_pts > away_pts)}</article>"
    )


# ---------- props ----------

PROP_HEAD = (
    "<div class='nl-prop head'><span>Player</span><span>Line vs. projection</span>"
    "<span style='text-align:right'>Model</span><span style='text-align:right'>Books</span>"
    "<span style='text-align:right'>Gap</span></div>"
)


def prop_row(player, where, line, proj, model, books, note=""):
    """Grey tick = the sportsbook line, blue dot = our projection, then each side's chance of the over."""
    lo, hi = min(line, proj) * 0.75, max(line, proj) * 1.12
    line_x, proj_x = ((v - lo) / (hi - lo) if hi > lo else 0.5 for v in (line, proj))
    gap = round((model - books) * 100)
    return (
        f"<article class='nl-card nl-prop'><div><div style='font-weight:600;font-size:15px'>{esc(player)}</div>"
        f"<div class='nl-dim'>{esc(where)}</div></div>"
        f"<div><div class='nl-scale' role='img' aria-label='Line {line:.1f}, projection {proj:.1f}'>"
        f"<i style='left:0;right:0;top:8px;height:2px;background:{TRACK}'></i>"
        f"<i style='left:{line_x:.1%};top:2px;width:2px;height:14px;background:#a3adb8'></i>"
        f"<i style='left:{proj_x:.1%};top:3px;width:12px;height:12px;margin-left:-6px;border-radius:50%;"
        f"background:{BLUE}'></i></div>"
        f"<div class='nl-row nl-dim'><span>Line {line:.1f}</span>"
        f"<span style='color:#e9edf1;font-weight:600'>Projection {proj:.1f}</span></div></div>"
        f"<div class='num nl-big' data-label='Model'>{model:.0%}</div>"
        f"<div class='num nl-big' data-label='Books' style='color:#c9d2db'>{books:.0%}</div>"
        f"<div class='num' data-label='Gap'><span class='nl-pill{' big' if abs(gap) >= 10 else ''}'>{gap:+d}%</span></div>"
        + (f"<div class='nl-note'>{esc(note)}</div>" if note else "")
        + "</article>"
    )


def trade_card(day, sides):
    """One trade: who got what. sides = [(team, [(what, small text), ...]), ...]"""
    blocks = "".join(
        f"<div style='padding:8px 0 4px;border-top:1px solid {LINE}'><span class='nl-dim'>{esc(team)} get</span>"
        + "".join(f"<div>{esc(what)} <span class='nl-dim'>{esc(small)}</span></div>" for what, small in got)
        + "</div>"
        for team, got in sides
    )
    return f"<div class='nl-card'><div style='font-weight:600;margin-bottom:8px'>{esc(day)}</div>{blocks}</div>"


def list_card(title, rows):
    """A short ranked list. rows = [(name, small text, value), ...]"""
    items = "".join(
        f"<div class='nl-row' style='padding:5px 0;border-top:1px solid {LINE}'><span>{esc(name)} "
        f"<span class='nl-dim'>{esc(small)}</span></span><span style='font-weight:600'>{esc(value)}</span></div>"
        for name, small, value in rows
    )
    return f"<div class='nl-card'><div style='font-weight:600;margin-bottom:8px'>{esc(title)}</div>{items}</div>"
