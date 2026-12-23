"""Plate detection + OCR (FR-16).

The fine-tuned Pakistani plate YOLO finds the plate. Three readers then vote ("vote", the default when their weights
are present):

* the project's own recogniser (``plate_ocr.py``, trained on Pakistani plates);
* a recogniser trained on plates from many countries (``global_ocr.py``), far better on tilted and small video plates;
* the Model 1 reader from ``web_app/app.py`` (two-pass EasyOCR, line clustering, ``normalise_registration``). It is
  accurate on clear plates but slow, so it is asked only when the other two do not already agree.

Nearly square plates, such as those of motorcycles, also go to a fourth reader made for two lines (``twoline_ocr.py``).

Each reader adds its confidence to its answer and the highest total wins. Totals are turned into a confidence with
``VOTE_SCALE``, measured on labelled gate-style video: when two readers agree, about 99 in 100 answers are right.
``IVVSP_PLATE_OCR`` = ``vote`` | ``ensemble`` (the older two-reader check) | ``easyocr`` | ``model`` forces one way.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .global_ocr import SQUARE_ASPECT

REPO_ROOT = Path(__file__).resolve().parents[3]
PLATE_WEIGHTS = (REPO_ROOT / "plate_detection" / "pakistani_finetune" / "weights" / "pk_plate_finetune_v2"
                 / "weights" / "best.pt")
PLATE_OCR_WEIGHTS = Path(__file__).resolve().parents[1] / "models" / "plate_ocr.pt"
GLOBAL_OCR_WEIGHTS = PLATE_OCR_WEIGHTS.with_name("global_plate_ocr.onnx")
TWO_LINE_WEIGHTS = PLATE_OCR_WEIGHTS.with_name("twoline_ocr.pt")
EASYOCR_WEIGHT = 0.5         # EasyOCR is often sure of a wrong answer, so its vote counts for half
MIN_VOTE = 0.4
# Total votes -> how often such an answer was right (docs/report/results/plate_video_accuracy.json)
VOTE_SCALE = ((0.0, 0.4, 0.5, 0.7, 0.95, 1.1, 1.5, 2.5), (0.0, 0.35, 0.42, 0.55, 0.75, 0.92, 0.98, 1.0))
PLATE_CHARSET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-"
CORRECTIONS = {"PUMJAB": "PUNJAB", "PUNJAB-": "PUNJAB"}
# Words printed on Pakistani plates that are not part of the registration number.
NOISE_WORDS = {"PUNJAB", "SINDH", "ICT", "ISLAMABAD", "PAKISTAN", "KPK", "BALOCHISTAN", "GOVT", "LAHORE",
               "PESHAWAR", "KARACHI", "KHYBER", "PAKHTUNKHWA", "POLICE", "QUETTA", "GILGIT", "AJK"}
# Pakistani registration (FR-16): area letters (2-3) and a number (3-4 digits): LE-9088, LEA-1856, MNE-103,
# VX-814. Plates also print a 2-digit year (LEA . 16 / 1856), which is not part of the registration. Stricter
# than the API's own check on purpose: OCR fragments such as "L0" or "E2" never reach the database as plates.
PLATE_RE = re.compile(r"^[A-Z]{2,3}[0-9]{3,4}$")
# OCR confusions, fixed by position: letters expected in the area code, digits in the number
TO_LETTER = str.maketrans({"0": "O", "1": "I", "2": "Z", "4": "A", "5": "S", "6": "G", "8": "B"})
TO_DIGIT = str.maketrans({"O": "0", "D": "0", "Q": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "G": "6",
                          "B": "8", "T": "7"})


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


def _runs(raw: str) -> list[str]:
    """Split OCR text into letter runs and digit runs: '69MNA3082' -> ['69', 'MNA', '3082']."""
    out = []
    for word in re.split(r"[^A-Z0-9]+", raw.upper()):
        if word and word not in NOISE_WORDS:
            out.extend(re.findall(r"[A-Z]+|[0-9]+", word))
    return out


def _area_code(run: str) -> str | None:
    """Letters of the area code from a letter run; None if the run cannot be one."""
    if run in NOISE_WORDS or len(run) > 4:
        return None
    if len(run) < 2:
        return None
    if len(run) == 4:
        # real area codes have at most 3 letters: the 4th is a plate edge or mark. On the left the edge reads as 'I'
        # or doubles the first letter ('IBFM' -> 'BFM', 'LLET' -> 'LET'); on the right it is a stray letter ('LEAR')
        return run[1:] if run[0] == "I" or run[0] == run[1] else run[:3]
    return run


def normalise_registration(raw: str) -> str:
    """Registration from OCR text, or '' when it does not read as a Pakistani plate.

    'LEB 18 1194' -> 'LEB1194' (year dropped), '69MNA3082' -> 'MNA3082' (year first), 'MN 13 913' -> 'MN913',
    'BB 3914 PESHAWAR' -> 'BB3914', 'LEA 16 4861 A' -> 'LEA4861' (trailing series letter dropped).
    """
    runs = _runs(raw)
    # second pass with one misread character repaired: a digit inside a 2-3 letter area code ('M8A' -> 'MBA') or a
    # letter inside a number ('18O6' -> '1806')
    fixed = []
    for r in re.split(r"[^A-Z0-9]+", raw.upper()):
        if not r or r in NOISE_WORDS:
            continue
        letters = sum(c.isalpha() for c in r)
        if 2 <= len(r) <= 3 and letters >= len(r) - 1 and letters < len(r):
            r = r.translate(TO_LETTER)
        elif len(r) >= 3 and letters == 1 and not r[0].isalpha():
            r = r.translate(TO_DIGIT)
        fixed.extend(re.findall(r"[A-Z]+|[0-9]+", r))
    for tokens in (runs, fixed):
        for i, tok in enumerate(tokens):
            area = _area_code(tok) if tok.isalpha() else None
            if not area:
                continue
            # Runs after the area code, up to the next word: the year (1-2 digits, sometimes misread as 3) comes
            # first, then the number. A lone letter in between (a mark read as 'A') is skipped.
            nums = []
            for nxt in tokens[i + 1:]:
                if nxt.isalpha():
                    if len(nxt) == 1 and not nums:
                        continue
                    break
                nums.append(nxt)
                if len(nums) == 3:
                    break
            if not nums:
                continue
            fits = [n for n in nums if 3 <= len(n) <= 4]
            if fits:
                number = fits[-1]                  # 'MNA 087 5007': '087' is the year, 5007 the number
            elif len(nums[0]) in (5, 6):
                number = nums[0][2:]               # year and number read as one run: '151637' -> '1637'
            else:
                continue
            if PLATE_RE.fullmatch(area + number):
                return area + number
    return ""


def _close(a: str, b: str) -> bool:
    """Same plate allowing one wrong character (same length) or one character missing or extra."""
    if a == b:
        return True
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) <= 1
    if abs(len(a) - len(b)) != 1:
        return False
    s, t = (a, b) if len(a) < len(b) else (b, a)
    return any(t[:i] + t[i + 1:] == s for i in range(len(t)))


def count_votes(answers: list[tuple[str, float]]) -> tuple[str, float]:
    """(text, weight) from each reader -> winning registration and confidence, or '' if nobody was sure enough."""
    totals: dict[str, float] = {}
    for text, weight in answers:
        if PLATE_RE.match(text):
            totals[text] = totals.get(text, 0.0) + weight
    if not totals:
        return "", 0.0
    best = max(totals, key=totals.get)
    conf = float(np.interp(totals[best], *VOTE_SCALE))
    return (best if totals[best] >= MIN_VOTE else ""), conf


class PlateReader:
    def __init__(self, device: str | int, plate_conf: float = 0.25, min_aspect: float = 1.2,
                 engine: str | None = None, min_read_conf: float = 0.3, model_alone_conf: float = 0.75) -> None:
        from ultralytics import YOLO

        if not PLATE_WEIGHTS.exists():
            raise FileNotFoundError(f"Plate detector weights not found: {PLATE_WEIGHTS} (run git lfs pull)")
        self.detector = YOLO(str(PLATE_WEIGHTS))
        self.device = device
        self.plate_conf = plate_conf
        self.min_aspect = min_aspect
        self.min_read_conf = min_read_conf
        self.model_alone_conf = model_alone_conf      # on the test photos every answer above 0.7 was right
        engine = (engine or os.environ.get("IVVSP_PLATE_OCR", "auto")).lower()
        if engine == "auto":
            engine = "easyocr" if not PLATE_OCR_WEIGHTS.exists() else "vote" if GLOBAL_OCR_WEIGHTS.exists() else "ensemble"
        self.engine = engine
        if engine == "vote":
            from .global_ocr import GlobalPlateRecognizer
            self.world = GlobalPlateRecognizer(GLOBAL_OCR_WEIGHTS)
            self.two_line = None
            if TWO_LINE_WEIGHTS.exists():
                from .twoline_ocr import TwoLineRecognizer
                self.two_line = TwoLineRecognizer(TWO_LINE_WEIGHTS)
        if engine in ("model", "ensemble", "vote"):
            from .plate_ocr import PlateRecognizer
            self.recognizer = PlateRecognizer(PLATE_OCR_WEIGHTS, device)
        if engine in ("easyocr", "ensemble", "vote"):
            import easyocr
            import torch
            self.reader = easyocr.Reader(["en"], gpu=torch.cuda.is_available(), verbose=False)

    def read_text(self, crop: np.ndarray) -> tuple[str, str, float]:
        """Read a plate crop -> (registration or '', raw text, confidence)."""
        if self.engine == "model":
            text, conf = self.recognizer.read(crop)
            # the recogniser always answers; a low-confidence answer is a guess, not a read
            return (text if conf >= self.min_read_conf and PLATE_RE.match(text) else ""), text, conf
        if self.engine == "vote":
            answers = [self.world.read(crop), self.recognizer.read(crop)]
            if self.two_line and crop.shape[1] < SQUARE_ASPECT * crop.shape[0]:
                answers.append(self.two_line.read(crop))
            raw = " | ".join(t for t, _ in answers)
            nobody_agrees = len({t for t, _ in answers}) == len(answers)
            if nobody_agrees or count_votes(answers)[1] < 0.42:                      # EasyOCR could change the result
                e_raw, e_conf = self._ocr(crop)
                answers.append((normalise_registration(e_raw), e_conf * EASYOCR_WEIGHT))
                raw += f" | {e_raw}"
            text, conf = count_votes(answers)
            return text, raw, conf
        raw, conf = self._ocr(crop)
        text = normalise_registration(raw)
        if self.engine == "easyocr":
            return text, raw, conf
        m_text, m_conf = self.recognizer.read(crop)
        if text:
            if _close(text, m_text):
                return text, raw, max(conf, m_conf)          # both readers agree
            return text, raw, conf * 0.6                      # they disagree: a weaker vote
        if m_conf >= self.model_alone_conf and PLATE_RE.match(m_text):
            return m_text, f"{raw} | model {m_text}", m_conf * 0.8
        return "", raw, conf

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

    def read(self, image: np.ndarray, min_aspect: float | None = None) -> PlateRead | None:
        """Detect the best plate in ``image`` (typically a vehicle crop) and read it.

        ``min_aspect`` (width / height) rejects boxes that cannot be a plate. Car plates are wide (default 1.2);
        motorcycle plates are two-line and nearly square, so the pipeline passes a lower value for motorcycles.
        """
        min_aspect = self.min_aspect if min_aspect is None else min_aspect
        if image is None or image.size == 0:
            return None
        res = self.detector.predict(source=image, conf=self.plate_conf, imgsz=640, device=self.device,
                                    verbose=False)[0]
        best = None
        H, W = image.shape[:2]
        for b in res.boxes:
            x1, y1, x2, y2 = [float(v) for v in b.xyxy[0].tolist()]
            bw, bh = x2 - x1, y2 - y1
            if bw / max(bh, 1e-6) < min_aspect or bw < 24:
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
        text, raw, ocr_conf = self.read_text(crop) if crop.size else ("", "", 0.0)
        return PlateRead(text=text, raw=raw, ocr_conf=ocr_conf, det_conf=det_conf,
                         box=(x1, y1, x2, y2), crop=crop.copy() if crop.size else None)
