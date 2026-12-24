"""Per-camera video pipeline.

For every frame: YOLO11 vehicle detection + ByteTrack. For every track:
  * plate reads are attempted on the vehicle crop every ``plate_interval`` seconds while the vehicle is in view
    and large enough, whether it drives toward the camera or away from it. Every valid read is a
    vote; the track's plate is the consensus (best-supported text, then a per-character vote among reads of
    the same length), so one bad frame (KAB6678 for KAB6628) does not decide the plate;
  * the sharpest, largest view of the vehicle is kept as the snapshot;
  * the track is reported once: immediately when a confident plate is read (low alert
    latency), otherwise when the track ends (vehicle left the view).
A report carries plate, type, colour, make, model, body type, a 512-value signature for matching, and JPEG evidence.

The pipeline is transport-agnostic: reports go to a ``sink`` callable, so the same code
serves the live worker (POST to the API) and the edge agent (SQLite cache).
"""
from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from .accident import WEIGHTS as ACCIDENT_WEIGHTS
from .accident import RATE, Accident, AccidentWatcher, small_grey
from .anpr import PLATE_RE, PlateReader
from .behaviour import BehaviourWatcher
from .client import jpeg_b64
from .vehicle_reader import SIGNATURE_VERSION, VEHICLE_CLASSES, VehicleReader

log = logging.getLogger("ivvsp.vision")
REPO_ROOT = Path(__file__).resolve().parents[3]
TRACKER = Path(__file__).with_name("tracker.yaml")
VEHICLE_WEIGHTS = REPO_ROOT / "model2_behavior" / "models" / "yolo11m.pt"


def edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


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
    plate_votes: dict = field(default_factory=dict)      # text -> summed squared confidence
    plate_reads: list = field(default_factory=list)      # (text, conf)
    best_plate_conf: float = 0.0                         # crop of the single best read is kept as evidence
    last_attempt: datetime | None = None
    looks: int = 0                  # attempts, whether or not a plate was found
    read_area: float = 0.0          # largest size at which the plate was read
    frames_since_check: int = 0
    last_seen_frame: int = 0
    last_seen: datetime | None = None
    frames: int = 0
    reported: bool = False


def overlap(a: list[float], b: list[float]) -> float:
    """Shared area of two boxes."""
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


@dataclass
class PipelineConfig:
    vehicle_conf: float = 0.35
    imgsz: int = 640
    plate_interval: float = 0.12    # seconds between two attempts to read a track's plate (every 3rd frame at 25 fps)
    slow_interval: float = 1.0      # ... once max_plate_attempts looks have found no plate (e.g. a parked car, side on)
    min_reread_area: float = 0.3    # stop when the vehicle's box shrinks below this share of its size at the best read
    max_plate_attempts: int = 24
    confident_votes: float = 2.0    # report at once when reads of exactly this plate add up to this confidence
    confident_single: float = 0.9   # ... or one read this confident
    min_vehicle_px: int = 80        # ignore tiny/far vehicles (no readable plate, poor attributes)
    lost_after: int = 30            # frames without a sighting before a track is finalised ...
    lost_seconds: float = 2.0       # ... or this long. At 4 frames a second, 30 frames are enough for the next car to arrive
    min_track_frames: int = 3       # drop flickers
    report_without_plate: bool = True
    bike_plate_aspect: float = 0.7  # motorcycle plates are two-line and nearly square (cars keep the reader's 1.2)
    repeat_seconds: float = 30.0    # the same plate from this camera within this time is the same sighting
    recheck_every: int = 15         # after reporting, read the track's plate again every N frames ...
    switch_conf: float = 0.8        # ... and a different plate read this confidently is a new vehicle


class VehiclePipeline:
    # ------------------------------------------------------------------ plate voting
    @staticmethod
    def _agreeing(t: TrackInfo, plate: str) -> list[float]:
        """Confidences of the reads that agree with ``plate`` (same length, at most one character different)."""
        return [c for txt, c in t.plate_reads
                if len(txt) == len(plate) and sum(a != b for a, b in zip(txt, plate)) <= 1]

    @staticmethod
    def _consensus(t: TrackInfo) -> str:
        """Plate agreed by the track's reads: the best-supported text, refined by a per-character vote."""
        if not t.plate_votes:
            return ""
        best = max(t.plate_votes, key=t.plate_votes.get)
        same = [(txt, c) for txt, c in t.plate_reads if len(txt) == len(best)]
        if len(same) >= 3:
            chars = []
            for k in range(len(best)):
                tally: dict[str, float] = {}
                for txt, c in same:
                    tally[txt[k]] = tally.get(txt[k], 0.0) + c * c
                chars.append(max(tally, key=tally.get))
            voted = "".join(chars)
            if PLATE_RE.fullmatch(voted):
                best = voted
        return best

    def _add_read(self, t: TrackInfo, read) -> None:
        # Votes count by squared confidence, so two poor reads with the same mistake do not beat one clear read
        t.plate_votes[read.text] = t.plate_votes.get(read.text, 0.0) + read.ocr_conf ** 2
        t.plate_reads.append((read.text, read.ocr_conf))
        if read.ocr_conf > t.best_plate_conf:
            t.best_plate_conf, t.plate_crop, t.plate_box = read.ocr_conf, read.crop, read.box
        t.plate = self._consensus(t)
        agree = self._agreeing(t, t.plate)
        # reported confidence: mean OCR confidence of the reads that agree with the plate
        t.plate_conf = sum(agree) / max(1, len(agree))

    def _plate_confident(self, t: TrackInfo) -> bool:
        if not t.plate:
            return False
        same = [c for txt, c in t.plate_reads if txt == t.plate]
        return sum(same) >= self.cfg.confident_votes or max(same, default=0.0) >= self.cfg.confident_single

    def _repeat(self, t: TrackInfo, when: datetime) -> bool:
        """True if this camera already reported this vehicle's plate moments ago. The same vehicle can be tracked
        twice (an occluded motorbike gets a new id) and its plate read slightly differently (KAB6628 / AAB6628), so a
        plate one character away from a recent one counts as the same, unless this read is more confident: then it is
        sent as well, so a wrong first read never hides the correct (possibly wanted) plate."""
        window = self.cfg.repeat_seconds
        self.recent_plates = {p: v for p, v in self.recent_plates.items() if (when - v[0]).total_seconds() < window}
        for plate, (_, conf) in self.recent_plates.items():
            if edit_distance(plate, t.plate) <= 1 and t.plate_conf <= conf + 0.05:
                log.debug("track %s: %s repeats %s", t.track_id, t.plate, plate)
                return True
        self.recent_plates[t.plate] = (when, t.plate_conf)
        return False

    def _plate_aspect(self, cls: int) -> float | None:
        return self.cfg.bike_plate_aspect if VEHICLE_CLASSES.get(cls) == "motorcycle" else None

    def _switched(self, t: TrackInfo, crop: np.ndarray, cls: int) -> bool:
        """Once a track has a plate, look again now and then. A clearly different, confident plate means the tracker
        moved this id to another vehicle (an id switch in traffic, or the next car stopping in the same spot)."""
        t.frames_since_check += 1
        if t.frames_since_check < self.cfg.recheck_every:
            return False
        t.frames_since_check = 0
        read = self.plates.read(crop, min_aspect=self._plate_aspect(cls))
        if not (read and read.text and read.ocr_conf >= self.cfg.switch_conf):
            return False
        if not t.reported and sum(self._agreeing(t, t.plate)) < self.cfg.switch_conf:
            self._add_read(t, read)        # the current plate is still weakly supported: this read is just a vote
            return False
        differs = len(read.text) != len(t.plate) or sum(a != b for a, b in zip(read.text, t.plate)) >= 2
        if differs:
            log.debug("track %s: plate %s after %s, treating as a new vehicle", t.track_id, read.text, t.plate)
        return differs

    def __init__(self, camera_id: str, sink: Callable[[dict], None], cfg: PipelineConfig | None = None,
                 device: str | int | None = None, on_incident: Callable[[dict], None] | None = None,
                 lanes: list[dict] | None = None, accidents: bool | None = None) -> None:
        import torch
        from ultralytics import YOLO

        self.camera_id = camera_id
        self.run = uuid.uuid4().hex[:8]                    # tells this run's accidents from those of earlier runs
        self.sink = sink
        self.on_incident = on_incident
        self.behaviour = BehaviourWatcher(lanes)
        self.cfg = cfg or PipelineConfig()
        self.device = device if device is not None else (0 if torch.cuda.is_available() else "cpu")
        self.model = YOLO(str(VEHICLE_WEIGHTS))
        # Runs before the tracker, which replaces each box with its own smoothed one. That box trails behind a fast
        # vehicle when the frame rate is low, so the detector's box is kept for pictures and plates.
        self.detected = np.zeros((0, 6), np.float32)
        self.model.add_callback("on_predict_postprocess_end", self._keep_detected)
        self.plates = PlateReader(device=self.device)
        self.reader = VehicleReader(device=self.device)
        if accidents is None:
            accidents = os.environ.get("IVVSP_ACCIDENTS", "true").lower() != "false" and ACCIDENT_WEIGHTS.exists()
        self.accidents = AccidentWatcher(device=self.device) if accidents and on_incident else None
        self.tracks: dict[int, TrackInfo] = {}
        self.recent_plates: dict[str, tuple[datetime, float]] = {}   # plate -> (last reported, confidence)
        self.frame_idx = 0
        self.stats = {"frames": 0, "tracks": 0, "reported": 0, "plates": 0, "incidents": 0}
        self.last_annotated: np.ndarray | None = None

    # ------------------------------------------------------------------ reporting
    def _report(self, t: TrackInfo, when: datetime) -> None:
        if t.reported or t.best_crop is None:
            return
        if not t.plate and not self.cfg.report_without_plate:
            return
        t.reported = True
        if t.plate and self._repeat(t, when):
            return
        cls = max(t.class_votes, key=t.class_votes.get) if t.class_votes else None
        vtype = VEHICLE_CLASSES.get(cls) if cls is not None else None
        type_conf = t.class_votes[cls] / max(1, sum(t.class_votes.values())) if cls is not None else None
        seen = self.reader.read(t.best_crop, cls)
        x1, y1, x2, y2 = t.best_box
        payload = {
            "camera_id": self.camera_id,
            "detected_at": when.isoformat(),
            "plate": t.plate or None,
            "plate_confidence": round(t.plate_conf, 3) if t.plate else None,
            "vehicle_confidence": round(t.best_conf, 3),
            "vehicle_type": vtype,
            "vehicle_type_confidence": round(type_conf, 3) if type_conf is not None else None,
            "color": seen.color,
            "color_confidence": seen.color_confidence,
            "make": seen.make,
            "model": seen.model,
            "model_confidence": seen.model_confidence,
            "body_type": seen.body_type,
            "body_type_confidence": seen.body_type_confidence,
            "vehicle_bbox": {"x1": x1, "y1": y1, "x2": x2, "y2": y2},
            "snapshot_b64": jpeg_b64(t.best_frame),
            "plate_crop_b64": jpeg_b64(t.plate_crop) if t.plate_crop is not None else None,
            "embedding": seen.signature or None,
            "embedding_version": SIGNATURE_VERSION,
            "track_id": t.track_id,
            "client_event_id": f"{self.camera_id[:8]}-{uuid.uuid4().hex[:20]}",
        }
        if t.plate_box is not None:
            px1, py1, px2, py2 = t.plate_box
            payload["plate_bbox"] = {"x1": px1 + x1, "y1": py1 + y1, "x2": px2 + x1, "y2": py2 + y1}
        self.stats["reported"] += 1
        self.stats["plates"] += 1 if t.plate else 0
        log.info("track %s -> plate=%s: %s %s %s (%s)", t.track_id, t.plate or "-", seen.color or "", seen.make or "",
                 seen.model or "unknown model", seen.body_type or vtype)
        try:
            self.sink(payload)
        except Exception as exc:
            log.warning("sink failed: %s", exc)

    def _gone(self, t: TrackInfo, when: datetime) -> bool:
        return (self.frame_idx - t.last_seen_frame > self.cfg.lost_after
                or (when - t.last_seen).total_seconds() > self.cfg.lost_seconds)

    def _finish(self, t: TrackInfo, when: datetime) -> None:
        if t.frames >= self.cfg.min_track_frames:
            self._report(t, when)

    def _incident(self, found: dict, frame: np.ndarray, when: datetime) -> None:
        picture = frame.copy()
        for x1, y1, x2, y2 in found["boxes"]:
            cv2.rectangle(picture, (x1, y1), (x2, y2), (40, 40, 240), 4)
        known = [self.tracks[i] for i in found["track_ids"] if i in self.tracks]
        self.stats["incidents"] += 1
        log.info("%s: tracks %s, %s", found["event_type"], found["track_ids"], found["reason"])
        self._send({
            "camera_id": self.camera_id, "event_type": found["event_type"], "occurred_at": when.isoformat(),
            "severity": found["severity"], "track_id": found["track_ids"][0], "confidence": found["confidence"],
            "plate": next((t.plate for t in known if t.plate and self._plate_confident(t)), None),
            "client_event_id": f"{self.camera_id[:8]}-b-{uuid.uuid4().hex[:18]}",
            "details": {"track_ids": found["track_ids"], "lane": found["lane"], "reason": found["reason"]},
            "snapshot_b64": jpeg_b64(picture)})

    def _accident(self, a: Accident) -> None:
        self.stats["incidents"] += 1
        log.warning("possible accident (%.2f), tracks %s", a.confidence, list(a.boxes))
        x, y, reach = a.place
        marked = a.pictures[1 if len(a.pictures) > 1 else 0].copy()
        for x1, y1, x2, y2 in a.boxes.values() or [(x - reach, y - reach, x + reach, y + reach)]:
            cv2.rectangle(marked, (int(x1), int(y1)), (int(x2), int(y2)), (40, 40, 240), 4)
        pictures = [a.pictures[0], marked, *a.pictures[2:]] if len(a.pictures) > 1 else [marked]
        near = close_up(a.pictures, x, y, 2.5 * reach)
        self._send({
            "camera_id": self.camera_id, "event_type": "accident", "occurred_at": a.at.isoformat(), "severity": "high",
            "track_id": next(iter(a.boxes), None), "confidence": round(a.confidence, 3), "client_event_id": self._accident_id(a),
            "details": {"track_ids": list(a.boxes), "place": [round(v) for v in a.place],
                        "place_share": [round(x / marked.shape[1], 3), round(y / marked.shape[0], 3)]},
            "snapshot_b64": jpeg_b64(under(marked, near)), "pictures_b64": [jpeg_b64(p) for p in [*pictures, near]]})

    def _accident_end(self, a: Accident) -> None:
        self._send({
            "camera_id": self.camera_id, "event_type": "accident_update", "occurred_at": a.at.isoformat(),
            "client_event_id": self._accident_id(a) + "-end",
            "details": {"accident": self._accident_id(a), "vehicles": [{"track_id": i, **v} for i, v in a.vehicles.items()]}})

    def _accident_id(self, a: Accident) -> str:
        return f"{self.camera_id[:8]}-{self.run}-{a.reference}"

    def _send(self, incident: dict) -> None:
        try:
            self.on_incident(incident)
        except Exception as exc:
            log.warning("incident not sent: %s", exc)

    def _keep_detected(self, predictor) -> None:
        self.detected = predictor.results[0].boxes.data.cpu().numpy()

    def _detected_box(self, box: list[float], conf: float) -> list[float]:
        """The detector's box of a track: the tracker passes the detection's confidence on unchanged."""
        same = self.detected[np.abs(self.detected[:, 4] - conf) < 1e-5] if len(self.detected) else self.detected
        return max((b[:4].tolist() for b in same), key=lambda b: overlap(b, box), default=box)

    # ------------------------------------------------------------------ main step
    def process(self, frame: np.ndarray, when: datetime | None = None, between: list | None = None) -> np.ndarray:
        """Process one BGR frame; returns an annotated copy for preview. ``between``: see AccidentWatcher.update."""
        when = when or datetime.now(timezone.utc)
        self.frame_idx += 1
        self.stats["frames"] += 1
        H, W = frame.shape[:2]
        res = self.model.track(frame, persist=True, classes=list(VEHICLE_CLASSES), conf=self.cfg.vehicle_conf,
                               imgsz=self.cfg.imgsz, device=self.device, tracker=str(TRACKER),
                               verbose=False)[0]
        annotated = frame.copy()
        boxes, seen = res.boxes, []
        if boxes is not None and boxes.id is not None:
            for xyxy, tid, cls, conf in zip(boxes.xyxy.tolist(), boxes.id.int().tolist(), boxes.cls.int().tolist(),
                                            boxes.conf.tolist()):
                x1, y1, x2, y2 = [int(v) for v in self._detected_box(xyxy, conf)]
                x1, y1, x2, y2 = max(0, x1), max(0, y1), min(W, x2), min(H, y2)
                if x2 - x1 < 8 or y2 - y1 < 8:
                    continue
                seen.append((tid, (float(x1), float(y1), float(x2), float(y2)), conf, cls, VEHICLE_CLASSES.get(cls, str(cls))))
                t = self.tracks.get(tid)
                if t is not None and self._gone(t, when):
                    # out of sight too long: the tracker gave this id to the next vehicle at the same spot
                    self._finish(t, when)
                    t = None
                big_enough = min(x2 - x1, y2 - y1) >= self.cfg.min_vehicle_px
                if t is not None and t.plate and big_enough and self._switched(t, frame[y1:y2, x1:x2], cls):
                    # the tracker kept this id but it is now on another vehicle: close the first, start a new one
                    self._finish(t, when)
                    t = None
                if t is None:
                    t = self.tracks[tid] = TrackInfo(track_id=tid, first_seen=when)
                    self.stats["tracks"] += 1
                t.frames += 1
                t.last_seen_frame, t.last_seen = self.frame_idx, when
                t.class_votes[cls] = t.class_votes.get(cls, 0) + 1
                score = (x2 - x1) * (y2 - y1) * conf
                if big_enough and score > t.best_score:
                    t.best_score, t.best_conf = score, conf
                    t.best_crop = frame[y1:y2, x1:x2].copy()
                    t.best_frame = frame
                    t.best_box = (float(x1), float(y1), float(x2), float(y2))
                area = (x2 - x1) * (y2 - y1)
                # At an exit gate vehicles drive away from the camera, and the plate often comes into view only after
                # the vehicle has started to look smaller. So keep trying until the plate has been read, and stop when
                # the vehicle is far smaller than it was then. Timed in seconds: slow cameras get enough attempts too.
                wait = self.cfg.plate_interval if t.looks < self.cfg.max_plate_attempts else self.cfg.slow_interval
                due = t.last_attempt is None or (when - t.last_attempt).total_seconds() >= wait
                if (big_enough and not t.reported and t.plate_attempts < self.cfg.max_plate_attempts and due
                        and area >= self.cfg.min_reread_area * t.read_area):
                    t.last_attempt, t.looks = when, t.looks + 1
                    read = self.plates.read(frame[y1:y2, x1:x2], min_aspect=self._plate_aspect(cls))
                    if read:
                        t.plate_attempts += 1        # looks that found no plate do not use up the attempts
                    if read and not read.text and t.plate_crop is None and read.crop is not None:
                        # a plate is in view but could not be read: keep its crop, so the report says so
                        t.plate_crop, t.plate_box = read.crop, read.box
                    if read and read.text:
                        t.read_area = max(t.read_area, area)
                        self._add_read(t, read)
                        if self._plate_confident(t) and t.frames >= self.cfg.min_track_frames:
                            self._report(t, when)
                label = f"#{tid} {VEHICLE_CLASSES.get(cls, cls)}" + (f" {t.plate}" if t.plate else "")
                colour = (0, 200, 0) if t.plate else (0, 165, 255)
                cv2.rectangle(annotated, (x1, y1), (x2, y2), colour, 2)
                cv2.putText(annotated, label, (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, colour, 2)

        if self.on_incident:
            for incident in self.behaviour.update(seen, (W, H), when):
                self._incident(incident, frame, when)
        if self.accidents:
            new, ended = self.accidents.update(seen, frame, when, between or ())
            for a in new:
                self._accident(a)
            for a in ended:
                self._accident_end(a)

        # finalise tracks that left the view
        for tid in [k for k, t in self.tracks.items() if self._gone(t, when)]:
            self._finish(self.tracks.pop(tid), when)
        self.last_annotated = annotated
        return annotated

    def flush(self) -> None:
        now = datetime.now(timezone.utc)
        for t in list(self.tracks.values()):
            self._finish(t, now)
        self.tracks.clear()

    def reset_tracker(self) -> None:
        """Start fresh track ids (used when a demo video loops)."""
        self.flush()
        self.behaviour.reset()
        if self.accidents:
            self.accidents.reset()
        predictor = getattr(self.model, "predictor", None)
        for tracker in getattr(predictor, "trackers", None) or []:
            tracker.reset()


def open_source(src: str) -> cv2.VideoCapture:
    cap = cv2.VideoCapture(int(src) if src.isdigit() else src)
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video source: {src}")
    return cap


def close_up(pictures: list[np.ndarray], x: float, y: float, half: float, size: int = 420) -> np.ndarray:
    """The same place in each picture, enlarged, side by side. A crash far from the camera is only a dot in the whole
    picture, and staff could not tell whether it is real."""
    h, w = pictures[0].shape[:2]
    side = int(min(max(2 * half, w / 8), h, w))
    left, top = int(np.clip(x - side / 2, 0, w - side)), int(np.clip(y - side / 2, 0, h - side))
    parts = [cv2.resize(p[top:top + side, left:left + side], (size, size), interpolation=cv2.INTER_CUBIC if side < size else cv2.INTER_AREA)
             for p in pictures]
    return cv2.hconcat([cv2.copyMakeBorder(p, 0, 0, 0, 6 if k < len(parts) - 1 else 0, cv2.BORDER_CONSTANT, value=(255, 255, 255))
                        for k, p in enumerate(parts)])


def under(picture: np.ndarray, strip: np.ndarray) -> np.ndarray:
    """The whole picture with the close-ups under it."""
    w = strip.shape[1]
    whole = cv2.resize(picture, (w, round(picture.shape[0] * w / picture.shape[1])), interpolation=cv2.INTER_AREA)
    return cv2.vconcat([whole, strip])


class Between:
    """Small grey pictures of the frames that the models skip, for the accident detector: up to 12 a second, twice what it
    looks at, so that one is always close to the moment it wants."""

    def __init__(self) -> None:
        self.kept: deque[tuple[datetime, np.ndarray]] = deque(maxlen=RATE * 10)
        self.last: datetime | None = None

    def add(self, frame: np.ndarray, when: datetime) -> None:
        if self.last is None or not 0 <= (when - self.last).total_seconds() < 0.45 / RATE:
            self.last = when
            self.kept.append((when, small_grey(frame)))

    def take(self) -> list[tuple[datetime, np.ndarray]]:
        return [self.kept.popleft() for _ in range(len(self.kept))]


class LiveSource:
    """Always the newest frame. A computer that manages 5 frames a second must skip the others of a 25-a-second camera:
    reading them one after the other falls further behind every second, until the stream breaks.

    ``period``: seconds between two frames of a video file that is played as if it were a camera.
    """

    def __init__(self, cap: cv2.VideoCapture, period: float = 0.0, timeout: float = 15.0) -> None:
        self.cap, self.period, self.timeout = cap, period, timeout
        self.frame: np.ndarray | None = None
        self.ended = False
        self.skipped = Between()
        self.news = threading.Condition()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self) -> None:
        due = time.perf_counter()
        while not self.ended:
            ok, frame = self.cap.read()
            with self.news:
                if ok:
                    self.frame = frame
                else:
                    self.ended = True
                self.news.notify()
            if ok:
                self.skipped.add(frame, datetime.now(timezone.utc))
            due += self.period
            time.sleep(max(0.0, due - time.perf_counter()) if self.period else 0)

    def read(self) -> tuple[bool, np.ndarray | None]:
        """The newest frame not handed out yet; (False, None) when the stream ended or went silent."""
        with self.news:
            self.news.wait_for(lambda: self.frame is not None or self.ended, self.timeout)
            frame, self.frame = self.frame, None
        return frame is not None, frame

    def release(self) -> None:
        self.ended = True
        self.thread.join(timeout=5)
        if not self.thread.is_alive():           # a read that hangs still uses it; the thread is left to end by itself
            self.cap.release()


def fps_meter():
    times: list[float] = []

    def tick() -> float:
        now = time.perf_counter()
        times.append(now)
        while times and now - times[0] > 5:
            times.pop(0)
        return (len(times) - 1) / (times[-1] - times[0]) if len(times) > 1 and times[-1] > times[0] else 0.0
    return tick
