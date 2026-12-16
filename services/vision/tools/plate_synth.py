"""Synthetic Pakistani number plates for training the plate recogniser.

Draws the plate styles seen on Lahore roads (Punjab green-strip one- and two-line, yellow commercial, Islamabad blue
strip, Sindh yellow, black plates with italic white letters, square motorcycle plates, plain custom plates), then
damages them the way a street camera does: perspective, the plate detector's loose crop, blur, low resolution, JPEG,
glare and noise. Returns (grey image INPUT_H x INPUT_W, registration).
"""
from __future__ import annotations

import random
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONT_DIR = Path("C:/Windows/Fonts")
UPRIGHT = ["bahnschrift.ttf", "arialbd.ttf", "ARIALNB.TTF", "calibrib.ttf", "consolab.ttf", "framd.ttf",
           "FRAMDCN.TTF", "segoeuib.ttf", "tahomabd.ttf", "verdanab.ttf", "trebucbd.ttf", "ariblk.ttf", "impact.ttf",
           "Candarab.ttf", "corbelb.ttf", "arial.ttf", "ARIALN.TTF"]
ITALIC = ["arialbi.ttf", "ARIALNBI.TTF", "calibriz.ttf", "georgiaz.ttf", "trebucbi.ttf", "verdanaz.ttf",
          "consolaz.ttf", "corbelz.ttf", "segoeuiz.ttf", "Candaraz.ttf"]
PLATE_LIKE = ["bahnschrift.ttf", "bahnschrift.ttf", "FRAMDCN.TTF", "ARIALNB.TTF", "ARIALN.TTF", "arialbd.ttf"]
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
# area codes common on Lahore roads; the rest are random so the model is not tied to a list
COMMON = ["LE", "LEA", "LEB", "LEC", "LED", "LEE", "LEF", "LEH", "LES", "LET", "LEJ", "LEK", "LEL", "LEM", "LEN", "LEP",
          "LER", "LEV", "LEW", "LEX", "LEY", "LEZ", "LZR", "LRV", "LRQ", "LRR", "LWC", "LWK", "LOR", "MN", "MNA", "MNB",
          "MND", "MNE", "MNL", "RIP", "RIS", "RIT", "RIM", "RIV", "RIW", "RIY", "RLD", "FSA", "FSD", "FDA", "GAM", "GAZ",
          "GAT", "SLF", "SGD", "BRA", "BRS", "KAB", "AAB", "APT", "ARD", "AVA", "AJJ", "IDD", "IDJ", "BCX", "BF", "JJ",
          "CAA", "SPK", "TA", "VU", "VR", "VX", "EW", "MUL", "SKT", "GRW", "BWP", "AEW", "AEV", "AMU"]
_cache: dict = {}


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    key = (name, size)
    if key not in _cache:
        _cache[key] = ImageFont.truetype(str(FONT_DIR / name), size)
    return _cache[key]


def random_registration(rng: random.Random) -> tuple[str, str]:
    if rng.random() < 0.65:
        letters = rng.choice(COMMON)
    else:
        letters = "".join(rng.choice(LETTERS) for _ in range(3 if rng.random() < 0.75 else 2))
    digits = "".join(rng.choice("0123456789") for _ in range(4 if rng.random() < 0.65 else 3))
    return letters, digits


def text_size(draw: ImageDraw.ImageDraw, text: str, f) -> tuple[int, int, int, int]:
    return draw.textbbox((0, 0), text, font=f)


def draw_text(draw, xy, text, f, fill, anchor="la"):
    if anchor == "la":          # place the ink (not the font's ascent box) with its top-left corner at xy
        x0, y0, _, _ = draw.textbbox((0, 0), text, font=f)
        xy = (xy[0] - x0, xy[1] - y0)
    draw.text(xy, text, font=f, fill=fill, anchor=anchor)


def fit_font(draw, name, text, max_w, max_h, start=120):
    size = start
    while size > 8:
        f = font(name, size)
        x0, y0, x1, y1 = text_size(draw, text, f)
        if x1 - x0 <= max_w and y1 - y0 <= max_h:
            return f
        size = int(size * 0.92)
    return font(name, 8)


def _strip(draw, rng, w, h, colour):
    sw = int(w * rng.uniform(0.13, 0.2))
    draw.rectangle([0, 0, sw, h], fill=colour)
    if rng.random() < 0.8:      # provincial emblem: a blob of lighter colour
        cx, cy, r = sw // 2, int(h * rng.uniform(0.3, 0.5)), int(sw * rng.uniform(0.25, 0.4))
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=tuple(min(255, c + rng.randint(60, 140)) for c in colour))
    if rng.random() < 0.5:
        draw_text(draw, (sw // 2, int(h * 0.88)), rng.choice(["PUNJAB", "ICT", "SINDH"]), font("arial.ttf",
                  max(8, h // 14)), (230, 230, 230), anchor="mm")
    return sw


def render(rng: random.Random) -> tuple[Image.Image, str]:
    letters, digits = random_registration(rng)
    year = f"{rng.randint(1, 24):02d}"
    style = rng.choices(["punjab2", "punjab1", "bike", "ict", "sindh", "black", "plain"],
                        weights=[30, 14, 16, 10, 7, 11, 12])[0]
    ink = (rng.randint(0, 50),) * 3
    if style == "bike":
        w, h = rng.randint(200, 260), rng.randint(160, 210)
    elif style in ("punjab2",) or (style in ("black", "plain") and rng.random() < 0.5):
        w, h = rng.randint(280, 340), rng.randint(140, 170)
        style += "" if style == "punjab2" else "_2"
    else:
        w, h = rng.randint(340, 420), rng.randint(95, 130)
    two_line = style in ("punjab2", "bike", "black_2", "plain_2")
    bg = (rng.randint(215, 255),) * 3
    if style in ("sindh",) or (style in ("punjab2", "punjab1", "bike") and rng.random() < 0.2):
        bg = (rng.randint(210, 250), rng.randint(170, 215), rng.randint(0, 60))
    if style.startswith("black"):
        bg, ink = (rng.randint(0, 45),) * 3, (rng.randint(200, 255),) * 3
    img = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(img)
    x0 = int(w * 0.04)
    if style in ("punjab2", "punjab1", "bike") and rng.random() < 0.9:
        x0 = _strip(d, rng, w, h, (rng.randint(0, 40), rng.randint(110, 170), rng.randint(60, 110))) + int(w * 0.03)
    elif style == "ict":
        x0 = _strip(d, rng, w, h, (rng.randint(20, 80), rng.randint(130, 190), rng.randint(190, 240))) + int(w * 0.03)
    fname = rng.choice(ITALIC if style.startswith("black") and rng.random() < 0.7 else
                       (PLATE_LIKE if rng.random() < 0.5 else UPRIGHT))
    sep = rng.choice([" ", " ", "-", "·", ""]) if not two_line else ""
    avail_w = w - x0 - int(w * 0.05)
    if two_line:
        top_h, bot_h = int(h * rng.uniform(0.34, 0.42)), int(h * rng.uniform(0.38, 0.46))
        ft = fit_font(d, fname, letters, avail_w * 0.62, top_h)
        fb = fit_font(d, fname, digits, avail_w * 0.95, bot_h)
        ty = int(h * rng.uniform(0.06, 0.12))
        draw_text(d, (x0 + rng.randint(0, 12), ty), letters, ft, ink)
        if rng.random() < 0.85:     # year, small, top right
            lx1 = x0 + text_size(d, letters, ft)[2]
            fy = font(fname, max(10, int(top_h * rng.uniform(0.4, 0.6))))
            draw_text(d, (min(w - 30, lx1 + rng.randint(8, 30)), ty + rng.randint(0, 10)), rng.choice(["· ", "- ", ""])
                      + year, fy, ink)
        bb = text_size(d, digits, fb)
        by = min(h - int(h * 0.05) - (bb[3] - bb[1]), ty + top_h + int(h * rng.uniform(0.04, 0.1)))
        draw_text(d, (x0 + rng.randint(0, 12), by), digits, fb, ink)
    else:
        text = letters + sep + digits
        main_h = int(h * rng.uniform(0.5, 0.68))
        f = fit_font(d, fname, text + "  ", avail_w, main_h)
        ty = int(h * rng.uniform(0.08, 0.2))
        if style == "punjab1" and rng.random() < 0.7:      # year as a small mark between letters and number
            draw_text(d, (x0, ty), letters, f, ink)
            lx1 = x0 + text_size(d, letters, f)[2]
            fy = font(fname, max(10, main_h // 3))
            draw_text(d, (lx1 + 4, ty), year, fy, ink)
            draw_text(d, (lx1 + text_size(d, year, fy)[2] + rng.randint(8, 20), ty), digits, f, ink)
        else:
            draw_text(d, (x0 + rng.randint(0, 10), ty), text, f, ink)
        sub = {"ict": "ICT-ISLAMABAD", "sindh": "SINDH"}.get(style, rng.choice(["", "", "PUNJAB", "ISLAMABAD"]))
        if sub:
            fs = font("arialbd.ttf", max(9, int(h * 0.14)))
            draw_text(d, (x0 + avail_w // 2, int(h * 0.9)), sub, fs, ink, anchor="mm")
    if style in ("plain_2",) and rng.random() < 0.5:
        draw_text(d, (w // 2, 3), rng.choice(["PUNJAB", "ICT", "GOVT OF PUNJAB"]), font("arial.ttf", max(9, h // 10)),
                  ink, anchor="mt")
    if rng.random() < 0.8:      # border
        d.rounded_rectangle([1, 1, w - 2, h - 2], radius=rng.randint(0, 14), outline=ink if rng.random() < 0.7 else
                            (90, 90, 90), width=rng.randint(2, 6))
    for _ in range(rng.randint(0, 3)):      # rivets / stickers
        cx, cy, r = rng.randint(0, w), rng.randint(0, h), rng.randint(2, 7)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(rng.randint(80, 200),) * 3)
    return img, letters + digits


def degrade(img: Image.Image, rng: random.Random, backgrounds: np.ndarray | None, out_hw: tuple[int, int]) -> np.ndarray:
    a = np.asarray(img.convert("RGB"))[:, :, ::-1].copy()
    h, w = a.shape[:2]
    # put the plate on a background with a margin, warp it, then crop like the plate detector does (8% pad, jittered)
    m = int(max(h, w) * 0.35)
    if backgrounds is not None and len(backgrounds) and rng.random() < 0.8:
        bg = backgrounds[rng.randrange(len(backgrounds))]
        bh, bw = bg.shape[:2]
        y, x = rng.randint(0, max(0, bh - 1 - (h + 2 * m) // 2)), rng.randint(0, max(0, bw - 1 - (w + 2 * m) // 2))
        canvas = cv2.resize(bg[y:y + (h + 2 * m) // 2, x:x + (w + 2 * m) // 2], (w + 2 * m, h + 2 * m))
    else:
        canvas = np.full((h + 2 * m, w + 2 * m, 3), rng.randint(0, 255), np.uint8)
    canvas[m:m + h, m:m + w] = a
    j = 0.08 * min(w, h) if rng.random() < 0.7 else 0.18 * min(w, h)
    src = np.float32([[m, m], [m + w, m], [m + w, m + h], [m, m + h]])
    dst = src + np.float32([[rng.uniform(-j, j), rng.uniform(-j, j)] for _ in range(4)])
    ang = np.deg2rad(rng.uniform(-8, 8))
    c = np.float32([m + w / 2, m + h / 2])
    rot = np.float32([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]])
    dst = (dst - c) @ rot.T + c
    canvas = cv2.warpPerspective(canvas, cv2.getPerspectiveTransform(src, dst), (canvas.shape[1], canvas.shape[0]),
                                 borderMode=cv2.BORDER_REPLICATE)
    x1, y1 = dst.min(0)
    x2, y2 = dst.max(0)
    pw, ph = (x2 - x1), (y2 - y1)
    px = lambda: rng.uniform(-0.04, 0.16)          # noqa: E731
    cx1, cy1 = int(max(0, x1 - pw * px())), int(max(0, y1 - ph * px()))
    cx2, cy2 = int(min(canvas.shape[1], x2 + pw * px())), int(min(canvas.shape[0], y2 + ph * px()))
    a = canvas[cy1:cy2, cx1:cx2]
    # lighting: brightness / contrast / colour cast, sometimes a shadow or glare band
    a = a.astype(np.float32) * rng.uniform(0.5, 1.1) + rng.uniform(-30, 30)
    a *= np.float32([rng.uniform(0.85, 1.15) for _ in range(3)])
    if rng.random() < 0.3:
        hh, ww = a.shape[:2]
        xs = np.linspace(0, 1, ww)[None, :, None]
        edge, soft = rng.uniform(0.2, 0.8), rng.uniform(0.02, 0.2)
        a *= 1 - rng.uniform(0.2, 0.55) * (1 / (1 + np.exp(-(xs - edge) / soft)) if rng.random() < 0.5
                                           else 1 / (1 + np.exp((xs - edge) / soft)))
    a = np.clip(a, 0, 255).astype(np.uint8)
    # resolution: street video plates are often 30-80 px wide
    target_w = int(np.exp(rng.uniform(np.log(36), np.log(220))))
    s = target_w / a.shape[1]
    small = cv2.resize(a, (max(8, target_w), max(6, int(a.shape[0] * s))), interpolation=cv2.INTER_AREA)
    if rng.random() < (0.45 if target_w > 70 else 0.15):     # a small plate is already blurred by the resize
        k = 3 if target_w < 110 or rng.random() < 0.6 else 5
        if rng.random() < 0.5:
            small = cv2.GaussianBlur(small, (k, k), rng.uniform(0.3, 0.9))
        else:                       # motion blur
            kern = np.zeros((k, k), np.float32)
            kern[k // 2, :] = 1 / k
            M = cv2.getRotationMatrix2D((k / 2 - 0.5, k / 2 - 0.5), rng.uniform(0, 180), 1)
            small = cv2.filter2D(small, -1, cv2.warpAffine(kern, M, (k, k)))
    if rng.random() < 0.5:
        small = np.clip(small + np.random.default_rng(rng.randrange(1 << 30)).normal(0, rng.uniform(2, 8),
                        small.shape), 0, 255).astype(np.uint8)
    if rng.random() < 0.7:
        ok, enc = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, rng.randint(25, 90)])
        small = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    grey = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    if rng.random() < 0.1:
        grey = 255 - grey if rng.random() < 0.3 else grey
    return cv2.resize(grey, (out_hw[1], out_hw[0]), interpolation=cv2.INTER_CUBIC)


def sample(seed: int, backgrounds: np.ndarray | None, out_hw: tuple[int, int]) -> tuple[np.ndarray, str]:
    rng = random.Random(seed)
    img, text = render(rng)
    if rng.random() < 0.2:
        img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 0.8)))
    return degrade(img, rng, backgrounds, out_hw), text
