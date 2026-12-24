"""The accident watcher around the network: when it reports, which vehicles it names, and who drove away."""
import base64
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import numpy as np
import pytest

torch = pytest.importorskip("torch")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ivvsp_vision.accident import GROUPS, AccidentWatcher, small_grey  # noqa: E402

START = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
CAR, OTHER, FAR = (300.0, 200.0, 380.0, 260.0), (370.0, 200.0, 450.0, 260.0), (20.0, 20.0, 60.0, 50.0)


class WhiteIsAnAccident:
    """Stands in for the network: a white patch in the judged moment's picture is an accident at that place."""
    calls = 0

    def look(self, x):
        self.calls += 1
        return torch.nn.functional.avg_pool2d(x[:, 1:2], 16)

    def judge(self, groups):
        return (groups[:, GROUPS.index(0)] - 0.8) * 100


def play(watcher, seconds, fps, crash_at, cars, start=0.0):
    """``cars``: second -> {track: box}. Returns the new and the finished accidents with the second they came."""
    new, ended = [], []
    for k in range(int(seconds * fps)):
        t = start + k / fps
        frame = np.zeros((360, 640, 3), np.uint8)
        if crash_at is not None and crash_at <= t < crash_at + 1.2:
            frame[192:256, 336:400] = 255
        a, b = watcher.update([(i, box, 0.9, 2, "car") for i, box in cars(t).items()], frame, START + timedelta(seconds=t))
        new += [(t, x) for x in a]
        ended += [(t, x) for x in b]
    return new, ended


@pytest.mark.parametrize("fps", [4, 6, 15, 25])
def test_one_accident_is_reported_once_and_in_time(fps):
    net = WhiteIsAnAccident()
    new, _ = play(AccidentWatcher(net=net), 12, fps, 5.0, lambda t: {1: CAR, 2: OTHER, 3: FAR})
    assert len(new) == 1
    t, a = new[0]
    assert t - 5.0 < 4.0                                             # noticed within four seconds
    assert abs((a.at - START).total_seconds() - 5.0) < 0.8           # and dated to when it happened
    assert set(a.boxes) == {1, 2}
    assert 336 <= a.place[0] <= 400 and 192 <= a.place[1] <= 256
    assert net.calls <= 12 * 3 + 2                                   # the network looks 3 times a second at any frame rate


def test_a_slow_computer_still_shows_the_network_every_moment():
    """Two frames a second for the other models; the skipped ones reach the network as small grey pictures."""
    class Counting(WhiteIsAnAccident):
        def look(self, x):
            seen.append(round(float(x[0, 1].mean()) * 255))
            return super().look(x)

    seen = []
    watcher, small = AccidentWatcher(net=Counting()), []
    for k in range(60):                                              # 12 a second, each a little brighter than the one before
        frame, t = np.full((360, 640, 3), k, np.uint8), START + timedelta(seconds=k / 12)
        if k % 6:
            small.append((t, small_grey(frame)))
        else:
            watcher.update([], frame, t, small)
            small = []
    steps = np.diff(seen)
    assert len(seen) >= 12 and steps.min() >= 2 and steps.max() <= 6    # every look shows another moment, 4 frames apart on average


def test_nothing_happens_in_ordinary_traffic():
    assert play(AccidentWatcher(net=WhiteIsAnAccident()), 10, 10, None, lambda t: {1: CAR}) == ([], [])


def test_stricter_where_staff_said_no_accident():
    class Weak(WhiteIsAnAccident):
        def judge(self, groups):
            return torch.where(groups[:, GROUPS.index(0)] > 0.8, 1.0, -9.0)          # a score of 0.73
    place = [368 / 640, 224 / 360, 0.72]
    for places, alarms in (([], 1), ([place], 0), ([[0.1, 0.1, 0.72]], 1)):
        w = AccidentWatcher(net=Weak())
        w.false_places = places
        assert len(play(w, 12, 6, 5.0, lambda t: {})[0]) == alarms
    clear = AccidentWatcher(net=WhiteIsAnAccident())
    clear.false_places = [[*place[:2], 0.99]]
    assert len(play(clear, 12, 6, 5.0, lambda t: {})[0]) == 1                        # a clear accident is still reported


def test_who_drove_away():
    def cars(t):
        gone = CAR if t < 9 else tuple(v - (t - 9) * 60 if k % 2 == 0 else v for k, v in enumerate(CAR))
        return {2: OTHER, **({1: gone} if t < 14 else {})}
    _, ended = play(AccidentWatcher(net=WhiteIsAnAccident()), 60, 6, 5.0, cars)
    (_, a), = ended
    assert a.vehicles[2] == {"left_scene": False, "left_after_s": None}
    assert a.vehicles[1]["left_scene"] and 7 < a.vehicles[1]["left_after_s"] < 10


def test_a_vehicle_lost_at_the_place_is_not_called_a_runaway():
    """The tracker often loses a wrecked car. That is not proof that it drove off."""
    _, ended = play(AccidentWatcher(net=WhiteIsAnAccident()), 60, 6, 5.0, lambda t: {2: OTHER, **({1: CAR} if t < 7 else {})})
    assert 1 not in ended[0][1].vehicles and ended[0][1].vehicles[2]["left_scene"] is False


def test_a_gap_in_the_video_is_not_an_accident():
    w = AccidentWatcher(net=WhiteIsAnAccident())
    play(w, 3, 10, None, lambda t: {})
    new, _ = play(w, 0.6, 10, 60.0, lambda t: {}, start=60.0)        # the picture jumps; too little of it to judge yet
    assert new == []


def test_picture_size():
    for shape in ((1080, 1920, 3), (480, 640, 3), (1920, 1080, 3), (288, 352, 3)):
        g = small_grey(np.zeros(shape, np.uint8))
        assert g.shape[0] % 16 == 0 and g.shape[1] % 16 == 0 and g.size <= 640 * 370


def test_the_pipeline_sends_an_accident_and_then_who_left():
    from collections import Counter

    from ivvsp_vision.accident import Accident
    from ivvsp_vision.pipeline import VehiclePipeline
    pipe, sent = VehiclePipeline.__new__(VehiclePipeline), []
    pipe.camera_id, pipe.run, pipe.stats, pipe.on_incident = "0123456789", "run1", Counter(), sent.append
    a = Accident("acc-0", START, (340, 230, 80), 0.91, {1: CAR, 2: OTHER}, [np.zeros((360, 640, 3), np.uint8)] * 3,
                 vehicles={1: {"left_scene": True, "left_after_s": 8.0}})
    pipe._accident(a)
    pipe._accident_end(a)
    first, last = sent
    assert (first["event_type"], first["details"]["track_ids"], len(first["pictures_b64"])) == ("accident", [1, 2], 4)
    whole = cv2.imdecode(np.frombuffer(base64.b64decode(first["snapshot_b64"]), np.uint8), 1)
    assert whole.shape[0] > whole.shape[1] * 360 / 640 + 300          # the close-ups are under the picture
    assert not a.pictures[1].any()                                   # the marks are drawn on a copy
    assert last["details"] == {"accident": first["client_event_id"], "vehicles": [{"track_id": 1, "left_scene": True, "left_after_s": 8.0}]}
    assert last["client_event_id"] != first["client_event_id"] and last["occurred_at"]      # the edge queue needs both
