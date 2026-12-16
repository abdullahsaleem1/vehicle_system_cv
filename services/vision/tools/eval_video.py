"""Run the worker's pipeline on a video file with no API, and summarise what it would report.

    yolo_env\\Scripts\\python.exe services\\vision\\tools\\eval_video.py demo\\videos\\cars_slideshow.mp4
        [--truth LEA1856,MNA3685,...] [--out result.json]

Prints vehicles reported, how many carry a plate, and the distinct plates read. With --truth (the plates that are
really in the clip) it also prints how many were found and how many reported plates are not in the list.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "services" / "vision"))

from ivvsp_vision.pipeline import VehiclePipeline, open_source  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--max-frames", type=int, default=0)
    ap.add_argument("--truth", default="", help="comma-separated plates really in the clip")
    ap.add_argument("--out")
    ap.add_argument("--crops", help="folder to save the plate crop of every reported plate (to check by eye)")
    args = ap.parse_args()
    reports: list[dict] = []
    pipe = VehiclePipeline("00000000-eval", sink=reports.append)
    cap = open_source(args.video)
    frames, t0 = 0, time.perf_counter()
    while True:
        ok, frame = cap.read()
        if not ok or (args.max_frames and frames >= args.max_frames):
            break
        pipe.process(frame)
        frames += 1
    pipe.flush()
    if args.crops:
        import base64
        folder = Path(args.crops)
        folder.mkdir(parents=True, exist_ok=True)
        for i, r in enumerate(x for x in reports if x["plate"] and x.get("plate_crop_b64")):
            (folder / f"{i:03d}_{r['plate']}.jpg").write_bytes(base64.b64decode(r["plate_crop_b64"]))
    secs = time.perf_counter() - t0
    plates = Counter(r["plate"] for r in reports if r["plate"])
    summary = {"video": Path(args.video).name, "frames": frames, "fps": round(frames / secs, 1),
               "vehicles_reported": len(reports), "with_plate": sum(plates.values()),
               "distinct_plates": len(plates), "plates": dict(plates.most_common())}
    if args.truth:
        truth = {p.strip() for p in args.truth.split(",") if p.strip()}
        summary.update(truth=len(truth), found=len(truth & set(plates)), missed=sorted(truth - set(plates)),
                       not_in_truth=sorted(set(plates) - truth))
    print(json.dumps(summary, indent=1))
    if args.out:
        Path(args.out).write_text(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
