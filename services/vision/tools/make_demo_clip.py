"""Build a test video from the repo's own Pakistani car photos (no download needed).

Each photo is shown for ``--seconds`` with a slow zoom so the tracker sees a moving
vehicle. Use it to exercise the full worker -> API -> dashboard path.

    yolo_env\\Scripts\\python.exe services\\vision\\tools\\make_demo_clip.py --out demo\\videos\\cars_slideshow.mp4
"""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np

REPO = Path(__file__).resolve().parents[3]
CARS = REPO / "Pakistani License Number Plates Data" / "Cars"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(REPO / "demo" / "videos" / "cars_slideshow.mp4"))
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--seconds", type=float, default=2.0)
    ap.add_argument("--fps", type=int, default=15)
    ap.add_argument("--gap", type=float, default=1.0, help="seconds of empty picture between cars")
    args = ap.parse_args()
    files = sorted(p for p in CARS.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})[: args.count]
    W, H = 1280, 720
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    vw = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*"mp4v"), args.fps, (W, H))
    n = int(args.seconds * args.fps)
    for f in files:
        img = cv2.imread(str(f))
        if img is None:
            continue
        for i in range(n):
            z = 1.0 + 0.15 * i / n
            h, w = img.shape[:2]
            s = min(W / w, H / h) * z
            resized = cv2.resize(img, (int(w * s), int(h * s)))
            canvas = np.zeros((H, W, 3), np.uint8)
            rh, rw = resized.shape[:2]
            ys, xs = max(0, (rh - H) // 2), max(0, (rw - W) // 2)
            crop = resized[ys:ys + H, xs:xs + W]
            oy, ox = (H - crop.shape[0]) // 2, (W - crop.shape[1]) // 2
            canvas[oy:oy + crop.shape[0], ox:ox + crop.shape[1]] = crop
            vw.write(canvas)
        # a few blank frames so every car becomes a separate track
        for _ in range(int(args.gap * args.fps)):
            vw.write(np.zeros((H, W, 3), np.uint8))
    vw.release()
    print(f"wrote {out} ({len(files)} cars)")


if __name__ == "__main__":
    main()
