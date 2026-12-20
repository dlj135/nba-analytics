"""
court_net.py - the court reader for video.py: a network that finds 33 fixed markings in a broadcast picture.

It's torchvision's ready-made DeepLabV3, retrained: for every marking it paints a "heat" picture, hottest where the
marking is. Taught on 850 labeled NBA frames (see video.py). Needs the video setup, not the app's.

    data/video/venv/Scripts/python video.py learn
"""

import json
import random
import time

import cv2
import numpy as np
import torch
from torch.nn.functional import binary_cross_entropy_with_logits, pad
from torch.utils.data import DataLoader, Dataset
from torchvision.models.segmentation import deeplabv3_resnet50

from video import COURT, COURT_MODEL, FEET, HIGH, MARKS, SURE, WIDE, floor_from_marks, to_feet

CELL = 8  # one heat cell = 8 x 8 pixels
SPREAD = 1.5  # how wide each hot spot is, in cells
# the same marking in a mirrored picture: left and right ends swap
MIRROR = [int(np.argmin(np.hypot(*(FEET - [94 - x, y]).T))) for x, y in FEET]
# whole matchups held back, so it's graded on arenas and games it never saw
PICK_BY = ("indiana-pacers-milwaukee", "oklahoma-city-thunder-memphis")
GRADE_ON = ("new-york-knicks-detroit", "denver-nuggets-los")


def labeled(part):
    """[(picture, its markings as x, y, visible)], for part = teach, pick or grade."""
    rows = []
    for file in sorted(COURT.glob("*/images/*")):
        is_in = "pick" if file.name.startswith(PICK_BY) else "grade" if file.name.startswith(GRADE_ON) else "teach"
        if is_in != part:
            continue
        for line in (file.parent.parent / "labels" / f"{file.stem}.txt").read_text().splitlines():
            marks = np.array(line.split(), dtype=float)[5:].reshape(-1, 3)[list(MARKS)]
            seen = marks[:, 2] > 0
            if seen.sum() >= 4 and np.ptp(marks[seen, 0]) > 0.1:  # one label is a stray click
                rows.append((file, marks))
    return rows


def prepare(picture):
    """An OpenCV picture, already WIDE x HIGH, the way the network wants it."""
    x = (picture[:, :, ::-1].astype(np.float32) / 255 - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]
    return torch.tensor(x.transpose(2, 0, 1), dtype=torch.float32)


class Court(Dataset):
    def __init__(self, part):
        self.rows, self.vary = labeled(part), part == "teach"

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        file, marks = self.rows[i]
        picture, seen = cv2.imread(str(file)), marks[:, 2] > 0
        high, wide = picture.shape[:2]
        spots = marks[:, :2] * [wide, high]
        move = np.diag([WIDE / wide, HIGH / high, 1.0])
        if self.vary:  # zoom, shift, tilt and mirror, so 850 frames count for many more
            zoom, tilt = random.uniform(0.75, 1.35), np.deg2rad(random.uniform(-3, 3))
            c, s = np.cos(tilt) * zoom, np.sin(tilt) * zoom
            x, y = WIDE * (0.5 + random.uniform(-0.2, 0.2)), HIGH * (0.5 + random.uniform(-0.2, 0.2))
            to_middle = np.array([[1, 0, -WIDE / 2], [0, 1, -HIGH / 2], [0, 0, 1.0]])
            move = np.array([[c, -s, x], [s, c, y], [0, 0, 1.0]]) @ to_middle @ move
            if random.random() < 0.5:
                move = np.array([[-1, 0, WIDE - 1], [0, 1, 0], [0, 0, 1.0]]) @ move
                spots, seen = spots[MIRROR], seen[MIRROR]
        picture = cv2.warpAffine(picture, move[:2], (WIDE, HIGH), flags=cv2.INTER_AREA)
        spots = (np.c_[spots, np.ones(len(spots))] @ move.T)[:, :2]
        seen = seen & (spots >= 0).all(1) & (spots < [WIDE, HIGH]).all(1)
        if self.vary:  # light, color and sharpness differ by arena and by year
            x = picture.astype(np.float32) * random.uniform(0.6, 1.4)
            x = np.clip((x - 128) * random.uniform(0.7, 1.3) + 128 + np.random.uniform(-20, 20, 3), 0, 255)
            picture = x.astype(np.uint8)
            if random.random() < 0.4:
                picture = cv2.GaussianBlur(picture, (0, 0), random.uniform(0.5, 2))
        rows, cols = np.mgrid[: HIGH // CELL, : WIDE // CELL]
        at = spots / CELL - 0.5
        away = (cols[None] - at[:, 0, None, None]) ** 2 + (rows[None] - at[:, 1, None, None]) ** 2
        heat = np.exp(-away / (2 * SPREAD**2)) * seen[:, None, None]
        return prepare(picture), torch.tensor(heat, dtype=torch.float32), torch.tensor(np.c_[spots, seen])


class CourtNet(torch.nn.Module):
    def __init__(self, fresh=False):
        super().__init__()
        net = deeplabv3_resnet50(weights="DEFAULT" if fresh else None, weights_backbone=None, aux_loss=True)
        self.b, self.c = net.backbone, net.classifier
        self.c[-1] = torch.nn.Conv2d(256, len(FEET), 1)
        torch.nn.init.constant_(self.c[-1].bias, -4.0)  # start out saying "nothing here"

    def forward(self, x):
        return self.c(self.b(x)["out"])


def load():
    net = CourtNet()
    net.load_state_dict(torch.load(COURT_MODEL, map_location="cpu", weights_only=True))
    return net.cuda().eval()


def peaks(heat):
    """Hottest place for each marking: x, y (pixels at WIDE x HIGH) and how sure. Finer than one cell."""
    n, marks, _, cols = heat.shape
    sure, at = heat.reshape(n, marks, -1).max(-1)
    y, x = at // cols, at % cols
    near = torch.arange(-2, 3, device=heat.device)
    a = torch.arange(n, device=heat.device)[:, None, None, None]
    b = torch.arange(marks, device=heat.device)[None, :, None, None]
    around = pad(heat, (2, 2, 2, 2))[a, b, y[..., None, None] + 2 + near[:, None], x[..., None, None] + 2 + near]
    total = around.sum((-1, -2)).clamp(min=1e-6)
    x = x + (around * near).sum((-1, -2)) / total
    y = y + (around * near[:, None]).sum((-1, -2)) / total
    return torch.stack([(x + 0.5) * CELL, (y + 0.5) * CELL, sure], -1)


def grade(net, part):
    """How far off a spot on the floor is, in feet, against the floor worked out from the hand-made labels."""
    net.eval()
    off, hit, real, said = [], 0, 0, 0
    grid = np.array([[x, y] for x in np.linspace(0.1, 0.9, 9) * WIDE for y in np.linspace(0.35, 0.85, 6) * HIGH])
    with torch.no_grad(), torch.autocast("cuda"):
        for x, _, marks in DataLoader(Court(part), 8, num_workers=2):
            found = peaks(net(x.cuda()).float().sigmoid()).cpu().numpy()
            for f, m in zip(found, marks.numpy()):
                sure, seen = f[:, 2] >= SURE, m[:, 2] > 0
                hit, real, said = hit + (sure & seen).sum(), real + seen.sum(), said + sure.sum()
                true, _ = cv2.findHomography(m[seen, :2], FEET[seen], 0)
                ours = floor_from_marks(f[sure, :2], FEET[sure])
                spots = to_feet(true, grid)
                inside = (spots > 0).all(1) & (spots < [94, 50]).all(1)
                if ours is None or not inside.any():
                    off.append(np.nan)
                else:
                    off.append(np.median(np.hypot(*(to_feet(ours, grid) - spots)[inside].T)))
    off = np.array(off)
    return {
        "frames": len(off),
        "couldn't read": int(np.isnan(off).sum()),
        "feet off, typical frame": round(float(np.nanmedian(off)), 2),
        "feet off, worst tenth starts at": round(float(np.nanquantile(off, 0.9)), 2),
        "markings found": round(hit / real, 3),
        "markings that were real": round(hit / said, 3),
    }


def learn(rounds=40):
    torch.manual_seed(0)
    random.seed(0)
    np.random.seed(0)
    teach = DataLoader(Court("teach"), 4, shuffle=True, drop_last=True, num_workers=5, persistent_workers=True)
    net = CourtNet(fresh=True).cuda()
    step = torch.optim.AdamW([{"params": net.b.parameters()}, {"params": net.c.parameters()}], weight_decay=1e-4)
    pace = torch.optim.lr_scheduler.OneCycleLR(step, [2e-4, 1e-3], total_steps=rounds * len(teach), pct_start=0.1)
    scale = torch.amp.GradScaler("cuda")
    for n in range(rounds):
        net.train()
        for part in net.b.modules():  # 4 pictures at a time is too few to redo these averages
            if isinstance(part, torch.nn.BatchNorm2d):
                part.eval()
        start, total = time.time(), 0.0
        for x, heat, _ in teach:
            x, heat = x.cuda(), heat.cuda()
            with torch.autocast("cuda"):
                out = net(x)
            out = out.float()
            wrong = (out.sigmoid() - heat).abs() ** 1.5  # look hardest at what's still wrong
            loss = (binary_cross_entropy_with_logits(out, heat, reduction="none") * wrong).sum((2, 3)).mean()
            step.zero_grad()
            scale.scale(loss).backward()
            scale.step(step)
            scale.update()
            pace.step()
            total += loss.item()
        print(f"round {n + 1}: {total / len(teach):.3f}, {time.time() - start:.0f}s", flush=True)
        if n % 5 == 4:
            print("   ", grade(net, "pick"), flush=True)
    torch.save(net.state_dict(), COURT_MODEL)
    report = grade(net, "grade")
    print("On games it never saw:", json.dumps(report))
