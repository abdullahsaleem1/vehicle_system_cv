"""Accident detection (Model 2) from one fixed camera.

A small network looks at 18 grey pictures from 4.7 seconds of video, taken as six groups of three, and gives a map of
the scene: how likely it is that an accident happened at each place. It judges a moment three seconds later, because what
follows (vehicles that stand still at odd angles, people who run to them) tells an accident from two cars that only pass
close to each other. It looks at the whole picture instead of
only at tracked vehicles, because the detector loses about one in four of the crashing vehicles in ordinary street video.
The vehicles come in afterwards: the tracks next to the place are the vehicles in the accident, and they are watched for
a while longer to tell which of them drove away.

It was trained with tools/train_accident.py on real crashes seen by street cameras; docs/report/results/accident.json
has what it finds and how often it is wrong on videos it was not trained on.
"""
from __future__ import annotations

import json
import logging
import math
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger("ivvsp.vision.accident")
WEIGHTS = Path(__file__).resolve().parents[1] / "models" / "accident.pt"
RATE = 6                       # pictures a second that the network looks at
AREA = 640 * 360               # size of those pictures in pixels, whatever their shape
CELL = 16                      # one cell of the map is this many pixels
GROUPS = (-10, -4, 0, 4, 10, 16)       # the middle picture of each group, counted from the moment that is judged
DELAY = GROUPS[-1] + 1         # pictures needed after that moment
STEP = 2                       # judge every second picture: three times a second
QUIET_S = 60.0                 # an accident is reported once
WATCH_S = 45.0                 # how long its vehicles are followed afterwards
GONE_S = 3.0                   # a vehicle out of sight this long is no longer in view
LEFT_SIZES = 2.0               # it drove away when it was last seen this many of its own lengths from the place
NEVER_ABOVE = 0.96             # the strictest limit at a place with false alarms
PICTURES_AT = (-1.2, 0.0, 2.6)     # seconds from the accident; the last one as late as the delay allows


def build_net(name: str = "resnet18", width: int = 96):
    """The network. Its map is made from groups of pictures, and a group's part is computed only once."""
    import timm
    import torch
    from torch import nn

    class AccidentNet(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            m = timm.create_model(name, num_classes=0)
            self.stem = nn.Sequential(m.conv1, m.bn1, m.act1, m.maxpool)
            self.l1, self.l2, self.l3, self.l4 = m.layer1, m.layer2, m.layer3, m.layer4
            self.r3, self.r4 = nn.Conv2d(256, width, 1), nn.Conv2d(512, width, 1)
            self.tm = nn.Parameter(torch.zeros(1, len(GROUPS), width, 1, 1))      # tells the groups apart
            self.mix = nn.Sequential(
                nn.Conv2d(len(GROUPS) * width, 256, 1, bias=False), nn.BatchNorm2d(256), nn.ReLU(True),
                nn.Conv2d(256, 192, 3, padding=1, bias=False), nn.BatchNorm2d(192), nn.ReLU(True), nn.Dropout2d(0.2),
                nn.Conv2d(192, 128, 3, padding=2, dilation=2, bias=False), nn.BatchNorm2d(128), nn.ReLU(True),
                nn.Conv2d(128, 1, 1))
            nn.init.constant_(self.mix[-1].bias, -4.0)         # at the start: an accident is rare

        def look(self, x):
            """One group: [n, 3 pictures, height, width], values 0 to 1."""
            x = self.l2(self.l1(self.stem((x - 0.45) / 0.225)))
            a = self.l3(x)
            b = nn.functional.interpolate(self.r4(self.l4(a)), size=a.shape[-2:], mode="bilinear", align_corners=False)
            return self.r3(a) + b

        def judge(self, groups):
            """The groups after one another along the channels -> scores before the sigmoid, [n, rows, columns]."""
            return self.mix(groups + self.tm.flatten(1, 2))[:, 0]

        def forward(self, x):                                  # [n, groups, 3 pictures, height, width]
            f = self.look(x.flatten(0, 1))
            return self.judge(f.reshape(len(x), -1, *f.shape[-2:]))

    torch.set_float32_matmul_precision("high")
    return AccidentNet()


def small_grey(frame: np.ndarray) -> np.ndarray:
    """The picture as the network sees it: grey, about 640 x 360, with sides that are a whole number of cells."""
    h, w = frame.shape[:2]
    s = min(1.0, math.sqrt(AREA / (h * w)))
    g = cv2.cvtColor(cv2.resize(frame, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    return g[:g.shape[0] // CELL * CELL, :g.shape[1] // CELL * CELL]


@dataclass
class Accident:
    reference: str
    at: datetime                                      # when it happened, not when it was noticed
    place: tuple[float, float, float]                 # x, y and reach, in the camera's own pixels
    confidence: float
    boxes: dict[int, tuple]                           # track id -> its box at that moment
    pictures: list[np.ndarray]
    vehicles: dict[int, dict] = field(default_factory=dict)      # track id -> left_scene and left_after_s, once known
    last: dict[int, tuple] = field(default_factory=dict)         # track id -> (when, box) it was last seen


class AccidentWatcher:
    """Give it every frame with its tracked vehicles. ``update`` returns new accidents, and finished ones once it is
    known which vehicles drove away."""

    def __init__(self, device: str | int = "cpu", weights: Path = WEIGHTS, threshold: float | None = None, net=None) -> None:
        import torch
        self.torch, self.device = torch, device
        self.net, meta = net, {"threshold": 0.5}
        if net is None:
            self.net = build_net()
            self.net.load_state_dict({k: v.float() for k, v in torch.load(weights, map_location="cpu", weights_only=True).items()})
            meta = json.loads(weights.with_suffix(".json").read_text(encoding="utf-8"))
            self.net.to(device).eval()
        self.threshold = threshold if threshold is not None else meta["threshold"]
        self.false_places: list[list[float]] = []         # where staff said 'no accident': x, y as shares, and its score
        self.count = 0
        self.reset()

    def reset(self) -> None:
        self.greys: deque[np.ndarray] = deque(maxlen=3)
        self.groups: dict[int, object] = {}               # picture number -> the network's part for that group
        self.n = -1                                       # number of the newest picture
        self.next_at: datetime | None = None
        self.before: deque[tuple[datetime, np.ndarray]] = deque()       # colour pictures of the last seconds, for the report
        self.tracks: deque[tuple[datetime, dict[int, tuple]]] = deque()
        self.maps: deque[np.ndarray] = deque(maxlen=3)
        self.between: deque[tuple[datetime, np.ndarray]] = deque()      # small pictures of frames the other models skipped
        self.recent: list[tuple[datetime, float, float]] = []
        self.open: list[Accident] = []

    # ------------------------------------------------------------------ the network
    def _look(self) -> None:
        """The three newest pictures become one group."""
        x = np.stack(list(self.greys)[-3:])
        with self.torch.inference_mode():
            t = self.torch.from_numpy(x).to(self.device).float().div_(255)[None]
            self.groups[self.n - 1] = self.net.look(t)
        for old in [k for k in self.groups if k < self.n - 1 - (GROUPS[-1] - GROUPS[0])]:
            del self.groups[old]

    def _judge(self) -> np.ndarray | None:
        moment = self.n - DELAY
        parts = [self.groups.get(moment + g) for g in GROUPS]
        if any(p is None for p in parts):
            return None
        with self.torch.inference_mode():
            return self.torch.sigmoid(self.net.judge(self.torch.cat(parts, 1))[0]).float().cpu().numpy()

    # ------------------------------------------------------------------ main step
    def update(self, seen: list[tuple], frame: np.ndarray, when: datetime,
               between: Sequence[tuple[datetime, np.ndarray]] = ()) -> tuple[list[Accident], list[Accident]]:
        """``seen``: (track id, box, ...) of this frame's vehicles. ``between``: (time, small grey picture) of the frames
        since the last call that the other models had no time for. Without them a slow computer shows the network fewer than
        the 6 pictures a second that it was trained on, and it mistakes jumps for accidents."""
        self.between.extend(between)
        self.tracks.append((when, {s[0]: s[1] for s in seen}))
        while self.tracks and when - self.tracks[0][0] > timedelta(seconds=DELAY / RATE + 1.2):
            self.tracks.popleft()
        found = self._sample(frame, when)
        return ([found] if found else []), self._follow(when)

    def _sample(self, frame: np.ndarray, when: datetime) -> Accident | None:
        step = timedelta(seconds=1 / RATE)
        if self.next_at is None or not -step * 3 < when - self.next_at < timedelta(seconds=1):
            self.reset_view()                             # first frame, or a gap in the video: start again
            self.next_at = when
        if when < self.next_at:
            return None
        grey, best = small_grey(frame), None
        if self.greys and self.greys[-1].shape != grey.shape:
            self.reset_view()
            self.next_at = when
        if not self.before or when - self.before[-1][0] > timedelta(seconds=0.3):
            self.before.append((when, frame))
        while when - self.before[0][0] > timedelta(seconds=DELAY / RATE + 1.8):
            self.before.popleft()
        while self.next_at <= when:                       # a slow camera: the same picture stands for the ones it missed
            self.next_at += step
            self.n += 1
            slot = self.next_at - step
            self.greys.append(min([*((t, g) for t, g in self.between if g.shape == grey.shape), (when, grey)],
                                  key=lambda p: abs((p[0] - slot).total_seconds()))[1])
            if len(self.greys) >= 3 and (self.n - 1) % STEP == 0:
                self._look()
                scores = self._judge()
                if scores is not None:
                    best = self._check(scores, when, frame.shape) or best
        while self.between and self.between[0][0] < self.next_at - step:
            self.between.popleft()
        return best

    def reset_view(self) -> None:
        self.greys.clear()
        self.groups.clear()
        self.before.clear()
        self.n = -1
        self.maps.clear()

    def _check(self, scores: np.ndarray, when: datetime, shape: tuple) -> Accident | None:
        """The average of three maps in a row counts, so that one odd picture is not enough. The earlier two are spread by
        a cell, because the vehicles go on moving."""
        self.maps.append(scores)
        if len(self.maps) < 3:
            return None
        near = np.ones((3, 3), np.uint8)
        mean = (cv2.dilate(self.maps[0], near) + cv2.dilate(self.maps[1], near) + scores) / 3
        row, col = np.unravel_index(mean.argmax(), mean.shape)
        score = float(mean[row, col])
        H, W = shape[:2]
        x, y = (col + 0.5) / scores.shape[1] * W, (row + 0.5) / scores.shape[0] * H
        if score < self._limit(x / W, y / H):
            return None
        at = when - timedelta(seconds=DELAY / RATE)
        self.recent = [r for r in self.recent if (when - r[0]).total_seconds() < QUIET_S]
        if any(math.hypot(x - rx, y - ry) < 0.25 * W for _, rx, ry in self.recent):
            return None
        self.recent.append((when, x, y))
        boxes = self._near(x, y, at)
        sizes = [max(b[2] - b[0], b[3] - b[1]) for b in boxes.values()]
        accident = Accident(reference=f"acc-{self.count}", at=at, place=(x, y, max([0.06 * W, *sizes])), confidence=score,
                            boxes=boxes, pictures=self._pictures(at), last={i: (when, b) for i, b in boxes.items()})
        self.count += 1
        self.open.append(accident)
        return accident

    def _limit(self, x: float, y: float) -> float:
        """Stricter close to a place where staff said that there was no accident, but never deaf to a clear one."""
        return max([self.threshold, *(min(NEVER_ABOVE, s + 0.05) for fx, fy, s in self.false_places
                                      if math.hypot(x - fx, y - fy) < 0.1)])

    def _near(self, x: float, y: float, at: datetime) -> dict[int, tuple]:
        """Up to three vehicles at the place around that moment: the distance to a box, in its own size, is under a half."""
        best: dict[int, tuple[float, tuple]] = {}
        for when, boxes in self.tracks:
            if abs((when - at).total_seconds()) > 0.7:
                continue
            for i, b in boxes.items():
                far = math.hypot(max(b[0] - x, 0, x - b[2]), max(b[1] - y, 0, y - b[3])) / max(8.0, math.sqrt((b[2] - b[0]) * (b[3] - b[1])))
                if far < 0.5 and (i not in best or far < best[i][0]):
                    best[i] = (far, b)
        return {i: b for i, (_, b) in sorted(best.items(), key=lambda kv: kv[1][0])[:3]}

    def _pictures(self, at: datetime) -> list[np.ndarray]:
        if not self.before:
            return []
        chosen = [min(self.before, key=lambda f: abs((f[0] - at).total_seconds() - s)) for s in PICTURES_AT]
        return [f for k, (_, f) in enumerate(chosen) if k == 0 or f is not chosen[k - 1][1]]

    # ------------------------------------------------------------------ who drove away
    def _follow(self, when: datetime) -> list[Accident]:
        now, done = self.tracks[-1][1], []
        for a in self.open:
            for i in a.boxes:
                if i in now:
                    a.last[i] = (when, now[i])
            known = (when - a.at).total_seconds()
            for i, (seen, box) in a.last.items():
                if i in a.vehicles:
                    continue
                x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
                away = math.hypot(x - a.place[0], y - a.place[1]) > LEFT_SIZES * max(a.place[2], box[2] - box[0], box[3] - box[1])
                if away and (when - seen).total_seconds() > GONE_S:
                    a.vehicles[i] = {"left_scene": True, "left_after_s": round((seen - a.at).total_seconds(), 1)}
                elif known > WATCH_S and (when - seen).total_seconds() <= GONE_S:
                    a.vehicles[i] = {"left_scene": away, "left_after_s": round(known, 1) if away else None}
            if known > WATCH_S or len(a.vehicles) == len(a.boxes):
                done.append(a)
        self.open = [a for a in self.open if a not in done]
        return [a for a in done if a.vehicles]
