"""False alarms and catches of the behaviour rules on ordinary traffic (Vehicle-Rear, two fixed cameras).

Nobody drives the wrong way in this video. So the lane is first drawn the way the traffic goes, where every alert is a
false alarm, and then the other way round, where every vehicle that crosses the picture should raise one. Frames are
taken at about 5 a second, the rate of a computer without a GPU.

    python tools/eval_behaviour.py Camera1/Set01.mp4 Camera2/Set01.mp4 [--start 100 --end 250] [--out result.json]
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import yaml
from ultralytics import YOLO
from ultralytics.engine.results import Boxes
from ultralytics.trackers.byte_tracker import BYTETracker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ivvsp_vision.behaviour import RULES, BehaviourWatcher  # noqa: E402
from ivvsp_vision.pipeline import TRACKER, VEHICLE_CLASSES, VEHICLE_WEIGHTS  # noqa: E402

RATE = 5
CROSSED = 0.2              # a vehicle that moved this share of the picture height crossed it


def detect(video: Path, start: float, end: float) -> dict:
    model, cap = YOLO(str(VEHICLE_WEIGHTS)), cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS)
    step, frames = max(1, round(fps / RATE)), []
    size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    for n in range(int(end * fps)):
        if not cap.grab():
            break
        if n >= start * fps and n % step == 0:
            b = model.predict(cap.retrieve()[1], classes=list(VEHICLE_CLASSES), conf=0.1, imgsz=640, verbose=False)[0].boxes
            frames.append((n / fps, b.xyxy.cpu().numpy(), b.conf.cpu().numpy(), b.cls.cpu().numpy()))
    return {"size": size, "frames": frames}


def watch(data: dict, direction: list) -> tuple[list[dict], dict[int, list]]:
    (w, h), start = data["size"], datetime(2026, 1, 1, tzinfo=timezone.utc)
    lane = {"name": "Road", "polygon": [[0, 0], [1, 0], [1, 1], [0, 1]], "direction": direction, "no_stopping": True}
    watcher = BehaviourWatcher([lane], tuple(RULES))
    tracker = BYTETracker(SimpleNamespace(**yaml.safe_load(TRACKER.read_text())))
    alerts, paths = [], defaultdict(list)
    for at, xyxy, conf, cls in data["frames"]:
        keep = conf >= 0.2
        rows = np.concatenate([xyxy[keep], conf[keep][:, None], cls[keep][:, None]], 1) if keep.any() else np.zeros((0, 6))
        seen = [(int(t[4]), tuple(map(float, t[:4])), float(t[5]), int(t[6]), VEHICLE_CLASSES[int(t[6])])
                for t in tracker.update(Boxes(rows, (h, w)), np.zeros((8, 8, 3), np.uint8))]
        for tid, box, *_ in seen:
            paths[tid].append(((box[0] + box[2]) / 2 / w, box[3] / h))
        alerts += watcher.update(seen, (w, h), start + timedelta(seconds=at))
    return alerts, paths


def evaluate(data: dict) -> dict:
    _, paths = watch(data, [[0.5, 1], [0.5, 0]])
    move = np.median([np.subtract(p[-1], p[0]) for p in paths.values() if len(p) >= 5], axis=0)
    along = [[0.5, 0.5], (0.5 + move / 2).tolist()]
    crossed = {k for k, p in paths.items() if abs(p[-1][1] - p[0][1]) >= CROSSED}
    false_alarms = Counter(a["event_type"] for a in watch(data, along)[0])
    caught = {i for a in watch(data, along[::-1])[0] if a["event_type"] == "wrong_way" for i in a["track_ids"]}
    return {"seconds": round(data["frames"][-1][0] - data["frames"][0][0]), "vehicles_crossing": len(crossed),
            "false_alarms": {r: false_alarms[r] for r in RULES}, "wrong_way_caught_with_lane_reversed": len(caught & crossed)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("videos", type=Path, nargs="+")
    ap.add_argument("--start", type=float, default=100)
    ap.add_argument("--end", type=float, default=250)
    ap.add_argument("--cache", type=Path, help="Folder that keeps the detections between runs")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    result = {}
    for i, video in enumerate(args.videos, 1):
        kept = args.cache / f"behaviour_{i}.pkl" if args.cache else None
        if kept and kept.exists():
            data = pickle.loads(kept.read_bytes())
        else:
            data = detect(video, args.start, args.end)
            if kept:
                kept.write_bytes(pickle.dumps(data))
        result[f"camera_{i}"] = evaluate(data)
    print(json.dumps(result, indent=1))
    if args.out:
        args.out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
