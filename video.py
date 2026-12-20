"""
video.py - find and follow players in broadcast footage. First test run, separate from the app.

It has its own Python setup, because it needs big graphics-card packages the app doesn't:
    python -m venv data/video/venv
    data/video/venv/Scripts/python -m pip install -r requirements-video.txt      (see the note in that file)
    data/video/venv/Scripts/python video.py get       download the clips and the player finder (about 13 GB passes through)
    data/video/venv/Scripts/python video.py find      find the players in every clip (graphics card)
    data/video/venv/Scripts/python video.py score     compare with the players people marked by hand

Where things come from (all kept in data/video/, which never goes to GitHub):
  clips/    SportsMOT, real broadcast possessions with every player marked by hand. CC BY-NC 4.0: private,
            non-commercial use only. One folder per clip: img1/*.jpg and gt/gt.txt.
  models/   E-BARD's RF-DETR player / referee / ball / hoop finder. CC BY 4.0, credit Gabriele Giudici.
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
KINDS = ["ball", "hoop", "player", "referee"]  # the finder's classes, in its order
PLAYER = KINDS.index("player")
NBA_CLIPS = ("v_2j7kLB-vEEk", "v_4LXTUim5anY")  # Heat at Warriors, Lakers at Pelicans; the others are FIBA and college
FPS = 25


HUB = "https://huggingface.co"
SPORTSMOT = f"{HUB}/datasets/MCG-NJU/SportsMOT/resolve/main"
EBARD = f"{HUB}/GabrieleGiudici/E-BARD-detection-models/resolve/main"


def get():
    """Stream the SportsMOT archives and keep only the basketball clips. Then the player finder."""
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


# ---------- step 3: how good is it? ----------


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


def main(step):
    if step == "get":
        get()
    elif step == "find":
        from rfdetr import RFDETRNano

        model = RFDETRNano.from_checkpoint(str(FINDER))
        for clip in clips():
            n, secs = find(clip, model)
            print(f"{clip}: {n} frames, {n / secs:.0f} a second", flush=True)
    elif step == "score":
        names = clips()
        with ProcessPoolExecutor(4) as pool:
            report = dict(zip(names, pool.map(score, names)))
        for clip, r in report.items():
            print(
                f"{clip}: found {r['hits'] / r['marked']:.1%}, boxes that were players {r['hits'] / r['boxes']:.1%}, "
                f"right number {r['idf1']:.1%} of the time, {r['num_switches']:.0f} mix-ups, "
                f"{r['numbers_used']} numbers for {r['num_unique_objects']:.0f} players"
            )
        for label, group in (
            ("NBA", clips(only_nba=True)),
            ("FIBA and college", set(names) - set(clips(only_nba=True))),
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
    main(sys.argv[1] if len(sys.argv) > 1 else "")
