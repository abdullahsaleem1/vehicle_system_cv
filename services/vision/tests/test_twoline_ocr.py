"""The reader for two-line plates, and its place in the vote."""
import sys
from pathlib import Path

import numpy as np
import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ivvsp_vision import anpr  # noqa: E402
from ivvsp_vision import twoline_ocr as two  # noqa: E402


def slots(text, letters=3, digits=4):
    """Sure probabilities for a registration such as 'LEA186'."""
    a, b = np.full((3, 27), .001), np.full((4, 11), .001)
    area = "".join(c for c in text if c.isalpha()).ljust(letters)
    number = "".join(c for c in text if c.isdigit()).ljust(digits)
    for i, c in enumerate(area):
        a[i, two.LETTERS.index(c)] = .9
    for i, c in enumerate(number):
        b[i, two.DIGITS.index(c)] = .9
    return a, b


@pytest.mark.parametrize("text", ["LEA1856", "LE186", "MNA2206"])
def test_decode(text):
    assert two.decode(*slots(text)) == (text, pytest.approx(.9))


def test_first_places_are_never_empty():
    a, b = slots("LEA1856")
    a[0] = .001
    a[0, 0], a[0, 5] = .9, .05                    # 'empty' looks best, but a registration can't start with nothing
    text, conf = two.decode(a, b)
    assert text == "EEA1856" and conf == pytest.approx(.05)


def test_looks_keep_size_and_even_out_contrast():
    x = torch.from_numpy(two.prepare(np.random.default_rng(0).integers(0, 255, (40, 50, 3), np.uint8)))[None, None]
    y = two.look(x)
    assert y.shape == (len(two.LOOKS), 1, two.INPUT_H, two.INPUT_W)
    assert abs(float(y.mean())) < .01


class Says:
    def __init__(self, text, conf):
        self.answer, self.asked = (text, conf), 0

    def read(self, crop):
        self.asked += 1
        return self.answer


def reader(world, own, third):
    r = anpr.PlateReader.__new__(anpr.PlateReader)
    r.engine, r.world, r.recognizer, r.two_line = "vote", world, own, third
    r._ocr = lambda crop: ("", 0.0)
    return r


def test_only_square_plates_go_to_the_two_line_reader():
    third = Says("LEA1856", .9)
    r = reader(Says("LEB1000", .3), Says("LEC2000", .2), third)
    assert r.read_text(np.zeros((40, 120, 3), np.uint8))[0] == "" and third.asked == 0
    assert r.read_text(np.zeros((40, 50, 3), np.uint8))[0] == "LEA1856" and third.asked == 1


def test_works_without_the_two_line_weights():
    r = reader(Says("LEB1000", .8), Says("LEB1000", .7), None)
    assert r.read_text(np.zeros((40, 50, 3), np.uint8))[0] == "LEB1000"


@pytest.mark.skipif(not anpr.TWO_LINE_WEIGHTS.exists(), reason="weights not downloaded")
def test_reads_a_drawn_plate():
    import cv2
    plate = np.full((150, 200, 3), 235, np.uint8)
    cv2.putText(plate, "LEA", (38, 68), cv2.FONT_HERSHEY_SIMPLEX, 2, (20, 20, 20), 9)
    cv2.putText(plate, "1856", (22, 132), cv2.FONT_HERSHEY_SIMPLEX, 2, (20, 20, 20), 9)
    text, conf = two.TwoLineRecognizer(anpr.TWO_LINE_WEIGHTS).read(plate)
    assert text == "LEA1856" and conf > .5
