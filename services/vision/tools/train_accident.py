"""Train and measure the accident network (ivvsp_vision/accident.py) on real crashes seen by street cameras.

    python services/vision/tools/train_accident.py prepare --data <folder>     # 6 small grey pictures a second, once
    python services/vision/tools/train_accident.py train   --data <folder> [--epochs 24]
    python services/vision/tools/train_accident.py hard    --data <folder> --normal video.mp4 ...   # what still confuses it
    python services/vision/tools/train_accident.py train   --data <folder> --epochs 8 --start services/vision/models/accident.pt --hard
    python services/vision/tools/train_accident.py test    --data <folder> [--normal ...] [--choose-threshold --tuning-normal ...]

<folder> holds the real part of the ACCIDENT benchmark (Picek et al., 2026, arXiv 2604.09819, Kaggle picekl/accident):
``metadata-real.csv`` and ``real/`` with 2,027 clips from public street cameras. Each clip has the time, the place and the
type of its accident. Its licence is CC BY-NC-SA 4.0: weights trained on it are for study and other non-commercial use.
Selling the product needs the authors' permission or another set of videos.

``--normal`` takes videos of ordinary traffic. Ours are the colour videos of AAU RainSnow (Bahnsen and Moeslund, 2018, Kaggle
aalborguniversity/aau-rainsnow, CC BY 4.0): Egensevej, Hjorringvej and Ostre for ``hard``, Hadsundvej and Hobrovej for
``--tuning-normal``, and for ``test`` Hasserisvej, Ringvej, camera 2 of Vehicle-Rear and a video of Liberty Chowk in Lahore.

The clips are split into 72% training, 8% tuning and 20% test. Clips from one video, and clips whose pictures are nearly
the same, always go to the same part. ``test`` measures only the test part, through the same AccidentWatcher that runs
at the cameras, and writes docs/report/results/accident.json.

The limit in models/accident.json is 0.65: on the tuning part it found 56% of the accidents, with one false alarm in 14
minutes at Hadsundvej and Hobrovej. A higher limit found far fewer accidents and did not remove that one until 0.85.
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import pickle
import random
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import numpy as np

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "services" / "vision"))

from ivvsp_vision.accident import CELL, DELAY, GROUPS, RATE, STEP, WEIGHTS, AccidentWatcher, build_net, small_grey  # noqa: E402

RESULTS = REPO / "docs" / "report" / "results" / "accident.json"
OFFSETS = [g + k for g in GROUPS for k in (-1, 0, 1)]       # the pictures around the moment that is judged
SIZE = 256                                                 # training looks at square parts of the picture
CELLS = SIZE // CELL
ALIKE_BITS = 60                                            # of 256: pictures closer than this may be the same place
AFTER_S = 7.0                                              # seconds kept after the accident


# --------------------------------------------------------------------------- data
def read_clips(data: Path) -> list[dict]:
    with open(data / "metadata-real.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["file"] = Path(r["path"]).name
        r["video"] = r["file"].rsplit("_", 1)[0]
        r["at"] = float(r["accident_time"])
        r["box"] = [float(r[k]) for k in ("x1", "y1", "x2", "y2")]
    return rows


def shrink(video: Path, end: float) -> dict:
    """RATE small grey pictures a second, as JPEG, until ``end``."""
    cap, out, k, due = cv2.VideoCapture(str(video)), [], -1, 0.0
    fps, full, size = cap.get(cv2.CAP_PROP_FPS) or 25, None, None
    while cap.grab():
        k += 1
        if k / fps > end:
            break
        if k / fps + 1e-6 < due:
            continue
        due += 1 / RATE
        ok, frame = cap.retrieve()
        if ok:
            g = small_grey(frame)
            full, size = frame.shape[:2], g.shape
            out.append((k / fps, cv2.imencode(".jpg", g, [cv2.IMWRITE_JPEG_QUALITY, 88])[1]))
    return {"size": size, "full": full, "pictures": out}


def fingerprint(clip: dict, at: float) -> np.ndarray:
    k = int(np.argmin([abs(t - at) for t, _ in clip["pictures"]]))
    small = cv2.resize(cv2.imdecode(clip["pictures"][k][1], 0), (17, 16), interpolation=cv2.INTER_AREA).astype(int)
    return (small[:, 1:] > small[:, :-1]).ravel()


def prepare(data: Path) -> None:
    from concurrent.futures import ProcessPoolExecutor
    out = data / "small"
    out.mkdir(exist_ok=True)
    rows = read_clips(data)
    todo = [r for r in rows if not (out / f"{r['file']}.pkl").exists()]
    with ProcessPoolExecutor() as pool:
        jobs = pool.map(shrink, [data / "real" / r["file"] for r in todo], [r["at"] + AFTER_S for r in todo], chunksize=4)
        for r, clip in zip(todo, jobs):
            if clip["pictures"]:
                (out / f"{r['file']}.pkl").write_bytes(pickle.dumps(clip))
    kept = [r for r in rows if (out / f"{r['file']}.pkl").exists()]
    prints = np.array([fingerprint(load(data, r), r["at"]) for r in kept])
    parent = {r["video"]: r["video"] for r in kept}

    def root(v: str) -> str:
        while parent[v] != v:
            v = parent[v]
        return v
    for i in range(len(kept)):
        for j in np.flatnonzero((prints[i + 1:] != prints[i]).sum(1) <= ALIKE_BITS) + i + 1:
            a, b = root(kept[i]["video"]), root(kept[j]["video"])
            if a != b:
                parent[b] = a
    (data / "groups.json").write_text(json.dumps({v: root(v) for v in parent}), encoding="utf-8")
    print(len(kept), "clips,", len({root(v) for v in parent}), "groups")


def load(data: Path, r: dict) -> dict:
    return pickle.loads((data / "small" / f"{r['file']}.pkl").read_bytes())


def split(data: Path) -> dict[str, list[dict]]:
    groups, parts = json.loads((data / "groups.json").read_text(encoding="utf-8")), defaultdict(list)
    for r in read_clips(data):
        if r["video"] in groups:
            n = int(hashlib.md5(("s1" + groups[r["video"]]).encode()).hexdigest(), 16) % 100
            parts["train" if n < 72 else "tune" if n < 80 else "test"].append(r)
    return parts


# --------------------------------------------------------------------------- training
class Samples:
    """Parts of the picture: accidents, and ordinary traffic from the seconds before them, half of it at the same place."""

    def __init__(self, data: Path, rows: list[dict], epoch: int, hard: list[tuple] = ()) -> None:
        rnd = random.Random(epoch)
        self.data, self.epoch = data, epoch
        self.items = [(r, kind) for r in rows for kind in ("accident", "other")]
        if hard:                                           # one in three: what was mistaken for an accident, the worst most often
            self.items += [(h, "hard") for h in rnd.choices(hard, [h[-1] ** 2 for h in hard], k=len(rows))]
        rnd.shuffle(self.items)

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, i: int):
        r, kind = self.items[i]
        rnd = random.Random(self.epoch * 100003 + i)
        if kind == "hard":
            path, moment, x, y, _ = r
            with open(path, "rb") as f:
                clip = pickle.load(f)
            zoom = rnd.uniform(0.6, 1.5)
            m = 0.38 * SIZE * zoom
            x, _ = self.part(clip, moment + rnd.randint(-2, 2), (x + rnd.uniform(-m, m), y + rnd.uniform(-m, m)), zoom, rnd, i)
            return x, np.zeros((CELLS, CELLS), np.float32), np.ones((CELLS, CELLS), np.float32)
        clip = load(self.data, r)
        n, (H, W) = len(clip["pictures"]), clip["size"]
        hit = int(np.argmin([abs(t - r["at"]) for t, _ in clip["pictures"]]))
        x1, y1, x2, y2 = r["box"][0] * W, r["box"][1] * H, r["box"][2] * W, r["box"][3] * H
        gx, gy, big = (x1 + x2) / 2, (y1 + y2) / 2, max(x2 - x1, y2 - y1, 8)
        zoom, place = rnd.uniform(0.6, 1.5), None
        if kind == "accident":
            moment = hit + rnd.randint(-1, 4)
            if big / zoom > 190:
                zoom = big / 190 * rnd.uniform(1, 1.4)
            if big / zoom < 16:
                zoom = big / 16 * rnd.uniform(0.7, 1)
        elif early := hit >= 16 and rnd.random() < 0.8:
            moment = rnd.randint(2, hit - 10)
        else:
            moment = rnd.randint(2, max(2, min(n - 1, hit + 20)))
        if kind == "accident" or (early and rnd.random() < 0.5):
            m = 0.38 * SIZE * zoom
            place = gx + rnd.uniform(-m, m), gy + rnd.uniform(-m, m)
        x, turn = self.part(clip, moment, place, zoom, rnd, i)
        want, counts = np.zeros((CELLS, CELLS), np.float32), np.ones((CELLS, CELLS), np.float32)
        cx, cy = turn @ np.array([gx, gy, 1])
        yy, xx = np.mgrid[:CELLS, :CELLS] * CELL + CELL / 2
        far2 = (xx - cx) ** 2 + (yy - cy) ** 2
        if -1 <= moment - hit <= 4:
            spread = max(12, big / zoom * 0.2)
            want = np.exp(-far2 / (2 * spread ** 2)).astype(np.float32)
            want[far2 < (0.18 * big / zoom) ** 2] = 1
            j = np.unravel_index(far2.argmin(), far2.shape)
            if far2[j] <= 2 * CELL ** 2:
                want[j] = 1
        elif -10 < moment - hit <= 30:                      # just before, and the wreck afterwards: not judged
            counts = (far2 > (big / zoom * 0.9 + 24) ** 2).astype(np.float32)
        return x, want, counts

    @staticmethod
    def part(clip: dict, moment: int, place: tuple | None, zoom: float, rnd: random.Random, seed: int) -> tuple:
        """The square part around ``place`` (None: where something moves), varied a little -> pictures and how it was cut."""
        n, (H, W) = len(clip["pictures"]), clip["size"]
        pictures = [cv2.imdecode(clip["pictures"][min(max(moment + o, 0), n - 1)][1], 0) for o in OFFSETS]
        if place is None:
            rows, cols = H // CELL, W // CELL
            p = (cv2.resize(cv2.absdiff(pictures[4], pictures[7]), (cols, rows), interpolation=cv2.INTER_AREA).ravel() + 0.4) ** 1.7
            j = min(int(np.searchsorted(np.cumsum(p) / p.sum(), rnd.random())), p.size - 1)
            place = j % cols * CELL + CELL / 2, j // cols * CELL + CELL / 2
        turn = cv2.getRotationMatrix2D(place, rnd.uniform(-6, 6), 1 / zoom)
        turn[:, 2] += SIZE / 2 - np.array(place)
        if rnd.random() < 0.5:
            turn = np.array([[-1, 0, SIZE - 1], [0, 1, 0]], float) @ np.r_[turn, [[0, 0, 1]]]
        x = np.stack([cv2.warpAffine(p, turn, (SIZE, SIZE), flags=cv2.INTER_LINEAR, borderValue=114) for p in pictures]).astype(np.float32) / 255
        x = np.clip((x - 0.45) * rnd.uniform(0.7, 1.3) + 0.45 + rnd.uniform(-0.12, 0.12), 0, 1)
        if rnd.random() < 0.2:
            x = np.clip(x + np.random.default_rng(seed).normal(0, 0.04, x.shape).astype(np.float32), 0, 1)
        return x.reshape(len(GROUPS), 3, SIZE, SIZE), turn


def loss_of(scores, want, counts):
    """Every cell counts (focal loss), and the highest score inside and outside the accident counts once more, because the
    alarm depends on the highest score alone."""
    import torch
    from torch.nn.functional import softplus
    scores = scores.float()
    p = torch.sigmoid(scores).clamp(1e-5, 1 - 1e-5)
    hit = (want == 1).float()
    cells, shown = hit.sum((1, 2)), hit.amax((1, 2))
    found = -(hit * (1 - p) ** 2 * p.log()).sum((1, 2)) / cells.clamp(min=1)
    quiet = -((1 - hit) * counts * (1 - want) ** 4 * p ** 2 * (1 - p).log()).sum((1, 2))
    low = torch.full_like(scores, -20)
    inside = torch.where(want > 0.6, scores, low).amax((1, 2))
    outside = torch.where((want < 0.05) & (counts > 0), scores, low).amax((1, 2))
    number = shown.sum().clamp(min=1)
    return (found.sum() + quiet.sum() / 3) / number + (softplus(-inside) * shown).sum() / number + softplus(outside).mean()


def train(data: Path, epochs: int, start: Path | None, hard: bool = False, batch: int = 16) -> None:
    import timm
    import torch
    from torch.utils.data import DataLoader
    torch.manual_seed(0)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    rows, net = split(data)["train"], build_net()
    if start:
        first = torch.load(start, map_location="cpu", weights_only=True)
    else:                                                  # the usual start: a network that knows ordinary pictures
        m = timm.create_model("resnet18.a1_in1k", pretrained=True)
        first = {f"{new}.{k}": v for new, part in (("l1", m.layer1), ("l2", m.layer2), ("l3", m.layer3), ("l4", m.layer4))
                 for k, v in part.state_dict().items()}
        first |= {f"stem.{k}": v for k, v in torch.nn.Sequential(m.conv1, m.bn1, m.act1, m.maxpool).state_dict().items()}
    print(net.load_state_dict(first, strict=False).unexpected_keys, len(rows), "clips")
    net.to(device)
    for part in (net.stem, net.l1):                        # what it knows about edges stays as it is
        part.requires_grad_(False)
    smooth = copy.deepcopy(net).eval()                     # a running average of the network, steadier than its last state
    new = [p for n, p in net.named_parameters() if n[:2] in ("r3", "r4", "mi", "tm")]
    old = [p for n, p in net.named_parameters() if n[:2] not in ("r3", "r4", "mi", "tm") and p.requires_grad]
    opt = torch.optim.AdamW([{"params": old}, {"params": new}], weight_decay=0.03)
    confusing = pickle.loads((data / "hard.pkl").read_bytes()) if hard else []
    steps = len(Samples(data, rows, 0, confusing)) // batch
    plan = torch.optim.lr_scheduler.OneCycleLR(opt, [2.5e-4, 2.5e-4] if start else [3e-4, 1e-3], total_steps=epochs * steps + 1, pct_start=0.1)
    done = 0
    for epoch in range(epochs):
        net.train()
        net.stem.eval(), net.l1.eval()
        t, total = time.time(), 0.0
        for x, want, counts in DataLoader(Samples(data, rows, epoch, confusing), batch, num_workers=2, drop_last=True):
            with torch.autocast(device, torch.bfloat16):
                scores = net(x.to(device))
            loss = loss_of(scores, want.to(device), counts.to(device))
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 5)
            opt.step()
            plan.step()
            total += loss.item()
            done += 1
            keep = min(0.998, done / (done + 20))
            with torch.no_grad():
                for a, b in zip(smooth.state_dict().values(), net.state_dict().values()):
                    a.copy_(a * keep + b * (1 - keep) if a.is_floating_point() else b)
        torch.save({k: v.half() if v.is_floating_point() else v for k, v in smooth.state_dict().items()}, WEIGHTS)
        print(f"epoch {epoch}: loss {total / steps:.3f}, {time.time() - t:.0f} s", flush=True)


# --------------------------------------------------------------------------- measuring
START = datetime(2027, 1, 1, tzinfo=timezone.utc)


def look_through(video: str, end: float | None = None, start: float = 0.0) -> dict:
    """Every map the watcher makes of a video, from the original frames, as at a camera."""
    import torch
    torch.set_num_threads(1)
    cv2.setNumThreads(1)

    class Keeper(AccidentWatcher):
        def _check(self, scores, when, shape):
            maps.append(((when - START).total_seconds(), scores.astype(np.float16)))
            size[:] = shape[:2]

    maps, size, watcher = [], [0, 0], Keeper()
    cap = cv2.VideoCapture(video)
    fps, k = cap.get(cv2.CAP_PROP_FPS) or 25, -1
    if start:
        cap.set(cv2.CAP_PROP_POS_MSEC, start * 1000)
    every = max(1, round(fps / 12.5))                      # 12 frames a second are plenty: the watcher takes 6
    while cap.grab():
        k += 1
        if end is not None and k / fps > end:
            break
        if k % every == 0:
            ok, frame = cap.retrieve()
            if ok:
                watcher.update([], frame, START + timedelta(seconds=k / fps))
    return {"maps": maps, "size": tuple(size), "seconds": k / fps}


def confuse(job: tuple) -> list[tuple]:
    """Moments and places of a small clip that look like an accident and are none."""
    path, at = job
    seen, out = look_through(str(path[0]), None if at is None else at + 1.5), []
    if not seen["maps"]:
        return out
    maps = np.stack([m for _, m in seen["maps"]]).astype(np.float32)
    moments = np.array([t - DELAY / RATE for t, _ in seen["maps"]])
    if at is not None:
        maps[moments > at - 4] = 0
    for _ in range(40 if at is None else 2):
        i, row, col = np.unravel_index(maps.argmax(), maps.shape)
        if maps[i, row, col] < 0.25:
            break
        out.append((str(path[1]), round(moments[i] * RATE), (col + 0.5) * CELL, (row + 0.5) * CELL, float(maps[i, row, col])))
        maps[max(0, i - 4):i + 5, max(0, row - 4):row + 5, max(0, col - 4):col + 5] = 0
    return out


def find_hard(data: Path, normal: list[str]) -> None:
    from concurrent.futures import ProcessPoolExecutor
    (data / "normal").mkdir(exist_ok=True)
    jobs = [((data / "real" / r["file"], data / "small" / f"{r['file']}.pkl"), r["at"]) for r in split(data)["train"] if r["at"] > 5.5]
    for k, video in enumerate(normal):
        small = data / "normal" / f"{k}.pkl"
        small.write_bytes(pickle.dumps(shrink(Path(video), 1e9)))
        jobs.append(((video, small), None))
    with ProcessPoolExecutor() as pool:
        found = [h for part in pool.map(confuse, jobs) for h in part]
    (data / "hard.pkl").write_bytes(pickle.dumps(found))
    print(len(found), "places that look like an accident")


def replay(seen: dict, threshold: float) -> list[tuple[float, float, float, float]]:
    """The accidents a camera with this threshold reports: (second of the report, x and y as shares, confidence)."""
    watcher, out = AccidentWatcher(net=object(), threshold=threshold), []
    H, W = seen["size"]
    for t, scores in seen["maps"]:
        a = watcher._check(scores.astype(np.float32), START + timedelta(seconds=t), (H, W))
        if a:
            out.append((t, a.place[0] / W, a.place[1] / H, a.confidence))
    return out


def outcome(r: dict, reports: list[tuple]) -> dict:
    """Found: reported at the place of the accident, from four seconds before to four seconds after the labelled moment. The
    label marks the impact, and many vehicles are visibly out of control some seconds before it. Any other report before the
    accident is a false alarm."""
    x1, y1, x2, y2 = r["box"]
    m = 0.35 * max(x2 - x1, y2 - y1) + 0.05
    here = [(t, c) for t, x, y, c in reports if x1 - m < x < x2 + m and y1 - m * 1.5 < y < y2 + m * 1.5
            and r["at"] - 4 < t - DELAY / RATE < r["at"] + 4]
    return {"found": bool(here), "delay": here[0][0] - r["at"] if here else None,
            "early": sum(t - DELAY / RATE < r["at"] - 1.5 and (t, c) not in here for t, _, _, c in reports)}


def measure(rows: list[dict], seen: list[dict], threshold: float) -> dict:
    out = [outcome(r, replay(s, threshold)) for r, s in zip(rows, seen)]
    quiet_s = sum(max(0.0, r["at"] - 1.5 - s["maps"][0][0] + DELAY / RATE) for r, s in zip(rows, seen) if s["maps"])
    early = sum(o["early"] for o in out)
    return {"clips": len(rows), "found": sum(o["found"] for o in out), "false_alarms_before": early,
            "seconds_before": round(quiet_s), "false_alarms_an_hour": round(early / max(quiet_s, 1) * 3600, 1),
            "median_delay_s": round(float(np.median([o["delay"] for o in out if o["found"]] or [0])), 1), "each": out}


def group(rows: list[dict], each: list[dict], key) -> dict:
    total, found = Counter(key(r) for r in rows), Counter(key(r) for r, o in zip(rows, each) if o["found"])
    return {k: {"clips": n, "found": found[k]} for k, n in total.most_common()}


def test(data: Path, normal: list[str], choose: bool, tuning_normal: list[str], limit: float) -> None:
    from concurrent.futures import ProcessPoolExecutor
    parts = split(data)

    def through(rows: list[dict]) -> list[dict]:
        with ProcessPoolExecutor() as pool:
            return list(pool.map(look_through, [str(data / "real" / r["file"]) for r in rows], [r["at"] + AFTER_S for r in rows], chunksize=2))
    meta = WEIGHTS.with_suffix(".json")
    if choose:                                             # the lowest threshold with few enough false alarms, on the tuning part
        rows = parts["tune"]
        seen = through(rows)
        table = {th: measure(rows, seen, th) for th in (0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9)}
        for th, m in table.items():
            print(th, {k: v for k, v in m.items() if k != "each"}, flush=True)
        with ProcessPoolExecutor() as pool:
            ordinary = list(pool.map(look_through, tuning_normal))
        hours = sum(v["seconds"] for v in ordinary) / 3600
        rate = {th: (sum(len(replay(v, th)) for v in ordinary) / hours if hours else m["false_alarms_an_hour"]) for th, m in table.items()}
        print("false alarms an hour in ordinary traffic:", {th: round(v, 1) for th, v in rate.items()})
        meta.write_text(json.dumps({"threshold": min((th for th, v in rate.items() if v <= limit), default=0.9)}) + "\n", encoding="utf-8")
    threshold = json.loads(meta.read_text(encoding="utf-8"))["threshold"]
    rows = [r for r in parts["test"] if r["box"][2] > r["box"][0]]
    m = measure(rows, through(rows), threshold)
    each = m.pop("each")
    size = lambda r: next(n for lim, n in ((0.05, "under 5% of the picture's width"), (0.1, "5 to 10%"), (0.2, "10 to 20%"), (9, "over 20%"))  # noqa: E731
                          if r["box"][2] - r["box"][0] < lim)
    out = {"data": "ACCIDENT benchmark, real clips from street cameras (Picek et al., 2026, arXiv 2604.09819), CC BY-NC-SA 4.0",
           "clips": {k: len(v) for k, v in parts.items()}, "threshold": threshold, "test": m,
           "by_type": group(rows, each, lambda r: r["type"]), "by_size_of_the_accident": group(rows, each, size),
           "by_light": group(rows, each, lambda r: r["day_time"]), "by_picture_quality": group(rows, each, lambda r: r["quality"]), "normal_traffic": []}
    with ProcessPoolExecutor() as pool:
        for video, seen in zip(normal, pool.map(look_through, normal)):
            out["normal_traffic"].append({"video": "/".join(Path(video).parts[-2:]), "minutes": round(seen["seconds"] / 60, 1),
                                          "false_alarms": len(replay(seen, threshold))})
    RESULTS.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["prepare", "train", "hard", "test"])
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--epochs", type=int, default=24)
    ap.add_argument("--start", type=Path, help="weights to go on from")
    ap.add_argument("--normal", nargs="*", default=[], help="videos of ordinary traffic without an accident")
    ap.add_argument("--hard", action="store_true", help="train with the places that the step 'hard' found")
    ap.add_argument("--choose-threshold", action="store_true")
    ap.add_argument("--tuning-normal", nargs="*", default=[], help="videos of ordinary traffic for choosing the threshold")
    ap.add_argument("--false-alarms-an-hour", type=float, default=1.0, help="the most to accept in ordinary traffic")
    args = ap.parse_args()
    if args.step == "prepare":
        prepare(args.data)
    elif args.step == "train":
        train(args.data, args.epochs, args.start, args.hard)
    elif args.step == "hard":
        find_hard(args.data, args.normal)
    else:
        test(args.data, args.normal, args.choose_threshold, args.tuning_normal, args.false_alarms_an_hour)
