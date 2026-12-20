"""
video.py - find and follow players in broadcast footage. First test run, separate from the app.

It has its own Python setup, because it needs big graphics-card packages the app doesn't:
    python -m venv data/video/venv
    data/video/venv/Scripts/python -m pip install -r requirements-video.txt      (see the note in that file)
    data/video/venv/Scripts/python video.py get       download the clips and the player finder (about 13 GB passes through)
    data/video/venv/Scripts/python video.py find      find the players in every clip (graphics card)
    data/video/venv/Scripts/python video.py learn     teach the court reader (graphics card, once)
    data/video/venv/Scripts/python video.py court     read the court in every NBA clip (graphics card)
    data/video/venv/Scripts/python video.py draw      a video of one NBA clip next to a 2D court
    data/video/venv/Scripts/python video.py score     compare with the players people marked by hand

Where things come from (all kept in data/video/, which never goes to GitHub):
  clips/    SportsMOT, real broadcast possessions with every player marked by hand. CC BY-NC 4.0: private,
            non-commercial use only. One folder per clip: img1/*.jpg and gt/gt.txt.
  court/    850 NBA broadcast frames with the court markings labeled, by a Roboflow user. CC BY 4.0.
  models/   court.pth is made by the learn step. The other one is E-BARD's RF-DETR player / referee / ball / hoop finder. CC BY 4.0, credit Gabriele Giudici.
"""

import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

VIDEO = Path(__file__).parent / "data" / "video"
CLIPS = VIDEO / "clips"
OUT = VIDEO / "out"
FINDER = VIDEO / "models" / "checkpoint_best_total.pth"
COURT = VIDEO / "court"
COURT_MODEL = VIDEO / "models" / "court.pth"
KINDS = ["ball", "hoop", "player", "referee"]  # the finder's classes, in its order
PLAYER = KINDS.index("player")
NBA_CLIPS = ("v_2j7kLB-vEEk", "v_4LXTUim5anY")  # Heat at Warriors, Lakers at Pelicans; the others are FIBA and college
FPS = 25


HUB = "https://huggingface.co"
SPORTSMOT = f"{HUB}/datasets/MCG-NJU/SportsMOT/resolve/main"
EBARD = f"{HUB}/GabrieleGiudici/E-BARD-detection-models/resolve/main"
COURT_LABELS = "datasets/koppolusameer/basketball-keypoint-detection-yolov8"


def get():
    """Stream the SportsMOT archives and keep only the basketball clips. Then the player finder and the court labels."""
    import tarfile
    from urllib.request import urlopen

    basketball = set(urlopen(f"{SPORTSMOT}/splits_txt/basketball.txt").read().decode().split())
    for part in ("val", "train"):  # the test part has no hand-made marks
        with tarfile.open(fileobj=urlopen(f"{SPORTSMOT}/dataset/{part}.tar"), mode="r|") as archive:
            for item in archive:
                _, *path = item.name.split("/")
                if item.isfile() and path and path[0] in basketball and ".." not in path and path[-1][:2] != "._":
                    target = CLIPS.joinpath(*path)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(archive.extractfile(item).read())
    FINDER.parent.mkdir(parents=True, exist_ok=True)
    FINDER.write_bytes(urlopen(f"{EBARD}/BODD_rf-detr-nano_0000/{FINDER.name}").read())
    get_court_labels()


def get_court_labels():
    """The labeled NBA frames the court reader learns from. Skips files already here."""
    from concurrent.futures import ThreadPoolExecutor
    from urllib.parse import quote
    from urllib.request import urlopen

    def fetch(name):
        target = COURT / name
        if ".." not in name and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(urlopen(f"{HUB}/{COURT_LABELS}/resolve/main/{quote(name)}").read())

    names = [f["rfilename"] for f in json.load(urlopen(f"{HUB}/api/{COURT_LABELS}"))["siblings"]]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(fetch, names))
    return len(names)


def frames(clip):
    return sorted((CLIPS / clip / "img1").glob("*.jpg"))


def clips(only_nba=False):
    names = sorted(p.name for p in CLIPS.iterdir() if (p / "gt" / "gt.txt").exists())
    return [c for c in names if c.startswith(NBA_CLIPS)] if only_nba else names


# ---------- step 1: find everyone in each frame ----------


def find(clip, model, batch=8, keep=0.1):
    """Every box in every frame, saved to out/<clip>/boxes.npz: frame, x1, y1, x2, y2, score, kind."""
    import cv2

    files, rows = frames(clip), []
    start = time.time()
    for i in range(0, len(files), batch):
        images = [cv2.cvtColor(cv2.imread(str(f)), cv2.COLOR_BGR2RGB) for f in files[i : i + batch]]
        found = model.predict(images, threshold=keep)
        for j, d in enumerate(found if isinstance(found, list) else [found]):
            for box, score, kind in zip(d.xyxy, d.confidence, d.class_id):
                rows.append([i + j + 1, *box, score, kind])
    (OUT / clip).mkdir(parents=True, exist_ok=True)
    np.savez_compressed(OUT / clip / "boxes.npz", boxes=np.array(rows, dtype=np.float32))
    return len(files), time.time() - start


def load_boxes(clip):
    return np.load(OUT / clip / "boxes.npz")["boxes"]


# ---------- step 2: follow each player from frame to frame ----------


def follow(clip, min_score=0.1, **settings):
    """Give every player one number for the whole clip. Returns rows: frame, id, x1, y1, x2, y2."""
    import cv2
    import supervision as sv
    from trackers import BoTSORTTracker

    boxes = load_boxes(clip)
    boxes = boxes[(boxes[:, 6] == PLAYER) & (boxes[:, 5] >= min_score)]
    # the camera pans, so the tracker also looks at the picture to cancel the camera's own movement
    # (settings picked on the FIBA and college clips, so the NBA ones are a fair test)
    picked = {"lost_track_buffer": 100, "track_activation_threshold": 0.5, "minimum_iou_threshold_first_assoc": 0.1}
    tracker = BoTSORTTracker(**{"frame_rate": FPS, **picked, **settings})
    rows = []
    for n, file in enumerate(frames(clip), start=1):
        b = boxes[boxes[:, 0] == n]
        seen = sv.Detections(xyxy=b[:, 1:5], confidence=b[:, 5], class_id=b[:, 6].astype(int))
        for box, who in zip(*(lambda d: (d.xyxy, d.tracker_id))(tracker.update(seen, cv2.imread(str(file))))):
            if who is not None and who >= 0:
                rows.append([n, who, *box])
    return np.array(rows, dtype=np.float32).reshape(-1, 6)


# ---------- step 3: where on the court is that? ----------
# A small network finds 33 fixed markings. Four or more of them, not in one line, fix the whole floor (a homography):
# after that any spot on the floor in the picture can be turned into feet.

MARKS = {  # the labels' own numbers -> feet: 94 long, 50 wide, (0, 0) = far left corner as seen on TV
    **{0: (0, 0), 1: (0, 3), 3: (0, 17), 4: (0, 33), 6: (0, 47), 7: (0, 50), 8: (5.25, 25), 9: (14, 3), 11: (14, 47)},
    **{12: (19, 17), 13: (19, 25), 14: (19, 33), 16: (28, 0), 17: (29, 25), 18: (28, 50)},
    **{20: (47, 0), 22: (47, 25), 24: (47, 50)},
    **{26: (66, 0), 27: (65, 25), 28: (66, 50), 29: (75, 17), 30: (75, 25), 31: (75, 33), 32: (80, 3), 33: (80, 47)},
    **{34: (88.75, 25), 35: (94, 0), 36: (94, 3), 38: (94, 17), 39: (94, 33), 41: (94, 47), 42: (94, 50)},
}
FEET = np.array(list(MARKS.values()), dtype=float)
WIDE, HIGH = 960, 544  # the picture size the court reader works at
SURE = 0.3  # how sure it has to be about a marking


def floor_from_marks(spots, feet, miss=1.5):
    """The homography from picture to feet, or None if the markings don't agree with each other."""
    import cv2

    if len(spots) < 5:
        return None
    H, agree = cv2.findHomography(spots.astype(float), feet, cv2.RANSAC, miss)
    if H is None or agree.sum() < 5 or np.ptp(feet[agree[:, 0] > 0], axis=0).min() < 10:
        return None
    return H


def to_feet(H, spots):
    import cv2

    return cv2.perspectiveTransform(np.asarray(spots, dtype=float).reshape(1, -1, 2), H)[0]


def read_court(clip, net):
    """Every marking in every frame: array of frame x marking x (x, y, how sure), in the clip's own pixels."""
    import cv2
    import torch

    from court_net import peaks, prepare

    files, out = frames(clip), []
    for i in range(0, len(files), 8):
        images = [cv2.imread(str(f)) for f in files[i : i + 8]]
        high, wide = images[0].shape[:2]
        batch = torch.stack([prepare(cv2.resize(m, (WIDE, HIGH), interpolation=cv2.INTER_AREA)) for m in images])
        with torch.no_grad(), torch.autocast("cuda"):
            found = peaks(net(batch.cuda()).float().sigmoid()).cpu().numpy()
        out.append(found * [wide / WIDE, high / HIGH, 1])
    return np.concatenate(out)


def floors(marks, window=4):
    """
    One homography per frame. Each marking is first steadied over the frames around it (a straight line through
    them, because the camera pans), so the floor doesn't shake. None where the court can't be read.
    """
    out = []
    for n in range(len(marks)):
        near = np.arange(max(0, n - window), min(len(marks), n + window + 1))
        spots, feet = [], []
        for k in range(len(FEET)):
            m = marks[near, k]
            ok = m[:, 2] >= SURE
            if ok.sum() < 3:
                continue
            middle = np.median(m[ok, :2], axis=0)
            ok &= np.hypot(*(m[:, :2] - middle).T) < 60  # a marking can't jump
            if ok.sum() < 3:
                continue
            line = np.polyfit(near[ok] - n, m[ok, :2], 1)
            spots.append(line[1])
            feet.append(FEET[k])
        out.append(floor_from_marks(np.array(spots), np.array(feet)))
    return out


# ---------- step 4: which team? ----------


def jersey(picture, box):
    """Two numbers for the color of a jersey (Lab, so light and dark count too): the middle of the chest, no arms."""
    import cv2

    x1, y1, x2, y2 = box
    wide, high = x2 - x1, y2 - y1
    top, left = max(int(y1 + 0.2 * high), 0), max(int(x1 + 0.3 * wide), 0)
    chest = picture[top : int(y1 + 0.45 * high), left : int(x2 - 0.3 * wide)]
    if chest.size < 30:
        return np.full(3, np.nan)
    return np.median(cv2.cvtColor(chest, cv2.COLOR_BGR2LAB).reshape(-1, 3), axis=0)


def teams(clip, boxes):
    """0 or 1 for every box: the two jersey colors in the clip. Also how clearly: 0 = could be either, 1 = no doubt."""
    import cv2
    from scipy.cluster.vq import kmeans2

    files, color = frames(clip), np.full((len(boxes), 3), np.nan)
    for n in np.unique(boxes[:, 0]).astype(int):
        picture = cv2.imread(str(files[n - 1]))
        for i in np.flatnonzero(boxes[:, 0] == n):
            color[i] = jersey(picture, boxes[i, 1:5])
    known = ~np.isnan(color[:, 0])
    centers, _ = kmeans2(color[known], 2, seed=0, minit="++")
    away = np.linalg.norm(color[:, None] - centers[None], axis=2)
    clear = np.abs(away[:, 0] - away[:, 1]) / np.linalg.norm(centers[0] - centers[1])
    return np.where(known, away.argmin(1), -1), np.nan_to_num(clear)


# ---------- step 5: follow players on the court instead of in the picture ----------


def follow_on_court(boxes, spots, team, clear, reach=2.5, memory=75, color=5.0, smooth=0.5):
    """
    Same job as follow(), but in feet, so a moving camera doesn't matter, and knowing it's five a side.

    boxes  frame, x1, y1, x2, y2, score, kind      spots  where each one stands, in feet (nan = unknown)
    team   0 or 1 by jersey color                  clear  how sure the color is, 0 to 1
    Each frame, players and boxes are paired up the cheapest way: feet apart, plus up to `color` feet for the
    wrong jersey. A player nobody saw for a while can be further off. Returns frame, id, x1, y1, x2, y2, x, y, team.
    """
    from scipy.optimize import linear_sum_assignment

    players, rows = [], []
    for n in range(1, int(boxes[:, 0].max()) + 1):
        here = np.flatnonzero((boxes[:, 0] == n) & ~np.isnan(spots[:, 0]))
        lean = np.where(team[here] == 1, 1.0, -1.0) * clear[here] * (team[here] >= 0)  # -1 = team 0, 1 = team 1
        players = [p for p in players if n - p["seen"] <= memory]
        if players and len(here):
            gone = np.array([n - p["seen"] for p in players])
            guess = np.array([p["at"] + p["speed"] * min(g, 12) for p, g in zip(players, gone)])
            vote = np.array([np.clip(p["vote"], -1, 1) for p in players])
            feet = np.linalg.norm(guess[:, None] - spots[here][None], axis=2)
            cost = feet + color * np.clip(-vote[:, None] * lean[None], 0, 1)
            limit = np.minimum(reach + 0.35 * gone, 15)[:, None]
            cost = np.where(cost <= limit, cost / limit, 1e6)
            a, b = linear_sum_assignment(cost)
            paired = [(i, j) for i, j in zip(a, b) if cost[i, j] < 1e6]
        else:
            paired = []
        for i, j in paired:
            p, k = players[i], here[j]
            moved = (spots[k] - p["at"]) / (n - p["seen"])
            p["speed"] = np.clip(0.8 * p["speed"] + 0.2 * moved, -1, 1)  # 1 foot a frame is already a dead sprint
            p["at"] = p["at"] + (spots[k] - p["at"]) * (smooth if n - p["seen"] == 1 else 1)
            p["vote"] = np.clip(p["vote"] + 0.1 * lean[j], -2, 2)
            p["seen"], p["times"] = n, p["times"] + 1
            rows.append([n, p["id"], *boxes[k, 1:5], *spots[k], p["vote"] > 0])
        for j in set(range(len(here))) - {j for _, j in paired}:
            k = here[j]
            if boxes[k, 5] < 0.5:
                continue
            mates = [p for p in players if p["vote"] * lean[j] > 0 and p["times"] > 10]
            lost = [p for p in mates if p["seen"] < n]
            if len(mates) >= 5 and lost:  # his team is complete, so he's one of the players we lost
                p = min(lost, key=lambda p: np.linalg.norm(p["at"] - spots[k]))
                p["at"], p["speed"], p["seen"] = spots[k], np.zeros(2), n
            elif len(mates) >= 5:
                continue
            else:
                new = 1 + max((q["id"] for q in players), default=0) if not rows else int(max(x[1] for x in rows)) + 1
                p = {"id": new, "at": spots[k], "speed": np.zeros(2), "vote": 0.3 * lean[j], "seen": n, "times": 1}
                players.append(p)
            rows.append([n, p["id"], *boxes[k, 1:5], *spots[k], p["vote"] > 0])
    return np.array(rows, dtype=np.float32).reshape(-1, 9)


def standing(boxes, floor):
    """Where each box's feet are on the court: the middle of its bottom edge, in feet. nan off the court or unknown."""
    spots = np.full((len(boxes), 2), np.nan)
    for n in np.unique(boxes[:, 0]).astype(int):
        H, here = floor[n - 1], boxes[:, 0] == n
        if H is not None:
            b = boxes[here]
            spots[here] = to_feet(H, np.c_[(b[:, 1] + b[:, 3]) / 2, b[:, 4]])
    off = (spots[:, 0] < -4) | (spots[:, 0] > 98) | (spots[:, 1] < -4) | (spots[:, 1] > 54)  # a bit of give: inbounds
    spots[off] = np.nan
    return spots


def place(clip, **settings):
    """Every player in the clip, on the court: saved to out/<clip>/players.npz (see follow_on_court)."""
    boxes = load_boxes(clip)
    boxes = boxes[(boxes[:, 6] == PLAYER) & (boxes[:, 5] >= 0.3)]
    spots = standing(boxes, floors(np.load(OUT / clip / "marks.npz")["marks"]))
    players = follow_on_court(boxes, spots, *teams(clip, boxes), **settings)
    np.savez_compressed(OUT / clip / "players.npz", players=players)
    return players


# ---------- step 6: see it ----------

TEAM_COLORS = ((80, 200, 255), (255, 120, 80))  # OpenCV order: blue, green, red
DOT = 10  # pixels per foot on the 2D court


def blank_court():
    """An empty 2D court, 94 x 50 feet."""
    import cv2

    pic, line = np.full((54 * DOT, 98 * DOT, 3), (32, 26, 20), np.uint8), (150, 140, 130)

    def px(x, y):
        return round((x + 2) * DOT), round((y + 2) * DOT)

    cv2.rectangle(pic, px(0, 0), px(94, 50), line, 2)
    cv2.line(pic, px(47, 0), px(47, 50), line, 2)
    cv2.circle(pic, px(47, 25), 6 * DOT, line, 2)
    bend = np.linspace(-1, 1, 60) * np.arcsin(22 / 23.75)  # from one corner three line to the other
    for side in (0, 94):
        turn = 1 if side == 0 else -1
        rim = side + turn * 5.25
        cv2.rectangle(pic, px(side, 17), px(side + turn * 19, 33), line, 2)
        cv2.circle(pic, px(side + turn * 19, 25), 6 * DOT, line, 1)
        cv2.circle(pic, px(rim, 25), int(0.75 * DOT), (60, 120, 255), 2)
        for y in (3, 47):
            cv2.line(pic, px(side, y), px(side + turn * 14, y), line, 2)
        arc = [px(rim + turn * 23.75 * np.cos(a), 25 + 23.75 * np.sin(a)) for a in bend]
        cv2.polylines(pic, [np.array(arc, np.int32)], False, line, 2)
    return pic


def draw(clip, every=1):
    """out/<clip>/<clip>.mp4: the clip on top, the same moment on a 2D court below."""
    import cv2

    players, court = np.load(OUT / clip / "players.npz")["players"], blank_court()
    low = court.shape[0] * 1280 // court.shape[1]
    target = OUT / clip / f"{clip}.mp4"
    film = cv2.VideoWriter(str(target), cv2.VideoWriter_fourcc(*"mp4v"), FPS / every, (1280, 720 + low))
    for n, file in enumerate(frames(clip), start=1):
        if n % every:
            continue
        top, below = cv2.resize(cv2.imread(str(file)), (1280, 720)), court.copy()
        for _, who, x1, y1, x2, y2, x, y, side in players[players[:, 0] == n]:
            color = TEAM_COLORS[int(side)]
            cv2.rectangle(top, (int(x1), int(y1)), (int(x2), int(y2)), color, 2)
            cv2.putText(top, f"{who:.0f}", (int(x1), int(y1) - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
            at = (round((x + 2) * DOT), round((y + 2) * DOT))
            cv2.circle(below, at, 13, color, -1)
            cv2.putText(below, f"{who:.0f}", (at[0] - 9, at[1] + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 2)
        film.write(np.vstack([top, cv2.resize(below, (1280, low))]))
    film.release()
    return target


# ---------- step 7: how good is it? ----------


def truth(clip):
    """The hand-made marks: frame, id, x1, y1, x2, y2."""
    t = np.loadtxt(CLIPS / clip / "gt" / "gt.txt", delimiter=",")[:, :6]
    t[:, 4:6] += t[:, 2:4]
    return t


def overlap(a, b):
    """How much each box in a overlaps each box in b, 0 to 1."""
    top_left, bottom_right = np.maximum(a[:, None, :2], b[None, :, :2]), np.minimum(a[:, None, 2:], b[None, :, 2:])
    shared = np.clip(bottom_right - top_left, 0, None).prod(2)
    size_a, size_b = (a[:, 2:] - a[:, :2]).prod(1), (b[:, 2:] - b[:, :2]).prod(1)
    return shared / (size_a[:, None] + size_b[None] - shared)


def score_finding(clip, min_score=0.5):
    """Of the players marked by hand, how many were found; and of the boxes, how many were really a player."""
    from scipy.optimize import linear_sum_assignment

    real, boxes = truth(clip), load_boxes(clip)
    boxes = boxes[(boxes[:, 6] == PLAYER) & (boxes[:, 5] >= min_score)]
    hits = 0
    for n in range(1, len(frames(clip)) + 1):
        r, b = real[real[:, 0] == n][:, 2:], boxes[boxes[:, 0] == n][:, 1:5]
        if len(r) and len(b):
            match = overlap(r, b)
            hits += (match[linear_sum_assignment(-match)] >= 0.5).sum()
    return {"marked": len(real), "boxes": len(boxes), "hits": int(hits)}


def score_following(clip, tracks):
    """Standard tracking scores: IDF1 = share of the time each player keeps the right number; switches = mix-ups."""
    import motmetrics as mm

    real, book = truth(clip), mm.MOTAccumulator(auto_id=True)
    for n in range(1, len(frames(clip)) + 1):
        r, t = real[real[:, 0] == n], tracks[tracks[:, 0] == n]
        far = 1 - overlap(r[:, 2:], t[:, 2:]) if len(r) and len(t) else np.empty((len(r), len(t)))
        book.update(r[:, 1].astype(int), t[:, 1].astype(int), np.where(far <= 0.5, far, np.nan))
    s = mm.metrics.create().compute(book, metrics=["idf1", "mota", "num_switches", "num_unique_objects"])
    return s.iloc[0].to_dict() | {"numbers_used": len(np.unique(tracks[:, 1]))}


def score(clip):
    tracks = follow(clip)
    np.savez_compressed(OUT / clip / "tracks.npz", tracks=tracks)
    return score_finding(clip) | score_following(clip, tracks)


def main(step, *names):
    if step == "get":
        get()
    elif step == "find":
        from rfdetr import RFDETRNano

        model = RFDETRNano.from_checkpoint(str(FINDER))
        for clip in clips():
            n, secs = find(clip, model)
            print(f"{clip}: {n} frames, {n / secs:.0f} a second", flush=True)
    elif step == "learn":
        import court_net

        court_net.learn()
    elif step == "court":
        import court_net

        net = court_net.load()
        for clip in clips(only_nba=True):
            marks = read_court(clip, net)
            np.savez_compressed(OUT / clip / "marks.npz", marks=marks)
            unread = np.mean([H is None for H in floors(marks)])
            print(f"{clip}: {len(marks)} frames, couldn't read {unread:.1%}", flush=True)
    elif step == "draw":
        for clip in names or clips(only_nba=True)[:1]:
            place(clip)
            print(draw(clip))
    elif step == "score":
        every = clips()
        with ProcessPoolExecutor(4) as pool:
            report = dict(zip(every, pool.map(score, every)))
        for clip, r in report.items():
            print(
                f"{clip}: found {r['hits'] / r['marked']:.1%}, boxes that were players {r['hits'] / r['boxes']:.1%}, "
                f"right number {r['idf1']:.1%} of the time, {r['num_switches']:.0f} mix-ups, "
                f"{r['numbers_used']} numbers for {r['num_unique_objects']:.0f} players"
            )
        for label, group in (
            ("NBA", clips(only_nba=True)),
            ("FIBA and college", set(every) - set(clips(only_nba=True))),
        ):
            rows = [report[c] for c in group]
            total = {k: sum(r[k] for r in rows) for k in ("hits", "marked", "boxes")}
            print(
                f"{label}, {len(rows)} clips: found {total['hits'] / total['marked']:.1%}, "
                f"real {total['hits'] / total['boxes']:.1%}, right number {np.mean([r['idf1'] for r in rows]):.1%}, "
                f"{np.mean([r['num_switches'] for r in rows]):.0f} mix-ups a clip"
            )
        (OUT / "score.json").write_text(json.dumps(report, indent=1, default=float))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(*(sys.argv[1:] or [""]))
