"""A second plate recogniser, trained on plates from more than 60 countries (fast-plate-ocr, MIT licence).

It reads tilted and small video plates much better than our own recogniser, which in turn knows Pakistani layouts that
this one does not. ``anpr.py`` lets the readers vote. The network answers with 10 slots of 0-9, A-Z or '_' (empty).
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_"
INPUT_W, INPUT_H = 128, 64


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

    def read(self, crop: np.ndarray) -> tuple[str, float]:
        """BGR (or grey) plate crop -> text and confidence."""
        rgb = cv2.cvtColor(crop, cv2.COLOR_GRAY2RGB if crop.ndim == 2 else cv2.COLOR_BGR2RGB)
        x = cv2.resize(rgb, (INPUT_W, INPUT_H), interpolation=cv2.INTER_LINEAR)
        return decode(self.session.run(["plate"], {self.input: x[None].astype(np.uint8)})[0][0])
