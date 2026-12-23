"""Plate reading on labelled gate-style video: the Vehicle-Rear dataset (two fixed cameras, Brazil).

    python services/vision/tools/eval_vehicle_rear.py Camera1/Set01.mp4 xmls/Camera1/Set01/vehicles.xml
        [--mode frames|pipeline] [--engine vote|ensemble|easyocr|model] [--start 100 --seconds 150 --fps 5] [--out x.json]

``frames``: one labelled frame per vehicle. Finds the plate near the label, reads it and compares.
``pipeline``: runs the camera worker's whole pipeline on a stretch of video and checks each labelled vehicle against
what the worker would have sent.

The dataset is not in the repository: https://github.com/icarofua/vehicle-rear (labels in data.tgz, 6 GB; videos in
videos.tgz, 25 GB). Its labels run 18 frames ahead of the published videos, checked at the start, middle and end of
Set01 for camera 1 and at the end for camera 2. The first 100 labelled frames do not line up and are left out.
"""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import torch

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "services" / "vision"))

LABEL_LAG = 18           # video frame = label frame + 18
FIRST_LABEL = 100
EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)


def load_vehicles(path: str | Path) -> list[dict]:
    """Every labelled vehicle that lines up with the video, with its plate, make, model and colour."""
    rows = []
    for v in ET.parse(path).getroot().iter("vehicle"):
        region = v.find("region")
        if region is not None and int(v.get("iframe")) >= FIRST_LABEL:
            rows.append({"frame": int(v.get("iframe")) + LABEL_LAG, "plate": v.get("placa").replace("-", "").upper(),
                         "motorcycle": v.get("moto") == "True", "box": [int(region.get(k)) for k in "xywh"],
                         "readable": v.get("plate") == "True", "color": v.get("color") or "",
                         "brand": v.get("brand") or "", "model": v.get("model") or ""})
    return rows


def load_labels(path: str | Path) -> list[dict]:
    return [v for v in load_vehicles(path) if v["readable"]]


def eval_frames(video: str, labels: list[dict], engine: str, device: str | int) -> list[dict]:
    from ivvsp_vision.anpr import PlateReader

    reader, cap, todo = PlateReader(device, engine=engine), cv2.VideoCapture(video), defaultdict(list)
    for row in labels:
        todo[row["frame"]].append(row)
    out = []
    for n in range(max(todo) + 1):
        if not cap.grab():
            break
        if n not in todo:
            continue
        frame = cap.retrieve()[1]
        for row in todo[n]:
            x, y, w, h = row["box"]
            mid = x + w // 2
            around = frame[max(0, y - 450):y + h + 80, max(0, mid - 350):mid + 350]     # about one vehicle
            read = reader.read(around, min_aspect=0.6 if row["motorcycle"] else None)
            out.append({"truth": row["plate"], "read": read.text if read else "", "motorcycle": row["motorcycle"],
                        "confidence": round(read.ocr_conf, 3) if read else 0.0})
    return out


def eval_pipeline(video: str, labels: list[dict], engine: str, device: str | int, start: float, seconds: float,
                  fps: float) -> tuple[list[dict], list[str]]:
    import os

    os.environ["IVVSP_PLATE_OCR"] = engine
    from ivvsp_vision.pipeline import PipelineConfig, VehiclePipeline

    sent: list[dict] = []
    pipe = VehiclePipeline("eval", sent.append, PipelineConfig(lost_after=int(fps * 2)), device=device)
    cap = cv2.VideoCapture(video)
    rate = cap.get(cv2.CAP_PROP_FPS)
    first, step = int(start * rate), max(1, round(rate / fps))
    for n in range(int((start + seconds) * rate)):
        if not cap.grab():
            break
        if n >= first and (n - first) % step == 0:
            pipe.process(cap.retrieve()[1], EPOCH + timedelta(seconds=n / rate))
    pipe.flush()
    return score_sent(sent, labels, rate, start, seconds)


def score_sent(sent: list[dict], labels: list[dict], rate: float, start: float, seconds: float,
               ) -> tuple[list[dict], list[str]]:
    """Each labelled vehicle well inside the stretch: was its plate sent within 5 seconds? Also the plates sent that
    match no labelled vehicle (misreads, repeats and vehicles the dataset does not label)."""
    seen = [((datetime.fromisoformat(p["detected_at"]) - EPOCH).total_seconds(), p["plate"]) for p in sent if p["plate"]]
    out = [{"truth": r["plate"], "motorcycle": r["motorcycle"],
            "read": r["plate"] if any(p == r["plate"] and abs(t - r["frame"] / rate) <= 5 for t, p in seen) else ""}
           for r in labels if start + 3 <= r["frame"] / rate <= start + seconds - 3]
    known = [(r["frame"] / rate, r["plate"]) for r in labels]
    return out, [p for t, p in seen if not any(p == q and abs(t - u) <= 5 for u, q in known)]


def summarise(rows: list[dict]) -> dict:
    def part(some: list[dict]) -> dict:
        right = sum(r["read"] == r["truth"] for r in some)
        return {"vehicles": len(some), "right": right, "right_pct": round(100 * right / max(1, len(some)), 1),
                "nothing_read": sum(not r["read"] for r in some)}
    return {"all": part(rows), "cars": part([r for r in rows if not r["motorcycle"]]),
            "motorcycles": part([r for r in rows if r["motorcycle"]])}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("labels")
    ap.add_argument("--mode", choices=["frames", "pipeline"], default="frames")
    ap.add_argument("--engine", choices=["vote", "ensemble", "easyocr", "model"], default="vote")
    ap.add_argument("--start", type=float, default=100)
    ap.add_argument("--seconds", type=float, default=150)
    ap.add_argument("--fps", type=float, default=5)
    ap.add_argument("--out")
    args = ap.parse_args()
    labels, device = load_labels(args.labels), 0 if torch.cuda.is_available() else "cpu"
    result = {"video": "/".join(Path(args.video).parts[-2:]), "mode": args.mode, "engine": args.engine}
    if args.mode == "frames":
        rows = eval_frames(args.video, labels, args.engine, device)
        sure = [r for r in rows if r["confidence"] >= 0.9]
        result["confidence_90_or_more"] = {"answers": len(sure), "right": sum(r["read"] == r["truth"] for r in sure)}
    else:
        rows, extra = eval_pipeline(args.video, labels, args.engine, device, args.start, args.seconds, args.fps)
        result.update(start=args.start, seconds=args.seconds, fps=args.fps, sent_but_not_labelled=extra)
    result.update(summarise(rows))
    print(json.dumps(result, indent=1))
    if args.out:
        Path(args.out).write_text(json.dumps({**result, "rows": rows}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
