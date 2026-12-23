"""Vision timing benchmark (NFR-01): per-stage latency on real 1080p footage.

Measures, on the GPU of this machine (or its processor, if it has none):
  * vehicle detection + ByteTrack per frame (YOLO11m, imgsz 640)
  * plate detection per call (fine-tuned plate YOLO on a vehicle crop)
  * plate detection on the whole 1080p frame (the NFR-01 definition)
  * OCR per plate (EasyOCR, two passes)
  * colour, make, body type and signature per vehicle
  * the full worker pipeline per frame (everything above, as it really runs)
Writes docs/report/results/vision_timing.json.

    yolo_env\\Scripts\\python.exe services\\vision\\tools\\bench_vision.py --video demo\\videos\\lahore_chowk_a.mp4
"""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ivvsp_vision.anpr import PlateReader  # noqa: E402
from ivvsp_vision.pipeline import PipelineConfig, VehiclePipeline  # noqa: E402

REPO = Path(__file__).resolve().parents[3]


def stats(ms: list[float]) -> dict:
    if not ms:
        return {"n": 0}
    s = sorted(ms)
    q = lambda p: s[min(len(s) - 1, int(round(p / 100 * (len(s) - 1))))]  # noqa: E731
    return {"n": len(s), "mean_ms": round(statistics.fmean(s), 1), "p50_ms": round(q(50), 1),
            "p95_ms": round(q(95), 1), "max_ms": round(s[-1], 1)}


def sync():
    import torch
    if torch.cuda.is_available():
        torch.cuda.synchronize()


def main() -> None:
    import torch

    ap = argparse.ArgumentParser()
    ap.add_argument("--video", default=str(REPO / "demo" / "videos" / "lahore_chowk_a.mp4"))
    ap.add_argument("--frames", type=int, default=600)
    ap.add_argument("--start", type=float, default=0, help="seconds into the video")
    ap.add_argument("--out", default=str(REPO / "docs" / "report" / "results" / "vision_timing.json"))
    args = ap.parse_args()

    frames = []
    cap = cv2.VideoCapture(args.video)
    cap.set(cv2.CAP_PROP_POS_MSEC, args.start * 1000)
    while len(frames) < args.frames:
        ok, f = cap.read()
        if not ok:
            break
        frames.append(f)
    cap.release()
    h, w = frames[0].shape[:2]
    print(f"{len(frames)} frames at {w}x{h}")

    # 1) full pipeline, as the worker runs it
    sink_count = []
    pipe = VehiclePipeline("bench", sink=lambda p: sink_count.append(1), cfg=PipelineConfig())
    for f in frames[:20]:                        # warm-up (CUDA kernels, tracker)
        pipe.process(f)
    pipe.reset_tracker()
    full = []
    for f in frames:
        t0 = time.perf_counter()
        pipe.process(f)
        sync()
        full.append((time.perf_counter() - t0) * 1000)
    pipe.flush()

    # 2) stage timings in isolation
    model = pipe.model
    reader: PlateReader = pipe.plates
    det, plate_crop, plate_full, ocr, emb = [], [], [], [], []
    crops = []
    for f in frames[::3]:
        t0 = time.perf_counter()
        r = model.predict(f, classes=[2, 3, 5, 7], conf=0.35, imgsz=640, device=pipe.device, verbose=False)[0]
        sync()
        det.append((time.perf_counter() - t0) * 1000)
        for x1, y1, x2, y2 in r.boxes.xyxy.int().tolist():
            if min(x2 - x1, y2 - y1) >= 80:
                crops.append(f[y1:y2, x1:x2].copy())
        t0 = time.perf_counter()
        reader.detector.predict(source=f, conf=0.25, imgsz=1280, device=pipe.device, verbose=False)
        sync()
        plate_full.append((time.perf_counter() - t0) * 1000)
    for c in crops[:200]:
        t0 = time.perf_counter()
        res = reader.detector.predict(source=c, conf=0.25, imgsz=640, device=pipe.device, verbose=False)[0]
        sync()
        plate_crop.append((time.perf_counter() - t0) * 1000)
        if len(res.boxes):
            x1, y1, x2, y2 = [int(v) for v in res.boxes.xyxy[0].tolist()]
            pc = c[max(0, y1):y2, max(0, x1):x2]
            if pc.size:
                t0 = time.perf_counter()
                reader._ocr(pc)
                ocr.append((time.perf_counter() - t0) * 1000)
        t0 = time.perf_counter()
        pipe.reader.read(c, 2)
        sync()
        emb.append((time.perf_counter() - t0) * 1000)

    out = {
        "video": Path(args.video).name, "resolution": f"{w}x{h}", "frames": len(frames),
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu",
        "gpu_peak_memory_mb": round(torch.cuda.max_memory_allocated() / 1e6) if torch.cuda.is_available() else None,
        "machine": f"{platform.processor()}, {torch.get_num_threads()} threads",
        "full_pipeline_per_frame": stats(full),
        "full_pipeline_fps": round(1000 / statistics.fmean(full), 1),
        "vehicle_detection_tracking_per_frame": stats(det),
        "plate_detection_full_frame_1080p_imgsz1280": stats(plate_full),
        "plate_detection_per_vehicle_crop": stats(plate_crop),
        "ocr_per_plate": stats(ocr),
        "vehicle_details_per_vehicle": stats(emb),
        "pipeline_stats": pipe.stats,
    }
    dst = Path(args.out)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
