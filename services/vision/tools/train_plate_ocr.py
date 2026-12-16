"""Train the Pakistani plate recogniser (ivvsp_vision/plate_ocr.py).

Data: synthetic plates (tools/plate_synth.py) plus the checked real crops in ocr_integration/plate_ocr_data. Real
plates are split by registration, so the real validation plates are never seen in training. The test sets (the 46
photos in ocr_integration/ground_truth.csv and the Chowk A/B and slideshow clips) are not used here at all.

    python services/vision/tools/train_plate_ocr.py                 # ~40 min on a 4 GB laptop GPU
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
import time
import zlib
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np
import torch
from torch import nn

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from ivvsp_vision.plate_ocr import INPUT_H, INPUT_W, PlateNet, _decode, encode, normalise, resize_grey  # noqa: E402
from plate_synth import sample  # noqa: E402

REPO = HERE.parents[2]
DATA = REPO / "ocr_integration" / "plate_ocr_data"
TRAIN_CLIPS = ["lahore_ring_road.mp4", "lahore_heavy_traffic.mp4"]      # backgrounds only; never the test clips
_bgs: np.ndarray | None = None


def load_backgrounds(n_per_clip: int = 40) -> np.ndarray:
    out = []
    for clip in TRAIN_CLIPS:
        cap = cv2.VideoCapture(str(REPO / "demo" / "videos" / clip))
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        for k in range(n_per_clip):
            cap.set(cv2.CAP_PROP_POS_FRAMES, k * total // n_per_clip)
            ok, f = cap.read()
            if ok:
                out.append(cv2.resize(f, (640, 360), interpolation=cv2.INTER_AREA))
    return np.stack(out)


def _init(bgs: np.ndarray) -> None:
    global _bgs
    _bgs = bgs


def _make(seed: int) -> tuple[np.ndarray, str]:
    return sample(seed, _bgs, (INPUT_H, INPUT_W))


def synthesize(n: int, seed0: int, bgs: np.ndarray, workers: int = 6) -> tuple[np.ndarray, list[str]]:
    with Pool(workers, initializer=_init, initargs=(bgs,)) as pool:
        res = pool.map(_make, range(seed0, seed0 + n), chunksize=256)
    return np.stack([r[0] for r in res]), [r[1] for r in res]


def augment_real(img: np.ndarray, rng: random.Random) -> np.ndarray:
    """A real crop, re-cut and re-damaged: crop jitter, lighting, lower resolution, blur, JPEG."""
    h, w = img.shape[:2]
    x1, y1 = int(w * rng.uniform(0, 0.08)), int(h * rng.uniform(0, 0.08))
    x2, y2 = int(w * (1 - rng.uniform(0, 0.08))), int(h * (1 - rng.uniform(0, 0.08)))
    a = img[y1:y2, x1:x2]
    if rng.random() < 0.5:
        ang = rng.uniform(-6, 6)
        M = cv2.getRotationMatrix2D((a.shape[1] / 2, a.shape[0] / 2), ang, 1.0)
        a = cv2.warpAffine(a, M, (a.shape[1], a.shape[0]), borderMode=cv2.BORDER_REPLICATE)
    a = np.clip(a.astype(np.float32) * rng.uniform(0.6, 1.2) + rng.uniform(-25, 25), 0, 255).astype(np.uint8)
    if rng.random() < 0.6:
        tw = int(np.exp(rng.uniform(np.log(36), np.log(max(40, min(a.shape[1], 200))))))
        small = cv2.resize(a, (tw, max(6, int(a.shape[0] * tw / a.shape[1]))), interpolation=cv2.INTER_AREA)
        if rng.random() < 0.5:
            ok, enc = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, rng.randint(30, 90)])
            small = cv2.imdecode(enc, cv2.IMREAD_GRAYSCALE)
        a = small
    if rng.random() < 0.2:
        a = cv2.GaussianBlur(a, (3, 3), rng.uniform(0.3, 0.8))
    return a


def load_real() -> tuple[list[tuple[np.ndarray, str]], list[tuple[np.ndarray, str]]]:
    train, val = [], []
    rows = list(csv.DictReader(open(DATA / "real_labels.csv")))
    per_plate = {p: sum(r["plate"] == p for r in rows) for p in {r["plate"] for r in rows}}
    seen: dict[str, int] = {}
    for r in rows:
        p = r["plate"]
        seen[p] = seen.get(p, 0) + 1
        if seen[p] > 12:            # one plate filmed many times (LES2476) must not dominate
            continue
        img = cv2.imread(str(DATA / "real" / r["file"]), cv2.IMREAD_GRAYSCALE)
        # split by plate (stable hash): about 1 plate in 6 is validation only, never a heavily repeated plate
        is_val = per_plate[p] <= 6 and zlib.crc32(p.encode()) % 6 == 0
        (val if is_val else train).append((img, p))
    return train, val


def targets(texts: list[str]) -> tuple[torch.Tensor, torch.Tensor]:
    enc = [encode(t) for t in texts]
    return torch.tensor([e[0] for e in enc]), torch.tensor([e[1] for e in enc])


@torch.inference_mode()
def accuracy(model: nn.Module, x: np.ndarray, texts: list[str], device) -> tuple[float, list[tuple[str, str]]]:
    model.eval()
    preds = []
    for i in range(0, len(x), 512):
        xb = torch.from_numpy(x[i:i + 512]).to(device)
        lp, dp = model(normalise(xb))
        lp, dp = lp.softmax(-1).cpu(), dp.softmax(-1).cpu()
        preds += [_decode(lp[j], dp[j])[0] for j in range(len(xb))]
    wrong = [(t, p) for t, p in zip(texts, preds) if t != p]
    return 1 - len(wrong) / max(1, len(texts)), wrong


def to_input(grey_images: list[np.ndarray] | np.ndarray) -> np.ndarray:
    return np.stack([resize_grey(g) for g in grey_images])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthetic", type=int, default=60_000)
    ap.add_argument("--epochs", type=int, default=20)
    ap.add_argument("--real-repeat", type=int, default=24, help="each real training crop is used this often per epoch")
    ap.add_argument("--batch", type=int, default=64)   # larger batches spill out of a 4 GB GPU and crawl
    ap.add_argument("--out", default=str(HERE.parent / "models" / "plate_ocr.pt"))
    ap.add_argument("--cache", default=str(REPO / "plate_detection" / "datasets" / "plate_ocr_synth.npz"))
    args = ap.parse_args()
    torch.manual_seed(0)
    rng = random.Random(0)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    cache = Path(args.cache)
    if cache.exists() and int(np.load(cache)["n"]) == args.synthetic:
        z = np.load(cache)
        sx, stexts, vx, vtexts = z["sx"], list(z["st"]), z["vx"], list(z["vt"])
        print(f"synthetic data from {cache}")
    else:
        t0 = time.time()
        bgs = load_backgrounds()
        sx, stexts = synthesize(args.synthetic, 0, bgs)
        vx, vtexts = synthesize(3000, 10_000_000, bgs)
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.savez(cache, sx=sx, st=np.array(stexts), vx=vx, vt=np.array(vtexts), n=args.synthetic)
        print(f"generated {len(sx)} + {len(vx)} synthetic plates in {time.time() - t0:.0f} s")
    sx_in = to_input(sx)
    vx_in = to_input(vx)
    sl, sd = targets(stexts)
    real_train, real_val = load_real()
    rv_in = to_input([g for g, _ in real_val])
    rv_texts = [t for _, t in real_val]
    print(f"real crops: {len(real_train)} train, {len(real_val)} validation "
          f"({len({t for _, t in real_val})} plates never seen in training)")

    model = PlateNet().to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=2e-3, weight_decay=1e-4)
    steps_per_epoch = (len(sx) + len(real_train) * args.real_repeat) // args.batch
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=2e-3, total_steps=args.epochs * steps_per_epoch,
                                                pct_start=0.15)
    ce = nn.CrossEntropyLoss(label_smoothing=0.05)
    torch.backends.cudnn.benchmark = True
    best, history = -1.0, []
    for epoch in range(1, args.epochs + 1):
        model.train()
        t0 = time.time()
        rx = to_input([augment_real(g, rng) for g, _ in real_train for _ in range(args.real_repeat)])
        rl, rd = targets([t for _, t in real_train for _ in range(args.real_repeat)])
        x_all = np.concatenate([sx_in, rx])
        l_all, d_all = torch.cat([sl, rl]), torch.cat([sd, rd])
        order = np.random.default_rng(epoch).permutation(len(x_all))
        total = 0.0
        for s in range(steps_per_epoch):
            idx = order[s * args.batch:(s + 1) * args.batch]
            xb = normalise(torch.from_numpy(x_all[idx]).to(device, non_blocking=True))
            if rng.random() < 0.5:      # small random shift, so the crop's exact framing does not matter
                xb = torch.roll(xb, shifts=(rng.randint(-3, 3), rng.randint(-5, 5)), dims=(2, 3))
            lb, db = l_all[idx].to(device), d_all[idx].to(device)
            # full precision: float16 autocast gives NaN with this torch/cuDNN build on the Turing laptop GPU
            lp, dp = model(xb)
            loss = ce(lp.reshape(-1, lp.shape[-1]), lb.reshape(-1)) + ce(dp.reshape(-1, dp.shape[-1]), db.reshape(-1))
            opt.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            opt.step()
            sched.step()
            total += float(loss.detach())
        syn_acc, _ = accuracy(model, vx_in, vtexts, device)
        real_acc, wrong = accuracy(model, rv_in, rv_texts, device)
        score = real_acc + 0.25 * syn_acc
        history.append({"epoch": epoch, "loss": round(total / steps_per_epoch, 4), "synthetic_val": round(syn_acc, 4),
                        "real_val": round(real_acc, 4)})
        print(f"epoch {epoch:2d}  loss {total / steps_per_epoch:.3f}  synthetic val {syn_acc:.1%}  "
              f"real val {real_acc:.1%}  ({time.time() - t0:.0f} s)", flush=True)
        if score > best:
            best = score
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            torch.save({"model": model.state_dict(), "epoch": epoch, "synthetic_val": syn_acc, "real_val": real_acc},
                       args.out)
    ck = torch.load(args.out, weights_only=True)
    model.load_state_dict(ck["model"])
    _, wrong = accuracy(model, rv_in, rv_texts, device)
    report = {"best_epoch": ck["epoch"], "synthetic_val": round(ck["synthetic_val"], 4),
              "real_val": round(ck["real_val"], 4), "real_val_crops": len(rv_texts), "real_val_wrong": wrong,
              "history": history}
    Path(args.out).with_suffix(".json").write_text(json.dumps(report, indent=1))
    print(json.dumps({k: v for k, v in report.items() if k != "history"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
