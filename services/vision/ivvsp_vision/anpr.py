"""Plate detection + OCR (FR-16).

This is the Model 1 pipeline from ``web_app/app.py`` (fine-tuned Pakistani plate YOLO,
aspect-ratio gate, two-pass EasyOCR, line clustering) packaged so it can run on
vehicle crops inside the video worker.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[3]
PLATE_WEIGHTS = (REPO_ROOT / "plate_detection" / "pakistani_finetune" / "weights" / "pk_plate_finetune_v2"
                 / "weights" / "best.pt")
PLATE_CHARSET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-"
CORRECTIONS = {"PUMJAB": "PUNJAB", "PUNJAB-": "PUNJAB"}
# Words printed on Pakistani plates that are not part of the registration number.
NOISE_WORDS = {"PUNJAB", "SINDH", "ICT", "ISLAMABAD", "PAKISTAN", "KPK", "BALOCHISTAN", "GOVT", "LAHORE"}
# Pakistani registrations: 2-4 letters then 2-5 digits (LE-4787, LEA-1856, BRA-1408, ABC-12345).
# Stricter than the API's own check on purpose: OCR fragments such as "L0" or "E2" are rejected
# here so they never reach the database as fake plates.
PLATE_RE = re.compile(r"^[A-Z]{2,4}[0-9]{2,5}$")


@dataclass
class PlateRead:
    text: str            # normalised registration, e.g. LEA1856 ('' if unreadable)
    raw: str             # OCR text as read
    ocr_conf: float
    det_conf: float
    box: tuple[float, float, float, float]   # in the coordinates of the image passed in
    crop: np.ndarray | None


def _cluster_lines(frags: list[dict]) -> list[dict]:
    lines: list[list[dict]] = []
    for f in sorted(frags, key=lambda f: f["cy"]):
        for line in lines:
            avg_cy = sum(i["cy"] for i in line) / len(line)
            avg_h = sum(i["h"] for i in line) / len(line)
            if abs(f["cy"] - avg_cy) < 0.5 * avg_h:
                line.append(f)
                break
        else:
            lines.append([f])
    lines.sort(key=lambda ln: sum(i["cy"] for i in ln) / len(ln))
    out = []
    for line in lines:
        out.extend(sorted(line, key=lambda i: i["x1"]))
    return out


def normalise_registration(raw: str) -> str:
    """Turn OCR output like 'LEA 1856' or 'PUNJAB LE 4787' into 'LEA1856' / 'LE4787' when valid."""
    tokens = [t for t in re.split(r"[\s\-]+", raw.upper()) if t and t not in NOISE_WORDS]
    letters = "".join(t for t in tokens if t.isalpha())
    digits = "".join(t for t in tokens if t.isdigit())
    mixed = [t for t in tokens if not t.isalpha() and not t.isdigit()]
    candidates = []
    if letters and digits:
        candidates.append(letters + digits)
    candidates.extend(re.sub(r"[^A-Z0-9]", "", t) for t in mixed)
    candidates.append(re.sub(r"[^A-Z0-9]", "", "".join(tokens)))
    for c in candidates:
        if PLATE_RE.fullmatch(c):
            return c
    return ""


class PlateReader:
    def __init__(self, device: str | int, plate_conf: float = 0.25, min_aspect: float = 1.2) -> None:
        from ultralytics import YOLO
        import easyocr
        import torch

        if not PLATE_WEIGHTS.exists():
            raise FileNotFoundError(f"Plate detector weights not found: {PLATE_WEIGHTS} (run git lfs pull)")
        self.detector = YOLO(str(PLATE_WEIGHTS))
        self.device = device
        self.plate_conf = plate_conf
        self.min_aspect = min_aspect
        self.reader = easyocr.Reader(["en"], gpu=torch.cuda.is_available(), verbose=False)

    def _ocr(self, crop: np.ndarray) -> tuple[str, float]:
        h, w = crop.shape[:2]
        scale = max(1.0, 110.0 / max(h, 1))
        proc = cv2.resize(crop, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_LANCZOS4)
        res_a = self.reader.readtext(proc, allowlist=PLATE_CHARSET, detail=1)
        gray = cv2.cvtColor(proc, cv2.COLOR_BGR2GRAY)
        clahe = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8))
        res_b = self.reader.readtext(cv2.cvtColor(clahe.apply(gray), cv2.COLOR_GRAY2BGR),
                                     allowlist=PLATE_CHARSET, detail=1)
        conf_a = sum(float(c) for _, _, c in res_a)
        conf_b = sum(float(c) for _, _, c in res_b)
        results = res_a if conf_a >= conf_b else res_b
        frags = []
        for bbox, text, conf in results:
            t = "".join(ch for ch in text.upper() if ch in PLATE_CHARSET).strip("- ")
            t = CORRECTIONS.get(t, t)
            if not t:
                continue
            xs = [float(p[0]) for p in bbox]
            ys = [float(p[1]) for p in bbox]
            frags.append({"text": t, "conf": float(conf), "x1": min(xs), "cy": float(np.mean(ys)),
                          "h": float(max(ys) - min(ys))})
        if not frags:
            return "", 0.0
        ordered = _cluster_lines(frags)
        parts = [f["text"] for f in ordered if f["conf"] >= 0.2]
        return " ".join(parts), float(np.mean([f["conf"] for f in ordered]))

    def read(self, image: np.ndarray) -> PlateRead | None:
        """Detect the best plate in ``image`` (typically a vehicle crop) and read it."""
        if image is None or image.size == 0:
            return None
        res = self.detector.predict(source=image, conf=self.plate_conf, imgsz=640, device=self.device,
                                    verbose=False)[0]
        best = None
        H, W = image.shape[:2]
        for b in res.boxes:
            x1, y1, x2, y2 = [float(v) for v in b.xyxy[0].tolist()]
            bw, bh = x2 - x1, y2 - y1
            if bw / max(bh, 1e-6) < self.min_aspect or bw < 24:
                continue                                    # aspect gate: square-ish boxes are false positives
            conf = float(b.conf[0])
            if best is None or conf > best[4]:
                best = (x1, y1, x2, y2, conf)
        if best is None:
            return None
        x1, y1, x2, y2, det_conf = best
        pw, ph = (x2 - x1) * 0.08, (y2 - y1) * 0.08
        xi1, yi1 = max(0, int(x1 - pw)), max(0, int(y1 - ph))
        xi2, yi2 = min(W, int(x2 + pw)), min(H, int(y2 + ph))
        crop = image[yi1:yi2, xi1:xi2]
        raw, ocr_conf = self._ocr(crop) if crop.size else ("", 0.0)
        return PlateRead(text=normalise_registration(raw), raw=raw, ocr_conf=ocr_conf, det_conf=det_conf,
                         box=(x1, y1, x2, y2), crop=crop.copy() if crop.size else None)
