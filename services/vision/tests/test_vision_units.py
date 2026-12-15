"""Unit tests for the vision worker parts that need no GPU, weights or video."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ivvsp_vision.anpr import normalise_registration  # noqa: E402
from ivvsp_vision.attributes import classify_color  # noqa: E402
from ivvsp_vision.edge import EdgeQueue  # noqa: E402
from ivvsp_vision.model2_bridge import to_payload  # noqa: E402


@pytest.mark.parametrize("raw,expected", [
    ("LEA 1856", "LEA1856"),
    ("LEA-1856", "LEA1856"),
    ("PUNJAB LE 4787", "LE4787"),
    ("ICT ABC 123", "ABC123"),
    ("L 0", ""),                 # OCR fragments are not plates
    ("E2", ""),
    ("LL7694", "LL7694"),
    ("JGL 2195 PUNJAB", "JGL2195"),
    ("LEA1856", "LEA1856"),
    ("", ""),
    ("1856", ""),            # digits only is not a registration
    ("PUNJAB", ""),
])
def test_normalise_registration(raw, expected):
    assert normalise_registration(raw) == expected


def _car(bgr):
    img = np.zeros((200, 300, 3), np.uint8)
    img[:] = bgr
    return img


@pytest.mark.parametrize("bgr,name", [
    ((245, 245, 245), "white"),
    ((20, 20, 20), "black"),
    ((30, 30, 200), "red"),
    ((200, 60, 20), "blue"),
    ((150, 135, 125), "silver"),    # shaded silver with a cool cast is not blue
    ((150, 150, 150), "silver"),
    ((90, 90, 90), "grey"),
    ((0, 210, 230), "yellow"),
])
def test_classify_color(bgr, name):
    colour, conf = classify_color(_car(bgr))
    assert colour == name and conf > 0.9


def test_classify_color_empty():
    assert classify_color(np.zeros((0, 0, 3), np.uint8)) == (None, 0.0)


def test_model2_payload_mapping(tmp_path):
    snap = tmp_path / "snap.jpg"
    cv2.imwrite(str(snap), np.zeros((10, 10, 3), np.uint8))
    ev = {"event_id": "e1", "incident_type": "wrong_way", "severity": "High", "timestamp": "2026-12-15T10:00:00Z",
          "frame_index": 5, "track_ids": [4, 9], "vehicle_classes": ["car", "bus"], "confidence": 0.7,
          "evidence": {"snapshot_path": str(snap)}, "zone_id": "lane_1", "rule_params": {"min_s": 2}}
    p = to_payload(ev, "cam-uuid", tmp_path)
    assert p["event_type"] == "wrong_way" and p["severity"] == "high" and p["track_id"] == 4
    assert p["occurred_at"].startswith("2026-12-15T10:00:00") and p["snapshot_b64"]
    assert p["details"]["model2_event_id"] == "e1"
    p2 = to_payload({**ev, "timestamp": "1970-01-01T00:00:05Z"}, "cam-uuid", tmp_path)
    assert not p2["occurred_at"].startswith("1970")       # stream-relative time replaced by now


def test_edge_queue_is_durable_and_idempotent(tmp_path):
    path = tmp_path / "q.sqlite3"
    q = EdgeQueue(path)
    for i in range(3):
        q.put({"client_event_id": f"c{i}", "detected_at": f"2026-12-15T10:00:0{i}Z", "camera_id": "x"})
    q.put({"client_event_id": "c1", "detected_at": "dup", "camera_id": "x"})   # same event again
    assert q.size() == 3
    q.db.close()
    q2 = EdgeQueue(path)                                                         # survives a restart
    rows = q2.peek(2)
    assert [p["client_event_id"] for _, p in rows] == ["c0", "c1"]
    q2.ack([i for i, _ in rows])
    assert q2.size() == 1 and json.loads(json.dumps(q2.peek(5)[0][1]))["client_event_id"] == "c2"
