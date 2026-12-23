"""A second plate recogniser, trained on plates from more than 60 countries (fast-plate-ocr, MIT licence).

It reads tilted and small video plates much better than our own recogniser, which in turn knows Pakistani layouts that
this one does not. ``anpr.py`` lets the readers vote. The network answers with 10 slots of 0-9, A-Z or '_' (empty).
"""
from __future__ import annotations

import re
from pathlib import Path

import cv2
import numpy as np

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_"
INPUT_W, INPUT_H = 128, 64
SQUARE_ASPECT = 1.4                                       # below this it is a two-line motorcycle plate, or nearly so
COMPLETE = re.compile(r"[A-Z]{2,3}[0-9]{3,4}")
# Looks at a two-line plate: (rotation, cut from the top, cut from the other sides, inverted contrast). The top line
# holds a province or city name that the network mixes up with the registration, so most looks cut it off.
LOOKS = ((0, 0, 0, False), (0, .08, 0, False), (0, .15, 0, False), (0, .15, .05, False), (4, .1, 0, False),
         (-4, .1, 0, False), (-8, .1, 0, False), (0, .15, 0, True))


def decode(probs: np.ndarray) -> tuple[str, float]:
    """(slots, 37) probabilities -> text and the confidence of its weakest character."""
    chars = [ALPHABET[i] for i in probs.argmax(axis=1)]
    used = [float(p.max()) for p, c in zip(probs, chars) if c != "_"]
    return "".join(c for c in chars if c != "_"), min(used, default=0.0)


class GlobalPlateRecognizer:
    def __init__(self, weights: Path) -> None:
        import onnxruntime as ort

        self.session = ort.InferenceSession(str(weights), providers=["CPUExecutionProvider"])
        self.input = self.session.get_inputs()[0].name

    def _probs(self, crops: list[np.ndarray]) -> list[np.ndarray]:
        out = []
        for crop in crops:
            rgb = cv2.cvtColor(crop, cv2.COLOR_GRAY2RGB if crop.ndim == 2 else cv2.COLOR_BGR2RGB)
            x = cv2.resize(rgb, (INPUT_W, INPUT_H), interpolation=cv2.INTER_LINEAR)
            out.append(self.session.run(["plate"], {self.input: x[None].astype(np.uint8)})[0][0])
        return out

    def read(self, crop: np.ndarray) -> tuple[str, float]:
        """BGR (or grey) plate crop -> text and confidence."""
        h, w = crop.shape[:2]
        if w >= SQUARE_ASPECT * h or min(h, w) < 12:
            return decode(self._probs([crop])[0])
        return vote([decode(p) for p in self._probs([look(crop, *k) for k in LOOKS])])


def look(crop: np.ndarray, angle: float, top: float, side: float, inverted: bool) -> np.ndarray:
    """One of ``LOOKS`` applied to a plate crop."""
    h, w = crop.shape[:2]
    if angle:
        turn = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1)
        crop = cv2.warpAffine(crop, turn, (w, h), borderMode=cv2.BORDER_REPLICATE)
    if inverted:
        grey = crop if crop.ndim == 2 else cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        crop = 255 - cv2.createCLAHE(2, (2, 2)).apply(grey)
    return crop[int(top * h):h - int(side * h), int(side * w):w - int(side * w)]


def vote(answers: list[tuple[str, float]]) -> tuple[str, float]:
    """The complete registration most looks agree on. Three sure looks are enough for full confidence."""
    totals: dict[str, float] = {}
    for text, conf in answers:
        if COMPLETE.fullmatch(text):
            totals[text] = totals.get(text, 0.0) + conf
    if not totals:
        return answers[0]
    best = max(totals, key=totals.get)
    return best, min(totals[best] / 3, max(c for t, c in answers if t == best))
