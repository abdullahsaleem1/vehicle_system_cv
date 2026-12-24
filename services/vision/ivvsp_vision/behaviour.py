"""Behaviour alerts from the camera worker's own tracks (FR-18): wrong way, stopped where stopping is not allowed, hard
braking and possible collision.

The rules live in model2_behavior and are used here unchanged. This module feeds them the vehicles the worker already
tracks, so one camera needs one detector. Lanes come from the dashboard (Zones & Devices > Cameras > Lanes) as shares
of the picture's width and height, so they fit any resolution:

    {"name": "Exit lane", "polygon": [[0.1, 0.4], ...], "direction": [[0.5, 0.9], [0.5, 0.2]], "no_stopping": true}

Hard braking and possible collision are off unless IVVSP_BEHAVIOUR_RULES names them (for example
"wrong_way,stopped_vehicle,sudden_decel"): tools/eval_behaviour.py found hard braking raising alerts in ordinary traffic.
Accidents are found by a trained network instead (accident.py), which looks at the picture and not only at the tracks.
"""
from __future__ import annotations

import os
import sys
from collections import deque
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from model2_behavior.src.config import RuleConfig  # noqa: E402
from model2_behavior.src.geometry import CameraGeometry, Lane, Polygon  # noqa: E402
from model2_behavior.src.rules import RULE_CLASSES  # noqa: E402
from model2_behavior.src.rules.base import FrameContext, Rule  # noqa: E402
from model2_behavior.src.tracks import Observation, TrackStore  # noqa: E402

RULES = {
    "wrong_way": RuleConfig("wrong_way", True, "high", 60, 0.4, {"angle_tolerance_deg": 45, "min_displacement_bl": 0.15}),
    "stopped_vehicle": RuleConfig("stopped_vehicle", True, "medium", 300, 20, {"speed_thresh_bl_s": 0.05}),
    "sudden_decel": RuleConfig("sudden_decel", True, "low", 30, 0.4, {
        "decel_thresh_bl_s2": 1.5, "window_s": 1.0, "min_speed_before_bl_s": 0.30}),
    "collision_proxy": RuleConfig("collision_proxy", True, "high", 60, 0.3, {
        "iou_thresh": 0.30, "min_overlap_s": 0.3, "min_pre_contact_speed_bl_s": 0.20, "post_contact_speed_drop_bl_s": 0.25}),
}
MIN_CONF, MIN_AGE_S = 0.35, 0.5
DEFAULT_RULES = tuple(r for r in os.environ.get("IVVSP_BEHAVIOUR_RULES", "wrong_way,stopped_vehicle").replace(" ", "").split(",") if r)
RATE_SAMPLE = 20           # frames used to measure the real frame rate


def to_geometry(lanes: list[dict], width: int, height: int) -> CameraGeometry:
    at = lambda p: (p[0] * width, p[1] * height)  # noqa: E731
    return CameraGeometry(reference_resolution=(width, height), lanes=[
        Lane(x["name"], Polygon([at(p) for p in x["polygon"]]), tuple(at(p) for p in x["direction"]) if x.get("direction") else None)
        for x in lanes])


class BehaviourWatcher:
    def __init__(self, lanes: list[dict] | None = None, rules: tuple[str, ...] = DEFAULT_RULES) -> None:
        self.lanes, self.names = lanes or [], rules
        self.reset()

    def reset(self) -> None:
        self.store = TrackStore()
        self.times: deque[float] = deque(maxlen=RATE_SAMPLE)
        self.rate = 0.0
        self.size: tuple[int, int] | None = None
        self.rules: list[tuple[Rule, CameraGeometry]] = []
        self.start: datetime | None = None
        self.frame = 0

    def set_lanes(self, lanes: list[dict]) -> None:
        if lanes != self.lanes:
            self.lanes = lanes
            self.rules, self.rate = [], 0.0

    def _build(self, rate: float) -> None:
        """The rules count frames, so they are made again when the real frame rate changes a lot."""
        self.rate, self.rules = rate, []
        for name in self.names:
            lanes = [x for x in self.lanes if x.get("no_stopping")] if name == "stopped_vehicle" else self.lanes
            geometry = to_geometry(lanes, *self.size)
            if name == "stopped_vehicle" and not geometry.has_lanes() or name == "wrong_way" and not geometry.lanes_with_direction():
                continue
            rule = RULE_CLASSES[name](RULES[name], rate)
            rule.min_consecutive_frames = max(2, rule.min_consecutive_frames)      # never on one frame, however slow the camera
            self.rules.append((rule, geometry))

    def update(self, seen: list[tuple[int, tuple, float, int, str]], size: tuple[int, int], when: datetime) -> list[dict]:
        """``seen``: this frame's vehicles as (track id, box, confidence, class id, class name). Returns new incidents."""
        self.start = self.start or when
        now = (when - self.start).total_seconds()
        self.frame += 1
        if size != self.size:
            self.size, self.rules, self.rate = size, [], 0.0
        self.times.append(now)
        tracks = self.store.update([Observation(tid, self.frame, now, box, conf, cls, name) for tid, box, conf, cls, name in seen])
        self.store.prune(max_missed=60)
        if len(self.times) == RATE_SAMPLE and now > self.times[0]:
            rate = (RATE_SAMPLE - 1) / (now - self.times[0])
            if not self.rate or not 0.7 < rate / self.rate < 1.4:
                self._build(rate)
        here = [tracks[s[0]] for s in seen]
        ready = [t for t in here if t.mean_confidence >= MIN_CONF and t.age_s >= MIN_AGE_S]
        out = []
        for rule, geometry in self.rules:
            hit = rule.update(FrameContext(self.frame, now, self.rate, geometry), ready)
            if hit:
                out.append({"event_type": rule.name, "severity": rule.config.severity, "track_ids": hit.track_ids,
                            "lane": hit.zone_id, "confidence": round(hit.confidence, 3), "reason": hit.reason,
                            "boxes": [list(map(int, tracks[i].latest.box)) for i in hit.track_ids]})
        return out
