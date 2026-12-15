"""Voice complaint transcription (FR-15, NFR-14) with a local faster-whisper model.

Runs entirely on this machine (no cloud speech API), so citizen audio never leaves the
deployment (data sovereignty constraint). The model is loaded lazily on first use and runs
on the CPU with int8 weights to leave GPU memory for the vision models.
"""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

from .models import ComplaintCategory

log = logging.getLogger("ivvsp.voice")
_model = None
_lock = threading.Lock()
MODEL_SIZE = os.environ.get("IVVSP_WHISPER_MODEL", "small")

KEYWORDS: dict[ComplaintCategory, tuple[str, ...]] = {
    ComplaintCategory.RECKLESS_DRIVING: ("reckless", "speeding", "over speed", "overspeed", "rash", "dangerous",
                                         "one wheel", "wheelie", "racing", "تیز", "لاپرواہی", "ریس"),
    ComplaintCategory.ILLEGAL_PARKING: ("parking", "parked", "blocking", "double park", "پارکنگ", "کھڑی"),
    ComplaintCategory.SIGNAL_VIOLATION: ("signal", "red light", "traffic light", "jumped", "اشارہ", "سگنل"),
    ComplaintCategory.ROAD_HAZARD: ("pothole", "accident", "hazard", "broken", "oil", "debris", "flood",
                                    "گڑھا", "حادثہ", "خطرہ"),
}


def available() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        return False


def _get_model():
    global _model
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel
            log.info("Loading faster-whisper model '%s' (CPU, int8)", MODEL_SIZE)
            _model = WhisperModel(MODEL_SIZE, device="cpu", compute_type="int8")
    return _model


def suggest_category(text: str) -> ComplaintCategory | None:
    t = text.lower()
    scores = {cat: sum(1 for k in kws if k in t) for cat, kws in KEYWORDS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else None


def transcribe(path: Path) -> dict:
    model = _get_model()
    segments, info = model.transcribe(str(path), beam_size=5, vad_filter=True)
    text = " ".join(s.text.strip() for s in segments).strip()
    return {"text": text, "language": info.language, "duration_s": round(info.duration, 2),
            "suggested_category": suggest_category(text)}
