"""Pakistani number-plate recogniser trained for this project (see tools/train_plate_ocr.py).

It reads a plate crop, as the plate detector cuts it, straight to the registration: 2-3 area letters and a 3-4 digit
number ('LEA 16 / 4861' -> LEA4861). The year and words such as PUNJAB or ICT-ISLAMABAD are not part of the output,
so the network learns to ignore them. One- and two-line plates are read the same way: instead of reading characters
left to right (which breaks on two-line plates) it has one classifier per character position: three letter slots and
four digit slots, where the last of each may be empty.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import torch
from torch import nn

LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
DIGITS = "0123456789"
N_LETTER_SLOTS, N_DIGIT_SLOTS = 3, 4
BLANK_L, BLANK_D = len(LETTERS), len(DIGITS)      # class index meaning 'no character in this slot'
MIN_LETTERS, MIN_DIGITS = 2, 3                   # slots before these must hold a character
INPUT_H, INPUT_W = 64, 128


def _block(cin: int, cout: int) -> nn.Sequential:
    return nn.Sequential(
        nn.Conv2d(cin, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
        nn.Conv2d(cout, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
        nn.MaxPool2d(2))


class PlateNet(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        # a light single-conv stem at full resolution keeps training memory small enough for a 4 GB laptop GPU
        stem = nn.Sequential(nn.Conv2d(1, 24, 3, padding=1, bias=False), nn.BatchNorm2d(24), nn.ReLU(inplace=True),
                             nn.MaxPool2d(2))
        self.features = nn.Sequential(stem, _block(24, 64), _block(64, 128), _block(128, 192))  # -> 4x8
        self.neck = nn.Sequential(nn.Flatten(), nn.Dropout(0.3), nn.Linear(192 * 4 * 8, 512), nn.ReLU(inplace=True),
                                  nn.Dropout(0.3))
        self.letters = nn.Linear(512, N_LETTER_SLOTS * (len(LETTERS) + 1))
        self.digits = nn.Linear(512, N_DIGIT_SLOTS * (len(DIGITS) + 1))

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        z = self.neck(self.features(x))
        return (self.letters(z).view(-1, N_LETTER_SLOTS, len(LETTERS) + 1),
                self.digits(z).view(-1, N_DIGIT_SLOTS, len(DIGITS) + 1))


def encode(text: str) -> tuple[list[int], list[int]]:
    """'LEA4861' -> letter targets [11, 4, 0], digit targets [4, 8, 6, 1]."""
    letters = "".join(c for c in text if c.isalpha())
    digits = "".join(c for c in text if c.isdigit())
    if not (MIN_LETTERS <= len(letters) <= N_LETTER_SLOTS and MIN_DIGITS <= len(digits) <= N_DIGIT_SLOTS):
        raise ValueError(f"not a registration this model can read: {text!r}")
    return ([LETTERS.index(c) for c in letters] + [BLANK_L] * (N_LETTER_SLOTS - len(letters)),
            [DIGITS.index(c) for c in digits] + [BLANK_D] * (N_DIGIT_SLOTS - len(digits)))


def resize_grey(crop: np.ndarray) -> np.ndarray:
    """BGR (or grey) crop -> uint8 1 x H x W, the network's input size."""
    grey = crop if crop.ndim == 2 else cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    interp = cv2.INTER_AREA if grey.shape[1] > INPUT_W else cv2.INTER_CUBIC
    return cv2.resize(grey, (INPUT_W, INPUT_H), interpolation=interp)[None]


def normalise(x: torch.Tensor) -> torch.Tensor:
    return x.float() / 127.5 - 1.0


def _decode(lp: torch.Tensor, dp: torch.Tensor) -> tuple[str, float]:
    """Probabilities for one plate -> (text, confidence = the least certain character's probability)."""
    lp, dp = lp.clone(), dp.clone()
    lp[:MIN_LETTERS, BLANK_L] = 0          # the first slots must hold a character
    dp[:MIN_DIGITS, BLANK_D] = 0
    li, di = lp.argmax(-1).tolist(), dp.argmax(-1).tolist()
    probs = [float(lp[i, c]) for i, c in enumerate(li)] + [float(dp[i, c]) for i, c in enumerate(di)]
    letters = "".join(LETTERS[c] for c in li if c != BLANK_L)
    digits = "".join(DIGITS[c] for c in di if c != BLANK_D)
    return letters + digits, min(probs)


class PlateRecognizer:
    def __init__(self, weights: Path, device: str | int = "cpu") -> None:
        self.device = torch.device(f"cuda:{device}" if isinstance(device, int) or str(device).isdigit()
                                   else device) if torch.cuda.is_available() else torch.device("cpu")
        self.model = PlateNet()
        state = torch.load(str(weights), map_location="cpu", weights_only=True)
        self.model.load_state_dict(state["model"] if "model" in state else state)
        self.model.to(self.device).eval()

    @torch.inference_mode()
    def read_batch(self, crops: list[np.ndarray]) -> list[tuple[str, float]]:
        if not crops:
            return []
        x = torch.from_numpy(np.stack([resize_grey(c) for c in crops])).to(self.device)
        lp, dp = self.model(normalise(x))
        lp, dp = lp.softmax(-1).cpu(), dp.softmax(-1).cpu()
        return [_decode(lp[i], dp[i]) for i in range(len(crops))]

    def read(self, crop: np.ndarray) -> tuple[str, float]:
        return self.read_batch([crop])[0]
