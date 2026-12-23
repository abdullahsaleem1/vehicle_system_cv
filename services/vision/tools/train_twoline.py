"""Train the reader for two-line plates (ivvsp_vision/twoline_ocr.py) on plates that this script draws itself.

There is no public set of labelled Pakistani motorcycle plates, so none is used: the letters are drawn in many bold
fonts, and each picture is made as small, blurred, tilted and noisy as a plate is on a street camera. The motorcycle
plates from the Vehicle-Rear videos are for testing only and are never seen here.

    python services/vision/tools/train_twoline.py --fonts ~/fonts          # about 1 hour on 3 processor cores

``--fonts`` is a folder with .ttf files; ours were 28 open fonts from github.com/google/fonts such as Oswald, Teko,
Bebas Neue, Barlow Condensed, Rajdhani and Saira Condensed.
"""
from __future__ import annotations

import argparse
import random
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFont
from torch import nn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ivvsp_vision.twoline_ocr import DIGITS, INPUT_H, INPUT_W, LETTERS, TwoLineNet, prepare  # noqa: E402

AREAS = ["LE", "LEA", "LEB", "LEC", "LES", "LET", "LZR", "RIM", "MNA", "FSD", "KAB", "LXR", "LHR", "LXS", "LXT",
         "GAL", "AAB", "ADO"]
TOP_WORDS = ["PUNJAB", "LAHORE", "SINDH", "KARACHI", "ICT ISLAMABAD", "KPK", "PESHAWAR", "PR-CURITIBA",
             "SP-SAO PAULO", "RWP", "MULTAN", "FSD", "PAKISTAN", "GOVT OF PUNJAB"]
_fonts: list[str] = []
_cache: dict = {}


def pick_font(path: str, rnd: random.Random) -> ImageFont.FreeTypeFont:
    """The font, in one of three weights when the file has several."""
    if path not in _cache:
        font = ImageFont.truetype(path, 64)
        try:
            axes = font.get_variation_axes()
        except OSError:
            _cache[path] = [font]
        else:
            _cache[path] = []
            for weight in (500, 600, 700):
                f = ImageFont.truetype(path, 64)
                names = [a["name"].decode() if isinstance(a["name"], bytes) else a["name"] for a in axes]
                f.set_variation_by_axes([min(max(weight, a["minimum"]), a["maximum"]) if "eight" in name
                                         else a["default"] for a, name in zip(axes, names)])
                _cache[path].append(f)
    return rnd.choice(_cache[path])


def draw_line(text: str, h: float, w: float, rnd: random.Random, path: str, gap: float) -> np.ndarray:
    """The text as a mask, stretched to h x w."""
    font = pick_font(path, rnd)
    places, x = [], 0.0
    for c in text:
        box = font.getbbox(c)
        places.append((x - box[0], c))
        x += box[2] - box[0] + gap * 64
    picture = Image.new("L", (int(x - gap * 64) + 4, 110))
    pen = ImageDraw.Draw(picture)
    for left, c in places:
        pen.text((left + 2, 10), c, font=font, fill=255)
    mask = np.array(picture)
    rows = np.flatnonzero(mask.max(1) > 60)
    return cv2.resize(mask[rows[0]:rows[-1] + 1], (max(4, int(w)), max(4, int(h))), interpolation=cv2.INTER_AREA)


def draw_plate(letters: str, digits: str, rnd: random.Random) -> np.ndarray:
    """A clean plate, 0 to 1, 400 pixels wide."""
    pw = 400
    ph = int(pw * rnd.uniform(.62, 1.0))
    mask, path = np.zeros((ph, pw), np.float32), rnd.choice(_fonts)
    city = rnd.random() < .75
    y = ph * (rnd.uniform(.12, .2) if city else rnd.uniform(.04, .1))
    height = ph - y - ph * rnd.uniform(.03, .09)
    space = rnd.uniform(.03, .1) * height
    h1 = (height - space) * rnd.uniform(.42, .54)
    gap = rnd.uniform(.02, .25)

    def put(m: np.ndarray, top: float, strength: float = 1) -> None:
        x = int(np.clip((pw - m.shape[1]) / 2 + rnd.uniform(-.05, .05) * pw, 0, pw - m.shape[1]))
        top = int(top)
        m = m[:max(0, ph - top)]
        part = mask[top:top + m.shape[0], x:x + m.shape[1]]
        np.maximum(part, m * strength / 255, out=part)

    put(draw_line(letters, h1, pw * min(.92, len(letters) * rnd.uniform(.19, .29)), rnd, path, gap), y)
    put(draw_line(digits, height - space - h1, pw * min(.95, len(digits) * rnd.uniform(.17, .235)), rnd,
                  path if rnd.random() < .9 else rnd.choice(_fonts), gap), y + h1 + space)
    if city:
        put(draw_line(rnd.choice(TOP_WORDS), ph * rnd.uniform(.05, .1), pw * rnd.uniform(.3, .75), rnd,
                      rnd.choice(_fonts), .05), ph * .03, rnd.uniform(.4, 1))
    if rnd.random() < .6:                                                   # frame
        cv2.rectangle(mask, (2, 2), (pw - 3, ph - 3), rnd.uniform(.4, 1), rnd.randint(3, 9))
    for _ in range(rnd.choice([0, 0, 1, 2, 2, 4])):                         # screws
        cv2.circle(mask, (int(rnd.choice([.2, .8, .12, .88, .5]) * pw), int(rnd.choice([.08, .1, .92]) * ph)),
                   rnd.randint(6, 14), rnd.uniform(.4, 1), -1)
    ground, ink = ((rnd.uniform(.45, 1), rnd.uniform(0, .3)) if rnd.random() < .68
                   else (rnd.uniform(.05, .55), rnd.uniform(.7, 1)))
    if abs(ground - ink) < .28:
        ink = ground - .35 if ground > .5 else ground + .35
    plate = ground + (ink - ground) * np.clip(mask * rnd.uniform(.8, 1.1), 0, 1)
    plate = plate * (1 + np.linspace(-1, 1, pw) * rnd.uniform(-.15, .15))[None]
    return np.clip(plate * (1 + np.linspace(-1, 1, ph) * rnd.uniform(-.15, .15))[:, None], 0, 1).astype(np.float32)


def through_camera(plate: np.ndarray, rnd: random.Random) -> np.ndarray:
    """The plate as a street camera and the plate detector would give it: leaning, small, blurred, noisy."""
    ph, pw = plate.shape
    w, h = 400, 300

    def j(s: float) -> float:
        return rnd.uniform(-s, s)

    m = [rnd.uniform(-.02, .14 if rnd.random() < .6 else .3) for _ in range(4)]
    x0, x1, y0, y1 = m[0] * w, w * (1 - m[1]), m[2] * h, h * (1 - m[3])
    tilt, skew = j(.10) * h, j(.06) * w
    corners = np.float32([[x0 + skew, y0 - tilt], [x1 + skew, y0 + tilt], [x1 - skew, y1 + tilt], [x0 - skew, y1 - tilt]])
    corners += np.float32([[j(8), j(6)] for _ in range(4)])
    turn = cv2.getPerspectiveTransform(np.float32([[0, 0], [pw, 0], [pw, ph], [0, ph]]), corners)
    placed = cv2.warpPerspective(plate, turn, (w, h), flags=cv2.INTER_AREA)
    inside = cv2.warpPerspective(np.ones_like(plate), turn, (w, h))
    back = np.full((h, w), rnd.uniform(.02, .7), np.float32)
    for _ in range(3):
        cv2.circle(back, (rnd.randint(0, w), rnd.randint(0, h)), rnd.randint(20, 120), rnd.uniform(0, 1), -1)
    x = placed * inside + cv2.GaussianBlur(back, (0, 0), 8) * (1 - inside)

    small_w = int(rnd.triangular(26, 110, 48))
    small_h, zoom = max(14, int(small_w * rnd.uniform(.62, .95))), w / small_w
    x = cv2.GaussianBlur(x, (0, 0), max(.3, zoom * rnd.uniform(.25, .95)))
    n = int(zoom * rnd.uniform(.8, 3)) | 1
    if rnd.random() < .45 and n > 1:                                        # blur from movement
        k = np.zeros((n, n), np.float32)
        cv2.line(k, (0, n // 2), (n - 1, n // 2), 1, 1)
        k = cv2.warpAffine(k, cv2.getRotationMatrix2D((n / 2, n / 2), rnd.uniform(0, 180), 1), (n, n))
        x = cv2.filter2D(x, -1, k / max(k.sum(), 1e-3))
    x = cv2.resize(x, (small_w, small_h), interpolation=cv2.INTER_AREA)
    if rnd.random() < .35:                                                  # the camera's own sharpening
        x = np.clip(x + (x - cv2.GaussianBlur(x, (0, 0), 1.2)) * rnd.uniform(.5, 2), 0, 1)
    x = x * rnd.uniform(.45, 1.1) + rnd.uniform(-.05, .15)
    x = x + np.random.default_rng(rnd.randrange(1 << 30)).normal(0, rnd.uniform(.002, .03), x.shape)
    x = (np.clip(x, 0, 1) * 255).astype(np.uint8)
    if rnd.random() < .7:
        x = cv2.imdecode(cv2.imencode(".jpg", x, [cv2.IMWRITE_JPEG_QUALITY, rnd.randint(25, 90)])[1], 0)
    return x


def sample(seed: int) -> tuple[np.ndarray, list[int]]:
    rnd = random.Random(seed)
    letters = (rnd.choice(AREAS) if rnd.random() < .25
               else "".join(rnd.choice(LETTERS[1:]) for _ in range(3 if rnd.random() < .88 else 2)))
    digits = "".join(rnd.choice(DIGITS[1:]) for _ in range(4 if rnd.random() < .85 else 3))
    x = prepare(through_camera(draw_plate(letters, digits, rnd), rnd))
    target = ([LETTERS.index(c) for c in letters.ljust(3)] + [DIGITS.index(c) for c in digits.ljust(4)])
    return np.clip(x * 40 + 128, 0, 255).astype(np.uint8), target


def start(fonts: list[str]) -> None:
    cv2.setNumThreads(1)
    _fonts[:] = fonts


def vary(x: torch.Tensor) -> torch.Tensor:
    """A little more stretch, shift, lean, contrast and noise, new in every round."""
    b = len(x)
    t = torch.zeros(b, 2, 3)
    t[:, 0, 0], t[:, 1, 1] = 1 + (torch.rand(b) - .5) * .25, 1 + (torch.rand(b) - .5) * .25
    t[:, 0, 2], t[:, 1, 2] = (torch.rand(b) - .5) * .16, (torch.rand(b) - .5) * .16
    t[:, 0, 1], t[:, 1, 0] = (torch.rand(b) - .5) * .1, (torch.rand(b) - .5) * .1
    x = F.grid_sample(x, F.affine_grid(t, x.shape, align_corners=False), align_corners=False, padding_mode="border")
    return x * (1 + (torch.rand(b, 1, 1, 1) - .5) * .6) + torch.randn_like(x) * torch.rand(b, 1, 1, 1) * .25


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fonts", type=Path, required=True)
    ap.add_argument("--plates", type=int, default=51000)
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "models" / "twoline_ocr.pt")
    args = ap.parse_args()
    fonts = sorted(str(p) for p in args.fonts.glob("*.ttf"))
    if not fonts:
        ap.error(f"no .ttf files in {args.fonts}")
    with Pool(args.workers, start, (fonts,)) as pool:
        made = pool.map(sample, range(args.plates), chunksize=100)
    x = torch.from_numpy(np.stack([m[0] for m in made]))[:, None]
    y = torch.tensor([m[1] for m in made])
    held, batch = min(3000, len(x) // 10), 128                              # the first plates are kept for checking
    net = TwoLineNet()
    steps = (len(x) - held) // batch
    opt = torch.optim.AdamW(net.parameters(), 1e-3, weight_decay=.02)
    plan = torch.optim.lr_scheduler.OneCycleLR(opt, 2e-3, total_steps=args.epochs * steps + 1)
    for epoch in range(args.epochs):
        net.train()
        began, total = time.time(), 0.0
        order = torch.randperm(len(x) - held) + held
        for i in range(steps):
            pick = order[i * batch:(i + 1) * batch]
            a, b = net(vary((x[pick].float() - 128) / 40))
            loss = (F.cross_entropy(a.flatten(0, 1), y[pick, :3].flatten(), label_smoothing=.03)
                    + F.cross_entropy(b.flatten(0, 1), y[pick, 3:].flatten(), label_smoothing=.03))
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 5)
            opt.step()
            plan.step()
            total += loss.item()
        net.eval()
        with torch.inference_mode():
            a, b = net((x[:held].float() - 128) / 40)
        right = ((a.argmax(-1) == y[:held, :3]).all(1) & (b.argmax(-1) == y[:held, 3:]).all(1)).float().mean().item()
        print(f"round {epoch + 1}: loss {total / steps:.3f}, whole plate right {right:.1%}, {time.time() - began:.0f} s",
              flush=True)
        torch.save({k: v.half() if v.is_floating_point() else v for k, v in net.state_dict().items()}, args.out)


if __name__ == "__main__":
    main()
