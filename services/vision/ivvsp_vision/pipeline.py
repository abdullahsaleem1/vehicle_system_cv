"""Per-camera video pipeline.

For every frame: YOLO11 vehicle detection + ByteTrack. For every track:
  * plate reads are attempted on the vehicle crop every ``plate_every`` frames until a
    confident, valid registration is read (best read wins, so each vehicle costs a few
    OCR calls rather than one per frame);
  * the sharpest, largest view of the vehicle is kept as the snapshot;
  * the track is reported once: immediately when a confident plate is read (low alert
    latency), otherwise when the track ends (vehicle left the view).
A report carries plate, type, colour, a 512-d Re-ID embedding and JPEG evidence.

The pipeline is transport-agnostic: reports go to a ``sink`` callable, so the same code
serves the live worker (POST to the API) and the edge agent (SQLite cache).
"""
from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from .anpr import PlateReader
from .attributes import VEHICLE_CLASSES, classify_color
from .client import jpeg_b64

log = logging.getLogger("ivvsp.vision")
REPO_ROOT = Path(__file__).resolve().parents[3]
VEHICLE_WEIGHTS = REPO_ROOT / "model2_behavior" / "models" / "yolo11m.pt"


@dataclass
class TrackInfo:
    track_id: int
    first_seen: datetime
    class_votes: dict = field(default_factory=dict)
    best_score: float = 0.0
    best_crop: np.ndarray | None = None
    best_frame: np.ndarray | None = None
    best_box: tuple | None = None
    best_conf: float = 0.0
    plate: str = ""
    plate_conf: float = 0.0
    plate_crop: np.ndarray | None = None
    plate_box: tuple | None = None
    plate_attempts: int = 0
    last_seen_frame: int = 0
    frames: int = 0
    reported: bool = False


@dataclass
class PipelineConfig:
    vehicle_conf: float = 0.35
    imgsz: int = 640
    plate_every: int = 3            # attempt OCR every N frames per track
    max_plate_attempts: int = 8
    confident_plate: float = 0.55   # report immediately above this OCR confidence
    min_vehicle_px: int = 80        # ignore tiny/far vehicles (no readable plate, poor attributes)
    lost_after: int = 30            # frames without a sighting before a track is finalised
    min_track_frames: int = 3       # drop flickers
    report_without_plate: bool = True


class VehiclePipeline:
    def __init__(self, camera_id: str, sink: Callable[[dict], None], cfg: PipelineConfig | None = None,
                 device: str | int | None = None) -> None:
        import torch
        from ultralytics import YOLO

        self.camera_id = camera_id
        self.sink = sink
        self.cfg = cfg or PipelineConfig()
        self.device = device if device is not None else (0 if torch.cuda.is_available() else "cpu")
        self.model = YOLO(str(VEHICLE_WEIGHTS))
        self.plates = PlateReader(device=self.device)
        self.tracks: dict[int, TrackInfo] = {}
        self.frame_idx = 0
        self.stats = {"frames": 0, "tracks": 0, "reported": 0, "plates": 0}
        self.last_annotated: np.ndarray | None = None

    # ------------------------------------------------------------------ embedding
    def _embed(self, crop: np.ndarray | None) -> list[float] | None:
        if crop is None or crop.size == 0:
            return None
        try:
            vec = self.model.embed(cv2.resize(crop, (224, 224)), imgsz=224, device=self.device, verbose=False)[0]
            v = vec.float().cpu().numpy()
            n = float(np.linalg.norm(v))
            return (v / n).round(5).tolist() if n > 0 else None
        except Exception as exc:  # embedding is best effort; never drop a detection over it
            log.debug("embed failed: %s", exc)
            return None

    # ------------------------------------------------------------------ reporting
    def _report(self, t: TrackInfo, when: datetime) -> None:
        if t.reported or t.best_crop is None:
            return
        if not t.plate and not self.cfg.report_without_plate:
            return
        t.reported = True
        cls = max(t.class_votes, key=t.class_votes.get) if t.class_votes else None
        vtype = VEHICLE_CLASSES.get(cls) if cls is not None else None
        type_conf = t.class_votes[cls] / max(1, sum(t.class_votes.values())) if cls is not None else None
        color, color_conf = classify_color(t.best_crop)
        x1, y1, x2, y2 = t.best_box
        payload = {
            "camera_id": self.camera_id,
            "detected_at": when.isoformat(),
            "plate": t.plate or None,
            "plate_confidence": round(t.plate_conf, 3) if t.plate else None,
            "vehicle_confidence": round(t.best_conf, 3),
            "vehicle_type": vtype,
            "vehicle_type_confidence": round(type_conf, 3) if type_conf is not None else None,
            "color": color,
            "color_confidence": color_conf if color else None,
            "vehicle_bbox": {"x1": x1, "y1": y1, "x2": x2, "y2": y2},
            "snapshot_b64": jpeg_b64(t.best_frame),
            "plate_crop_b64": jpeg_b64(t.plate_crop) if t.plate_crop is not None else None,
            "embedding": self._embed(t.best_crop),
            "track_id": t.track_id,
            "client_event_id": f"{self.camera_id[:8]}-{uuid.uuid4().hex[:20]}",
        }
        if t.plate_box is not None:
            px1, py1, px2, py2 = t.plate_box
            payload["plate_bbox"] = {"x1": px1 + x1, "y1": py1 + y1, "x2": px2 + x1, "y2": py2 + y1}
        self.stats["reported"] += 1
        self.stats["plates"] += 1 if t.plate else 0
        log.info("track %s -> plate=%s type=%s colour=%s", t.track_id, t.plate or "-", vtype, color)
        try:
            self.sink(payload)
        except Exception as exc:
            log.warning("sink failed: %s", exc)

    # ------------------------------------------------------------------ main step
    def process(self, frame: np.ndarray, when: datetime | None = None) -> np.ndarray:
        """Process one BGR frame; returns an annotated copy for preview."""
        when = when or datetime.now(timezone.utc)
        self.frame_idx += 1
        self.stats["frames"] += 1
        H, W = frame.shape[:2]
        res = self.model.track(frame, persist=True, classes=list(VEHICLE_CLASSES), conf=self.cfg.vehicle_conf,
                               imgsz=self.cfg.imgsz, device=self.device, tracker="bytetrack.yaml",
                               verbose=False)[0]
        annotated = frame.copy()
        boxes = res.boxes
        if boxes is not None and boxes.id is not None:
            for xyxy, tid, cls, conf in zip(boxes.xyxy.tolist(), boxes.id.int().tolist(), boxes.cls.int().tolist(),
                                            boxes.conf.tolist()):
                x1, y1, x2, y2 = [int(v) for v in xyxy]
                x1, y1, x2, y2 = max(0, x1), max(0, y1), min(W, x2), min(H, y2)
                if x2 - x1 < 8 or y2 - y1 < 8:
                    continue
                t = self.tracks.get(tid)
                if t is None:
                    t = self.tracks[tid] = TrackInfo(track_id=tid, first_seen=when)
                    self.stats["tracks"] += 1
                t.frames += 1
                t.last_seen_frame = self.frame_idx
                t.class_votes[cls] = t.class_votes.get(cls, 0) + 1
                big_enough = min(x2 - x1, y2 - y1) >= self.cfg.min_vehicle_px
                score = (x2 - x1) * (y2 - y1) * conf
                if big_enough and score > t.best_score:
                    t.best_score, t.best_conf = score, conf
                    t.best_crop = frame[y1:y2, x1:x2].copy()
                    t.best_frame = frame
                    t.best_box = (float(x1), float(y1), float(x2), float(y2))
                if (big_enough and not t.reported and t.plate_conf < self.cfg.confident_plate
                        and t.plate_attempts < self.cfg.max_plate_attempts and t.frames % self.cfg.plate_every == 1):
                    t.plate_attempts += 1
                    read = self.plates.read(frame[y1:y2, x1:x2])
                    if read and read.text and read.ocr_conf > t.plate_conf:
                        t.plate, t.plate_conf, t.plate_crop, t.plate_box = read.text, read.ocr_conf, read.crop, read.box
                        if read.ocr_conf >= self.cfg.confident_plate and t.frames >= self.cfg.min_track_frames:
                            self._report(t, when)
                label = f"#{tid} {VEHICLE_CLASSES.get(cls, cls)}" + (f" {t.plate}" if t.plate else "")
                colour = (0, 200, 0) if t.plate else (0, 165, 255)
                cv2.rectangle(annotated, (x1, y1), (x2, y2), colour, 2)
                cv2.putText(annotated, label, (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, colour, 2)

        # finalise tracks that left the view
        for tid in [k for k, t in self.tracks.items() if self.frame_idx - t.last_seen_frame > self.cfg.lost_after]:
            t = self.tracks.pop(tid)
            if t.frames >= self.cfg.min_track_frames:
                self._report(t, when)
        self.last_annotated = annotated
        return annotated

    def flush(self) -> None:
        now = datetime.now(timezone.utc)
        for t in list(self.tracks.values()):
            if t.frames >= self.cfg.min_track_frames:
                self._report(t, now)
        self.tracks.clear()

    def reset_tracker(self) -> None:
        """Start fresh track ids (used when a demo video loops)."""
        self.flush()
        predictor = getattr(self.model, "predictor", None)
        for tracker in getattr(predictor, "trackers", None) or []:
            tracker.reset()


def open_source(src: str) -> cv2.VideoCapture:
    cap = cv2.VideoCapture(int(src) if src.isdigit() else src)
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video source: {src}")
    return cap


def fps_meter():
    times: list[float] = []

    def tick() -> float:
        now = time.perf_counter()
        times.append(now)
        while times and now - times[0] > 5:
            times.pop(0)
        return (len(times) - 1) / (times[-1] - times[0]) if len(times) > 1 and times[-1] > times[0] else 0.0
    return tick
