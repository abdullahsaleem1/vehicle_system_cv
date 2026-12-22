"""Plate-reading accuracy on the labelled photo set (ocr_integration/ground_truth.csv).

For each photo: detect the plate, read it, normalise to a registration (letters + number, no year) and compare with
the label. Prints exact-match accuracy, character accuracy and every miss, and can save the result as JSON.

    yolo_env\\Scripts\\python.exe services\\vision\\tools\\eval_plates.py [--out docs\\report\\results\\plate_accuracy.json]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import cv2
import torch

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "services" / "vision"))

from ivvsp_vision.anpr import PlateReader  # noqa: E402


def char_accuracy(pred: str, truth: str) -> float:
    """1 - normalised Levenshtein distance."""
    if not truth:
        return 0.0
    prev = list(range(len(truth) + 1))
    for i, a in enumerate(pred, 1):
        cur = [i]
        for j, b in enumerate(truth, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a != b)))
        prev = cur
    return max(0.0, 1 - prev[-1] / max(len(truth), len(pred)))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gt", default=str(REPO / "ocr_integration" / "ground_truth.csv"))
    ap.add_argument("--out")
    ap.add_argument("--engine", choices=["auto", "vote", "ensemble", "model", "easyocr"], default="auto", help="plate reader to test")
    args = ap.parse_args()
    rows = [r for r in csv.DictReader(open(args.gt, encoding="utf-8")) if r["plate_text"]]
    reader = PlateReader(device=0 if torch.cuda.is_available() else "cpu", engine=args.engine)
    results, t0 = [], time.perf_counter()
    for r in rows:
        img = cv2.imread(str(REPO / r["image"]))
        read = reader.read(img)
        pred = read.text if read else ""
        results.append({"image": r["image"], "truth": r["plate_text"], "pred": pred, "raw": read.raw if read else "",
                        "ocr_conf": round(read.ocr_conf, 3) if read else 0.0, "exact": pred == r["plate_text"],
                        "char_acc": round(char_accuracy(pred, r["plate_text"]), 3)})
    n = len(results)
    exact = sum(x["exact"] for x in results)
    empty = sum(1 for x in results if not x["pred"])
    summary = {"engine": reader.engine, "images": n, "exact_match": exact, "exact_match_pct": round(100 * exact / n, 1),
               "char_accuracy_pct": round(100 * sum(x["char_acc"] for x in results) / n, 1),
               "unreadable": empty, "wrong_text": n - exact - empty,
               "ms_per_image": round(1000 * (time.perf_counter() - t0) / n, 1)}
    print(json.dumps(summary, indent=1))
    for x in results:
        if not x["exact"]:
            print(f"  {x['truth']:10} -> {x['pred'] or '(none)':10} raw={x['raw']!r} conf={x['ocr_conf']}")
    if args.out:
        Path(args.out).write_text(json.dumps({"summary": summary, "results": results}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
