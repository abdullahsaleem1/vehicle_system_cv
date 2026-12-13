"""Diagnostic: what is clip01.mp4 actually doing?

Measures, frame by frame, the median absolute optical-flow displacement of the
scene (what the MotionChecker computes) AND the global translational shift
recovered by an affine estimate (what a real camera pan would look like). If the
median absolute displacement is large while the recovered translation is ~0, the
footage is STATIC and the checker's absolute-magnitude metric is the bug, not the
footage.

Usage:
    .\\yolo_env\\Scripts\\python.exe model2_behavior\\scripts\\diagnose_motion.py --source model2_behavior\\samples\\clip01.mp4
"""

from __future__ import annotations

import argparse
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import cv2  # noqa: E402
import numpy as np  # noqa: E402


def analyse(path: Path, work_width: int, step: int, limit: int) -> None:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        print(f"cannot open {path}")
        return

    ok, first = cap.read()
    if not ok:
        print("no frames")
        return

    def prep(frame):
        h, w = frame.shape[:2]
        scale = work_width / float(w)
        resized = cv2.resize(frame, (work_width, max(1, int(round(h * scale)))), interpolation=cv2.INTER_AREA)
        return cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)

    ref = prep(first)
    corners = cv2.goodFeaturesToTrack(ref, maxCorners=200, qualityLevel=0.01, minDistance=8, blockSize=7)
    print(f"reference corners: {0 if corners is None else len(corners)}")
    print(f"work width: {work_width}px  |  threshold: 0.01 x width = {0.01 * work_width:.2f}px\n")
    print(f"{'frame':>6} {'tracked':>8} {'median_abs_px':>13} {'p90_abs_px':>11} {'affine_shift_px':>15} {'rot_deg':>8}")

    idx = 0
    rows = []
    while True:
        ok, frame = cap.read()
        if not ok or idx >= limit:
            break
        idx += 1
        if idx % step != 0:
            continue
        cur = prep(frame)
        if corners is None or len(corners) == 0:
            break
        tracked, status, _ = cv2.calcOpticalFlowPyrLK(ref, cur, corners, None)
        good_old, good_new = [], []
        for i, (o, n) in enumerate(zip(corners, tracked)):
            if status[i][0] == 1:
                good_old.append(o[0])
                good_new.append(n[0])
        if len(good_old) < 12:
            continue
        old = np.array(good_old, dtype=np.float32)
        new = np.array(good_new, dtype=np.float32)
        d = np.linalg.norm(new - old, axis=1)
        median_abs = float(np.median(d))
        p90_abs = float(np.percentile(d, 90))

        # What a genuinely panning camera produces: a coherent translation.
        m, _ = cv2.estimateAffinePartial2D(old, new)
        if m is not None:
            tx, ty = float(m[0, 2]), float(m[1, 2])
            affine_shift = (tx * tx + ty * ty) ** 0.5
            rot = abs(np.degrees(np.arctan2(m[1, 0], m[0, 0])))
        else:
            affine_shift, rot = float("nan"), float("nan")

        rows.append((median_abs, affine_shift, rot, len(good_old)))
        if idx % (step * 10) == 0 or idx <= step * 3:
            print(f"{idx:>6} {len(good_old):>8} {median_abs:>13.3f} {p90_abs:>11.3f} {affine_shift:>15.3f} {rot:>8.3f}")

    cap.release()
    if rows:
        med_abs = statistics.median(r[0] for r in rows)
        med_aff = statistics.median(r[1] for r in rows)
        med_rot = statistics.median(r[2] for r in rows)
        print("\n--- medians over all samples ---")
        print(f"median |displacement|      : {med_abs:.3f} px  ({med_abs / work_width:.5f} of width)")
        print(f"median affine translation  : {med_aff:.3f} px  ({med_aff / work_width:.5f} of width)")
        print(f"median affine rotation     : {med_rot:.3f} deg")
        print("\nInterpretation:")
        print(f"  absolute metric verdict : {'SUSPECTED' if med_abs / work_width >= 0.01 else 'static'}")
        print(f"  translation verdict     : {'SUSPECTED' if med_aff / work_width >= 0.01 else 'static'}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Diagnose whether footage is genuinely a moving camera.")
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--work-width", type=int, default=480)
    parser.add_argument("--step", type=int, default=15)
    parser.add_argument("--limit", type=int, default=2000)
    args = parser.parse_args()
    analyse(args.source, args.work_width, args.step, args.limit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
