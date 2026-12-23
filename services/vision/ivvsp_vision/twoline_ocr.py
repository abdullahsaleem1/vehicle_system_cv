"""Reader for two-line, nearly square plates: motorcycles, rickshaws and some cars (see tools/train_twoline.py).

The other readers were made for wide one-line plates. This one looks for each character with its own attention map, so
the letters may stand above the digits and a city name on top is ignored. It gives three letter places and four digit
places; the last of each may be empty. ``anpr.py`` lets it vote with the other readers.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

LETTERS = " ABCDEFGHIJKLMNOPQRSTUVWXYZ"          # the first entry means 'nothing in this place'
DIGITS = " 0123456789"
INPUT_H, INPUT_W = 72, 96
# The plate detector's box is sometimes loose and the plate often leans, so the answer is the average over a few looks:
# (cut from every side, rotation in degrees)
LOOKS = tuple((cut, angle) for cut in (.08, .14, .2) for angle in (-5, 0, 5))


def _block(cin: int, cout: int, stride: int) -> nn.Sequential:
    return nn.Sequential(nn.Conv2d(cin, cout, 3, stride, 1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(True))


class TwoLineNet(nn.Module):
    def __init__(self, c: tuple[int, ...] = (32, 64, 128, 192)) -> None:
        super().__init__()
        self.f = nn.Sequential(
            _block(1, c[0], 1), _block(c[0], c[0], 2), _block(c[0], c[1], 1), _block(c[1], c[1], 2),
            _block(c[1], c[2], 1), _block(c[2], c[2], 2), _block(c[2], c[3], 1), _block(c[3], c[3], 1))      # -> 9 x 12
        self.pos = nn.Parameter(torch.zeros(1, c[3], INPUT_H // 8, INPUT_W // 8))
        self.att = nn.Conv2d(c[3], 7, 1)
        self.dp = nn.Dropout(.15)
        self.ctx = nn.GRU(c[3], 96, batch_first=True, bidirectional=True)
        self.let = nn.Linear(192, len(LETTERS))
        self.dig = nn.Linear(192, len(DIGITS))

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        f = self.f(x) + self.pos
        attention = self.att(f).flatten(2).softmax(-1)
        v = torch.einsum("bqn,bcn->bqc", attention, f.flatten(2))
        v = self.dp(self.ctx(v)[0] + v)
        return self.let(v[:, :3]), self.dig(v[:, 3:])


def prepare(crop: np.ndarray) -> np.ndarray:
    """BGR (or grey) crop -> the network's input, with the contrast evened out."""
    grey = crop if crop.ndim == 2 else cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    x = cv2.resize(grey, (INPUT_W, INPUT_H),
                   interpolation=cv2.INTER_LINEAR if grey.shape[1] < INPUT_W else cv2.INTER_AREA).astype(np.float32)
    return (x - x.mean()) / (x.std() + 8)


def look(x: torch.Tensor, cuts_and_angles: tuple = LOOKS) -> torch.Tensor:
    """One prepared plate (1 x 1 x H x W) -> one picture for each look."""
    turns = []
    for cut, angle in cuts_and_angles:
        s, a, r = 1 - 2 * cut, np.deg2rad(angle), INPUT_H / INPUT_W
        turns.append([[s * np.cos(a), -s * np.sin(a) * r, 0], [s * np.sin(a) / r, s * np.cos(a), 0]])
    grid = F.affine_grid(torch.tensor(np.array(turns), dtype=torch.float32), (len(turns), 1, INPUT_H, INPUT_W),
                         align_corners=False)
    out = F.grid_sample(x.expand(len(turns), -1, -1, -1), grid, align_corners=False, padding_mode="border")
    return (out - out.mean((2, 3), keepdim=True)) / (out.std((2, 3), keepdim=True) + .05)


def decode(letters: np.ndarray, digits: np.ndarray) -> tuple[str, float]:
    """Probabilities (3 x 27, 4 x 11) -> text and the confidence of its weakest character."""
    letters, digits = letters.copy(), digits.copy()
    letters[:2, 0] = digits[:3, 0] = 0             # a registration has at least two letters and three digits
    text = "".join(LETTERS[i] for i in letters.argmax(1)) + "".join(DIGITS[i] for i in digits.argmax(1))
    return text.replace(" ", ""), float(min(letters.max(1).min(), digits.max(1).min()))


class TwoLineRecognizer:
    def __init__(self, weights: Path) -> None:
        self.net = TwoLineNet()
        self.net.load_state_dict({k: v.float() for k, v in
                                  torch.load(weights, map_location="cpu", weights_only=True).items()})
        self.net.eval()

    @torch.inference_mode()
    def read(self, crop: np.ndarray) -> tuple[str, float]:
        letters, digits = self.net(look(torch.from_numpy(prepare(crop))[None, None]))
        # averaging logarithms: a character must be likely in every look, not only in one
        return decode(letters.log_softmax(-1).mean(0).softmax(-1).numpy(), digits.log_softmax(-1).mean(0).softmax(-1).numpy())
