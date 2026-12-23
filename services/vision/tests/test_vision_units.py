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
    # real reads from the labelled photo set (ocr_integration/ground_truth.csv): the year is not the number
    ("LEB 18 1194", "LEB1194"),
    ("MN 13 913", "MN913"),
    ("LEH15 6314", "LEH6314"),
    ("69MNA3082", "MNA3082"),          # year printed before the area code
    ("MNA 087 5007", "MNA5007"),       # year '08' misread as '087'
    ("BRA A 1408", "BRA1408"),         # stray mark read as a letter
    ("BB 3914 PESHAWAR", "BB3914"),
    ("LEF-1 2640", "LEF2640"),
    ("LEAR 2363", "LEA2363"),
    ("IBFM731", "BFM731"),             # plate edge read as 'I'
    ("LLET5280", "LET5280"),
    ("LEA 16 4861 A", "LEA4861"),
    ("LEJ 151637", "LEJ1637"),         # year and number read as one run
    ("CUTIOM", ""),                    # truck lettering
    ("GREEN PUNJAB", ""),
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


def test_plate_ocr_encode_and_decode_round_trip():
    import torch
    from ivvsp_vision.plate_ocr import BLANK_D, BLANK_L, DIGITS, LETTERS, _decode, encode

    for plate in ["LEA4861", "LE5490", "MN952", "RIP881"]:
        letters, digits = encode(plate)
        lp, dp = torch.zeros(3, len(LETTERS) + 1), torch.zeros(4, len(DIGITS) + 1)
        for i, c in enumerate(letters):
            lp[i, c] = 0.9
        for i, c in enumerate(digits):
            dp[i, c] = 0.9
        assert _decode(lp, dp) == (plate, pytest.approx(0.9))
    assert encode("LE5490") == ([11, 4, BLANK_L], [5, 4, 9, 0])
    assert encode("MN952")[1] == [9, 5, 2, BLANK_D]
    for bad in ["L123", "LEAB1234", "LEA12", "LEA12345"]:
        with pytest.raises(ValueError):
            encode(bad)


def test_plate_ocr_decode_never_leaves_required_slots_empty():
    import torch
    from ivvsp_vision.plate_ocr import BLANK_D, BLANK_L, DIGITS, LETTERS, _decode

    lp, dp = torch.zeros(3, len(LETTERS) + 1), torch.zeros(4, len(DIGITS) + 1)
    lp[:, BLANK_L] = 0.6            # the network prefers 'empty' everywhere ...
    dp[:, BLANK_D] = 0.6
    lp[:, 0], dp[:, 1] = 0.4, 0.4   # ... but required slots must still hold a character
    text, conf = _decode(lp, dp)
    assert text == "AA111" and conf == pytest.approx(0.4)


def test_plate_ocr_network_shapes():
    import torch
    from ivvsp_vision.plate_ocr import INPUT_H, INPUT_W, PlateNet, normalise, resize_grey

    x = np.stack([resize_grey(np.zeros((40, 90, 3), np.uint8)), resize_grey(np.zeros((150, 300), np.uint8))])
    assert x.shape == (2, 1, INPUT_H, INPUT_W) and x.dtype == np.uint8
    lp, dp = PlateNet().eval()(normalise(torch.from_numpy(x)))
    assert lp.shape == (2, 3, 27) and dp.shape == (2, 4, 11)


@pytest.mark.parametrize("a,b,same", [
    ("LEA4060", "LEA4060", True),
    ("LEA4060", "LEA4660", True),       # one character misread
    ("LEA4060", "LE4060", True),        # one character missing
    ("KAB6628", "AAB6628", True),
    ("LEA4060", "LEB4660", False),      # two characters differ
    ("LEA4060", "RIA198", False),
    ("MN952", "MNA9520", False),
])
def test_readers_agree_within_one_character(a, b, same):
    from ivvsp_vision.anpr import _close

    assert _close(a, b) is same and _close(b, a) is same


def test_readers_vote():
    from ivvsp_vision.anpr import count_votes

    text, sure = count_votes([("LEA1856", 0.9), ("LEA1856", 0.8), ("LEA1356", 0.5)])
    assert text == "LEA1856" and sure > 0.95                                  # two readers agree
    text, unsure = count_votes([("LEA1856", 0.7), ("LEB1856", 0.6)])
    assert text == "LEA1856" and unsure < 0.6                                 # they do not: a weak answer
    assert count_votes([("LEA1856", 0.2), ("", 0.9)])[0] == ""                # nobody is sure
    assert count_votes([("09MNA30822", 0.99), ("MNA3082", 0.5)])[0] == "MNA3082"    # not a registration: no vote
    assert count_votes([]) == ("", 0.0)


def test_global_reader_decodes_and_loads():
    from ivvsp_vision.anpr import GLOBAL_OCR_WEIGHTS
    from ivvsp_vision.global_ocr import ALPHABET, GlobalPlateRecognizer, decode

    probs = np.full((10, 37), 0.001)
    for i, c in enumerate("LEA1856___"):
        probs[i, ALPHABET.index(c)] = 0.6 if c == "8" else 0.9
    assert decode(probs) == ("LEA1856", 0.6)
    text, conf = GlobalPlateRecognizer(GLOBAL_OCR_WEIGHTS).read(np.full((40, 120, 3), 255, np.uint8))
    assert isinstance(text, str) and 0.0 <= conf <= 1.0


def _pipeline(monkeypatch, boxes, read):
    """A pipeline whose vehicle detector returns one tracked box per frame and whose plate reader is ``read``."""
    from types import SimpleNamespace

    import torch
    from ivvsp_vision import pipeline as P

    todo = iter(boxes)

    class Boxes:
        def __init__(self, b):
            self.xyxy, self.id = torch.tensor([b], dtype=torch.float), torch.tensor([1.0])
            self.cls, self.conf = torch.tensor([2.0]), torch.tensor([0.9])

    monkeypatch.setattr("ultralytics.YOLO", lambda _: SimpleNamespace(
        track=lambda *a, **k: [SimpleNamespace(boxes=Boxes(next(todo)))], embed=lambda *a, **k: [torch.ones(4)]))
    monkeypatch.setattr(P, "PlateReader", lambda device: SimpleNamespace(read=read))
    sent = []
    return P.VehiclePipeline("cam", sent.append, device="cpu"), sent


def test_plate_is_read_on_a_car_driving_away_from_a_slow_camera(monkeypatch):
    from datetime import datetime, timedelta, timezone

    from ivvsp_vision.anpr import PlateRead

    # The box shrinks all the time. The plate comes into view only in the fourth frame, at 5 frames a second.
    boxes = [(0, 0, 600 - 60 * i, 600 - 60 * i) for i in range(8)]
    looks = []

    def read(crop, min_aspect=None):
        looks.append(crop.shape[1])
        return PlateRead("LEA1856", "", 0.8, 0.9, (0, 0, 90, 30), crop[:30, :90]) if len(looks) >= 4 else None

    pipe, sent = _pipeline(monkeypatch, boxes, read)
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for i in range(len(boxes)):
        pipe.process(np.zeros((720, 720, 3), np.uint8), t0 + timedelta(seconds=i / 5))
    assert [p["plate"] for p in sent] == ["LEA1856"]
    assert len(looks) == 6                                    # three matching reads, then it stops looking


def test_a_parked_car_without_a_plate_in_view_is_checked_less_often(monkeypatch):
    from datetime import datetime, timedelta, timezone

    looks = []
    pipe, _ = _pipeline(monkeypatch, [(0, 0, 300, 300)] * 200, lambda crop, min_aspect=None: looks.append(1))
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for i in range(200):
        pipe.process(np.zeros((320, 320, 3), np.uint8), t0 + timedelta(seconds=i / 5))
    assert 24 < len(looks) < 70                               # 200 frames over 40 s: every frame at first, then one a second


def test_tracker_keeps_a_fast_car_on_a_slow_camera():
    from types import SimpleNamespace

    import yaml
    from ivvsp_vision.pipeline import TRACKER
    from ultralytics.engine.results import Boxes
    from ultralytics.trackers.byte_tracker import BYTETracker

    tracker = BYTETracker(SimpleNamespace(**yaml.safe_load(TRACKER.read_text())))
    seen = []
    for i in range(8):                 # each box overlaps the one before by a quarter of the area of both
        box = np.array([[500, 180 * i, 800, 180 * i + 300, 0.6, 2]], np.float32)
        seen.append([int(t[4]) for t in tracker.update(Boxes(box, (1800, 1920)), np.zeros((1800, 1920, 3), np.uint8))])
    assert all(ids == seen[0] and len(ids) == 1 for ids in seen)


def test_one_clear_read_beats_two_poor_reads_with_the_same_mistake():
    from types import SimpleNamespace

    from ivvsp_vision.pipeline import TrackInfo, VehiclePipeline

    pipe, t = VehiclePipeline.__new__(VehiclePipeline), TrackInfo(track_id=1, first_seen=None)
    for text, conf in (("EYT7400", 0.47), ("EYT7400", 0.67), ("CYT7400", 0.85)):
        pipe._add_read(t, SimpleNamespace(text=text, ocr_conf=conf, crop=None, box=None))
    assert t.plate == "CYT7400"


# ------------------------------------------------------------------ live view
def test_preview_refuses_unsigned_requests():
    import time
    import urllib.error
    import urllib.request

    from ivvsp_vision.worker import Preview, preview_signature

    p = Preview(0)
    try:
        p.push(np.zeros((48, 64, 3), np.uint8))
        base = f"http://127.0.0.1:{p.server.server_address[1]}/snapshot.jpg"
        soon, past = int(time.time()) + 60, int(time.time()) - 1
        good = urllib.request.urlopen(f"{base}?expires={soon}&sig={preview_signature(p.key, soon)}")
        assert good.status == 200 and good.read().startswith(b"\xff\xd8")
        for query in ("", f"?expires={soon}", f"?expires={soon}&sig=bad", "?expires=x&sig=y",
                      f"?expires={past}&sig={preview_signature(p.key, past)}",
                      f"?expires={soon + 1}&sig={preview_signature(p.key, soon)}"):
            with pytest.raises(urllib.error.HTTPError) as err:
                urllib.request.urlopen(base + query)
            assert err.value.code == 403
    finally:
        p.server.shutdown()
