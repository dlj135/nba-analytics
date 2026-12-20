"""
spacing.py - what player positions from video say: how spread out an offense is, and how far and fast players move.

Works on the spots video.py puts on the court (feet, 25 a second), so it uses the video setup, not the app's:
    data/video/venv/Scripts/python spacing.py          numbers for every NBA clip, next to the same numbers from
                                                       the players people marked by hand (how much to trust them)
    data/video/venv/Scripts/python spacing.py draw [clip]     the 2D court video with the offense's shape and numbers on it

Half-court play only: frames where everyone seen is in the same half. The offense is the team standing
further from the hoop.
"""

import json
import sys

import numpy as np

from video import DOT, FPS, OUT, TEAM_COLORS, clips, draw, floors, overlap, standing, truth

MPH = 3600 / 5280  # feet a second -> miles an hour
TOO_FAST = 22  # mph. Nobody runs this fast in a game: it's a mistake in the tracking, not a sprint


def unhide(rows, gap=2 * FPS):
    """
    rows: frame, id, x, y, team. A player hidden for up to two seconds gets a straight line between where he was
    last seen and where he came out. Checked against the hand-marked players: longer than that and the errors grow.
    """
    out = [rows]
    for who in np.unique(rows[:, 1]):
        r = rows[rows[:, 1] == who]
        r = r[np.argsort(r[:, 0])]
        for a, b in zip(r[:-1], r[1:]):
            if 1 < b[0] - a[0] <= gap and a[4] == b[4]:
                share = np.arange(1, b[0] - a[0])[:, None] / (b[0] - a[0])
                out.append(a + share * (b - a))
    out = np.concatenate(out)
    out[:, 0] = np.round(out[:, 0])
    return out


def paths(rows, gap=12, smooth=7):
    """
    rows: frame, id, x, y. Returns {id: (first frame, spots)}, one spot a frame, steadied.

    A stretch where a player isn't seen is filled in with a straight line if it's under half a second, otherwise
    his path is cut in two. smooth is in frames: a box edge wobbles a little every frame, and without this the
    wobble counts as running.
    """
    from scipy.ndimage import gaussian_filter1d, median_filter

    out = []
    for who in np.unique(rows[:, 1]):
        r = rows[(rows[:, 1] == who) & ~np.isnan(rows[:, 2])]
        r = r[np.argsort(r[:, 0])]
        for part in np.split(r, np.flatnonzero(np.diff(r[:, 0]) > gap) + 1):
            if len(part) < FPS:  # under a second says nothing about speed
                continue
            at = np.arange(part[0, 0], part[-1, 0] + 1)
            spots = np.c_[np.interp(at, part[:, 0], part[:, 2]), np.interp(at, part[:, 0], part[:, 3])]
            spots = gaussian_filter1d(median_filter(spots, size=(9, 1), mode="nearest"), smooth, axis=0, mode="nearest")
            out.append((who, int(at[0]), spots))
    return out


def movement(rows):
    """How far and fast: feet covered, seconds followed, average mph, and the top speed held for half a second."""
    feet, seconds, fast, every = 0.0, 0.0, [], []
    for _, _, spots in paths(rows):
        speed = np.linalg.norm(np.diff(spots, axis=0), axis=1) * FPS * MPH
        speed = speed[speed < TOO_FAST]
        every.append(speed)
        feet, seconds = feet + speed.sum() / MPH / FPS, seconds + len(speed) / FPS
        held = np.convolve(speed, np.ones(FPS // 2) / (FPS // 2), "valid")
        fast.append(held.max() if len(held) else 0)
    if not seconds:
        return {}
    return {"mph": feet / seconds * MPH, "top mph": max(fast), "seconds": seconds}


def spread(spots, hoop_x):
    """One moment of an offense (five spots in feet): floor covered, distance to the nearest teammate, players behind the line."""
    from scipy.spatial import ConvexHull

    apart = np.linalg.norm(spots[:, None] - spots[None], axis=2) + np.eye(len(spots)) * 1e3
    out = np.linalg.norm(spots - [hoop_x, 25], axis=1) > 23.75
    corner = (np.abs(spots[:, 1] - 25) > 22) & (np.abs(spots[:, 0] - hoop_x) < 8.75)
    return ConvexHull(spots).volume, apart.min(1).mean(), (out | corner).sum()


def possessions(rows):
    """
    rows: frame, id, x, y, team. One row per half-court frame where all five attackers are seen:
    frame, floor covered (square feet), feet to the nearest teammate, players behind the three-point line.
    """
    out = []
    for n in np.unique(rows[:, 0]):
        r = rows[(rows[:, 0] == n) & ~np.isnan(rows[:, 2])]
        left = (r[:, 2] < 47).all()
        if len(r) < 8 or not (left or (r[:, 2] > 47).all()):
            continue
        hoop = 5.25 if left else 88.75
        sides = [r[r[:, 4] == t][:, 2:4] for t in (0, 1)]
        if min(map(len, sides)) < 3:
            continue
        away = [np.linalg.norm(s - [hoop, 25], axis=1).mean() for s in sides]
        attack = sides[int(np.argmax(away))]
        if len(attack) == 5:
            out.append([n, *spread(attack, hoop), int(np.argmax(away))])
    return np.array(out).reshape(-1, 5)


def by_hand(clip, players):
    """The same table as players, but from the boxes people marked. Teams come from our own jersey colors, by majority."""
    real = truth(clip)
    floor = floors(np.load(OUT / clip / "marks.npz")["marks"])
    spots = standing(np.c_[real[:, 0], real[:, 2:6]], floor)
    team = np.full(len(real), np.nan)
    for n in np.unique(players[:, 0]):
        a, b = np.flatnonzero(real[:, 0] == n), players[players[:, 0] == n]
        if len(a) and len(b):
            match = overlap(real[a, 2:6], b[:, 2:6])
            best = match.argmax(1)
            ok = match.max(1) > 0.5
            team[a[ok]] = b[best[ok], 8]
    for who in np.unique(real[:, 1]):
        his = real[:, 1] == who
        team[his] = np.nanmean(team[his]) > 0.5
    return np.c_[real[:, :2], spots, team]


def compare(clip):
    """Our numbers for a clip, and the same from the hand-marked players."""
    players = np.load(OUT / clip / "players.npz")["players"]
    ours, real = players[:, [0, 1, 6, 7, 8]], by_hand(clip, players)
    out = {}
    for name, rows in (("ours", ours), ("by hand", real)):
        p = possessions(unhide(rows) if name == "ours" else rows)
        out[name] = movement(rows) | {
            "share of clip": len(p) / len(np.unique(real[:, 0])),
            **dict(zip(("floor", "nearest", "behind line"), p[:, 1:4].mean(0) if len(p) else [np.nan] * 3)),
        }
    a, b = possessions(unhide(ours)), possessions(real)
    both, i, j = np.intersect1d(a[:, 0], b[:, 0], return_indices=True)
    out["off by"] = np.abs(a[i, 1:4] - b[j, 1:4]).mean(0) if len(both) else np.full(3, np.nan)
    out["both"] = len(both)
    out["same offense"] = (a[i, 4] == b[j, 4]).mean() if len(both) else np.nan
    return out


def overlay(clip):
    """Draws the offense's shape and the spacing numbers on the 2D court, for video.draw."""
    import cv2

    players = np.load(OUT / clip / "players.npz")["players"]
    spots = unhide(players[:, [0, 1, 6, 7, 8]])
    moments = {int(p[0]): p for p in possessions(spots)}

    def extra(court, n):
        if n not in moments:
            return
        _, floor, nearest, behind, side = moments[n]
        here = spots[(spots[:, 0] == n) & (spots[:, 4] == side)]
        shape = cv2.convexHull(((here[:, 2:4] + 2) * DOT).astype(np.int32))
        tint = court.copy()
        cv2.fillPoly(tint, [shape], TEAM_COLORS[int(side)])
        court[:] = cv2.addWeighted(tint, 0.25, court, 0.75, 0)
        text = f"Floor covered {floor:.0f} sq ft   Nearest teammate {nearest:.0f} ft   Behind the line {behind:.0f}"
        cv2.putText(court, text, (30, 558), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (220, 220, 220), 1, cv2.LINE_AA)

    return extra


def main(step="", *names):
    nba = clips(only_nba=True)
    if step == "draw":
        for clip in names or nba[:1]:
            print(draw(clip, overlay(clip)))
        return
    from concurrent.futures import ProcessPoolExecutor

    with ProcessPoolExecutor(5) as pool:
        report = list(pool.map(compare, nba))
    for clip, r in zip(nba, report):
        print(clip)
        for who in ("ours", "by hand"):
            print(f"   {who:8}" + "  ".join(f"{k} {v:.1f}" for k, v in r[who].items() if k != "share of clip"), end="")
            print(f"  ({r[who]['share of clip']:.0%} of the clip)")
        print("   off by  floor {:.0f}, nearest {:.1f}, behind line {:.1f}".format(*r["off by"]), end="")
        print(f", same offense {r['same offense']:.0%}")
    weight = np.array([r["both"] for r in report], dtype=float)
    off = (np.array([r["off by"] for r in report]) * weight[:, None]).sum(0) / weight.sum()
    print(
        f"All {len(nba)} clips, {weight.sum():.0f} moments measured both ways: off by {off[0]:.0f} square feet, "
        f"{off[1]:.1f} ft to the nearest teammate, {off[2]:.1f} players behind the line. "
        f"Speed {np.mean([r['ours']['mph'] for r in report]):.1f} mph, by hand {np.mean([r['by hand']['mph'] for r in report]):.1f}. "
        f"Measured {np.mean([r['ours']['share of clip'] for r in report]):.0%} of a clip, by hand "
        f"{np.mean([r['by hand']['share of clip'] for r in report]):.0%}."
    )
    # for the app's Video lab page, which only reads finished files (it has no video setup)
    (OUT / "spacing.json").write_text(json.dumps(dict(zip(nba, report)), indent=1, default=lambda v: v.tolist()))


if __name__ == "__main__":
    main(*sys.argv[1:])
