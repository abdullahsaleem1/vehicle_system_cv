"""Unit tests for the vision worker parts that need no GPU, weights or video."""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ivvsp_vision import fleet  # noqa: E402
from ivvsp_vision.anpr import normalise_registration  # noqa: E402
from ivvsp_vision.behaviour import BehaviourWatcher  # noqa: E402
from ivvsp_vision.global_ocr import vote  # noqa: E402
from ivvsp_vision.edge import EdgeQueue, Syncer  # noqa: E402
from ivvsp_vision.model2_bridge import to_payload  # noqa: E402
from ivvsp_vision.vehicle_reader import VehicleHeads  # noqa: E402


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


class Heads(VehicleHeads):
    """The trained heads with a fixed answer for each question."""

    def __init__(self, **answers):
        self.names = {"color": ["white", "red"], "body": ["hatchback", "sedan"], "kind": ["rickshaw", "car", "truck"],
                      "model": [["Suzuki", "Mehran"], ["Honda", "City"]]}
        self.answers = {"color": [0.1, 0.9], "body": [0.7, 0.3], "kind": [0, 1, 0], "model": [0.95, 0.05], **answers}

    color, body, kind, model = (lambda self, f, k=k: np.array(self.answers[k]) for k in ("color", "body", "kind", "model"))

    def signature(self, f):
        return f


F = np.array([0.6, 0.8])


def test_details_of_a_car():
    d = Heads().describe(F, 2)
    assert (d.color, d.make, d.model, d.body_type, d.signature) == ("red", "Suzuki", "Mehran", "hatchback", [0.6, 0.8])


def test_unsure_model_stays_unknown():
    d = Heads(model=[0.7, 0.3]).describe(F, 2)
    assert (d.make, d.model, d.model_confidence, d.body_type) == (None, None, None, "hatchback")


@pytest.mark.parametrize("cls,kind,body,has_model", [
    (3, [0, 1, 0], "motorcycle", False), (5, [0, 1, 0], "bus", False), (7, [0, 0.1, 0.9], "truck", False),
    (7, [0.95, 0.05, 0], "rickshaw", False), (7, [0.6, 0.4, 0], "hatchback", True),   # a pickup or van the detector calls a truck
])
def test_details_follow_the_detected_type(cls, kind, body, has_model):
    d = Heads(kind=kind).describe(F, cls)
    assert d.body_type == body and (d.model is not None) == has_model and (d.color is None) == (cls == 3)


def test_trained_heads_fit_together():
    h, f = VehicleHeads(), np.eye(512, dtype=np.float32)[:3]
    for name in ("color", "model", "body", "kind"):
        p = getattr(h, name)(f)
        assert p.shape == (3, len(h.names[name])) and np.allclose(p.sum(1), 1, atol=1e-4)
    assert np.allclose(np.linalg.norm(h.signature(f), axis=1), 1, atol=1e-4)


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
        track=lambda *a, **k: [SimpleNamespace(boxes=Boxes(next(todo)))], add_callback=lambda *a: None))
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


def test_the_next_car_at_the_same_spot_is_a_new_vehicle_on_a_slow_camera(monkeypatch):
    from datetime import datetime, timedelta, timezone

    from ivvsp_vision.anpr import PlateRead

    def read(crop, min_aspect=None):                          # each car is one flat grey, which stands for its plate
        text = {50: "LEA1856", 200: "MND464"}[int(crop[0, 0, 0])]
        return PlateRead(text, "", 0.8, 0.95, (0, 0, 90, 30), crop[:30, :90])

    pictures = []
    pipe, sent = _pipeline(monkeypatch, [(0, 0, 400, 400)] * 4 + [(0, 0, 300, 300)] * 4, read)
    monkeypatch.setattr(pipe.reader, "read", lambda crop, cls, was=pipe.reader.read: (
        pictures.append(int(crop[0, 0, 0])), was(crop, cls))[1])
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    # At 4 frames a second the tracker still remembers the first car 4 seconds later and gives its id to the second.
    for grey, start in ((50, 0), (200, 5)):
        for i in range(4):
            pipe.process(np.full((420, 420, 3), grey, np.uint8), t0 + timedelta(seconds=start + i / 4))
    assert [p["plate"] for p in sent] == ["LEA1856", "MND464"]
    assert pictures == [50, 200]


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


# ------------------------------------------------------------------ behaviour alerts
UP = {"name": "Up", "polygon": [[0, 0], [1, 0], [1, 1], [0, 1]], "direction": [[0.5, 1], [0.5, 0]], "no_stopping": True}


def drive(watcher, speed, seconds, fps=10, start=500.0):
    """One car, 100 px high, moving down the picture at ``speed`` px a second (negative: up)."""
    t0, out = datetime(2026, 1, 1, tzinfo=timezone.utc), []
    for n in range(int(seconds * fps)):
        y = start + speed * n / fps
        out += watcher.update([(1, (400, y, 520, y + 100), 0.9, 2, "car")], (1000, 1000), t0 + timedelta(seconds=n / fps))
    return [x["event_type"] for x in out]


@pytest.mark.parametrize("speed,start,want", [(60, 100, ["wrong_way"]), (-60, 800, [])])
def test_wrong_way_once(speed, start, want):
    assert drive(BehaviourWatcher([UP]), speed, 8, start=start) == want


def test_stopping_only_where_not_allowed():
    assert drive(BehaviourWatcher([UP]), 0, 40) == ["stopped_vehicle"]
    assert drive(BehaviourWatcher([UP]), 0, 15) == []                        # a short stop
    assert drive(BehaviourWatcher([{**UP, "no_stopping": False}]), 0, 40) == []
    assert drive(BehaviourWatcher(), 0, 40) == []                            # no lanes drawn


def test_new_lanes_apply_while_running():
    w = BehaviourWatcher()
    assert drive(w, 60, 4, start=100) == []
    w.set_lanes([UP])
    w.reset()
    assert drive(w, 60, 4, start=100) == ["wrong_way"]


@pytest.mark.parametrize("fps", [4, 25])
def test_wrong_way_at_other_frame_rates(fps):
    assert drive(BehaviourWatcher([UP]), 60, 12, fps=fps, start=50) == ["wrong_way"]


def test_pictures_use_the_detectors_box_not_the_trackers():
    from ivvsp_vision.pipeline import VehiclePipeline

    pipe = VehiclePipeline.__new__(VehiclePipeline)
    pipe.detected = np.array([[0, 0, 100, 100, 0.9, 2], [300, 0, 400, 100, 0.8, 2], [500, 0, 600, 100, 0.8, 2]], np.float32)
    assert pipe._detected_box([20, 20, 120, 120], float(np.float32(0.9))) == [0, 0, 100, 100]
    assert pipe._detected_box([480, 10, 580, 110], float(np.float32(0.8))) == [500, 0, 600, 100]      # same confidence
    assert pipe._detected_box([1, 2, 3, 4], 0.5) == [1, 2, 3, 4]


def test_two_line_plates_need_agreement():
    assert vote([("LEB1234", 0.9), ("LEB1234", 0.9), ("LEB1234", 0.9), ("X", 0.99)]) == ("LEB1234", 0.9)
    assert vote([("LEB1234", 0.9), ("LE", 0.9)])[1] == pytest.approx(0.3)      # one look alone is weak
    assert vote([("", 0.0), ("A1", 0.4)]) == ("", 0.0)


# ------------------------------------------------------------------ several cameras on one server
def test_fleet_reads_one_camera_per_line(tmp_path):
    f = tmp_path / "cameras.txt"
    f.write_text("# gates\nivd_a   # Gate 1\n\nivd_b --source '/cameras/gate 2.mp4' --loop\n")
    a, b = fleet.read_file(f)
    assert (a.key, a.options, a.port) == ("ivd_a", [], 8091)
    assert (b.key, b.options, b.port) == ("ivd_b", ["--source", "/cameras/gate 2.mp4", "--loop"], 8092)
    for text in ("", "ivd_a\nivd_a", "\n".join(f"ivd_{n}" for n in range(10))):
        f.write_text(text)
        with pytest.raises(SystemExit):
            fleet.read_file(f)


def test_fleet_starts_a_stopped_camera_again_after_a_growing_pause():
    code, starts = [None], []
    start = lambda command, env: starts.append(env["IVVSP_INGEST_TOKEN"]) or SimpleNamespace(poll=lambda: code[0])  # noqa: E731
    p = fleet.Program("ivd_a", [], 8091)
    fleet.step(p, 0, start)
    fleet.step(p, 1, start)
    assert starts == ["ivd_a"]
    code[0] = 1
    fleet.step(p, 2, start)
    fleet.step(p, 6, start)
    assert len(starts) == 1
    fleet.step(p, 7, start)
    assert len(starts) == 2
    fleet.step(p, 8, start)
    assert p.next_start == 8 + 15                # it stopped early again


def test_one_refused_event_does_not_hold_up_the_queue(tmp_path):
    q, sent = EdgeQueue(tmp_path / "q.sqlite3"), []
    for n in range(5):
        q.put({"client_event_id": str(n), "detected_at": "2026-01-01T00:00:00+00:00"})

    class Api:
        def edge_sync(self, body):
            ids = [e["client_event_id"] for e in body["events"]]
            if "2" in ids:
                raise requests.HTTPError(response=SimpleNamespace(status_code=422, text="bad"))
            sent.extend(ids)
            return {"inserted": len(ids), "duplicates": 0, "errors": 0}

    s = Syncer(Api(), q, "cam")
    s.start()
    deadline = time.time() + 5
    while q.size() and time.time() < deadline:
        time.sleep(0.02)
    s.stop_event.set()
    assert sent == ["0", "1", "3", "4"] and q.size() == 0


def test_batches_fit_in_one_request(tmp_path):
    q = EdgeQueue(tmp_path / "q.sqlite3")
    for n in range(4):
        q.put({"client_event_id": str(n), "detected_at": "x", "snapshot_b64": "a" * 1000})
    assert [i for i, _ in q.peek(200, 2500)] == [1, 2] and len(q.peek(200, 10)) == 1 and len(q.peek(3)) == 3


class SlowCamera:
    """25 frames a second, for ``seconds``."""

    def __init__(self, seconds):
        self.end, self.n = time.perf_counter() + seconds, 0

    def read(self):
        time.sleep(0.04)
        self.n += 1
        return (True, np.full((36, 64, 3), self.n, np.uint8)) if time.perf_counter() < self.end else (False, None)

    def release(self):
        self.n = -1


def test_live_video_never_falls_behind():
    from ivvsp_vision.pipeline import LiveSource

    cam = SlowCamera(1.0)
    live, seen, small = LiveSource(cam), [], []
    while True:
        ok, frame = live.read()
        if not ok:
            break
        seen.append(cam.n - int(frame[0, 0, 0]))
        small += live.skipped.take()
        time.sleep(0.2)                              # five a second is all this computer manages
    live.release()
    assert 4 <= len(seen) <= 8 and max(seen) <= 1 and cam.n == -1
    assert 8 <= len(small) <= 14 and all(b[0] - a[0] > timedelta(seconds=0.07) for a, b in zip(small, small[1:]))


def test_silent_camera_counts_as_ended():
    from ivvsp_vision.pipeline import LiveSource

    hang = SimpleNamespace(read=lambda: time.sleep(0.3) or (False, None), release=lambda: None)
    assert LiveSource(hang, timeout=0.05).read() == (False, None)
