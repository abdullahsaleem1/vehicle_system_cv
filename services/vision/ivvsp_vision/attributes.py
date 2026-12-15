"""Vehicle attributes (FR-17): body type from the detector class, colour from the body pixels.

Colour is a calibrated HSV vote over the central body region of the vehicle crop
(windows, roof glare and road are mostly excluded by the crop window). It returns the
winning colour and the share of body pixels that voted for it as a confidence.
"""
from __future__ import annotations

import cv2
import numpy as np

# COCO class ids used by the vehicle detector
VEHICLE_CLASSES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}
COLOR_NAMES = ["black", "white", "silver", "grey", "red", "maroon", "orange", "yellow", "green", "blue", "brown"]


def classify_color(vehicle_bgr: np.ndarray) -> tuple[str | None, float]:
    if vehicle_bgr is None or vehicle_bgr.size == 0:
        return None, 0.0
    h, w = vehicle_bgr.shape[:2]
    body = vehicle_bgr[int(h * 0.40):int(h * 0.85), int(w * 0.12):int(w * 0.88)]
    if body.size < 300:
        return None, 0.0
    body = cv2.resize(body, (96, max(8, int(96 * body.shape[0] / body.shape[1]))), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(body, cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(np.int32)
    hue, sat, val = hsv[:, 0], hsv[:, 1], hsv[:, 2]

    labels = np.full(len(hsv), -1)
    black = val < 55
    # Street cameras render shaded grey/silver paint with a cool cast (low-saturation blue),
    # so blue needs clearly more saturation than other hues before it counts.
    bluish = (hue >= 85) & (hue < 130)
    achrom = (~black) & ((sat < 50) | (bluish & (sat < 95)))
    labels[black] = 0
    labels[achrom & (val >= 185)] = 1                         # white
    labels[achrom & (val >= 125) & (val < 185)] = 2           # silver
    labels[achrom & (val < 125)] = 3                          # grey
    chrom = (~black) & (~achrom)
    red = chrom & ((hue < 8) | (hue >= 170))
    labels[red & (val >= 110)] = 4
    labels[red & (val < 110)] = 5                             # maroon
    orng = chrom & (hue >= 8) & (hue < 20)
    labels[orng & (val >= 150)] = 6
    labels[orng & (val < 150)] = 10                           # brown
    labels[chrom & (hue >= 20) & (hue < 34)] = 7
    labels[chrom & (hue >= 34) & (hue < 85)] = 8
    labels[chrom & (hue >= 85) & (hue < 130)] = 9
    labels[chrom & (hue >= 130) & (hue < 170)] = 5

    counts = np.bincount(labels[labels >= 0], minlength=len(COLOR_NAMES))
    total = counts.sum()
    if total == 0:
        return None, 0.0
    # Black body pixels compete with shadows; require a clear majority before calling a car black.
    order = np.argsort(-counts)
    best = int(order[0])
    if best == 0 and counts[0] / total < 0.55 and len(order) > 1:
        best = int(order[1])
    return COLOR_NAMES[best], round(float(counts[best] / total), 3)
