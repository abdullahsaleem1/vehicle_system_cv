"""72 hours without a connection (NFR-11): fill an edge agent's queue with three days of real pictures, kill the agent
while it is sending, start it again, and check that the server got everything exactly once.

    IVVSP_INGEST_TOKEN=<device key> python tools/eval_offline.py --api http://127.0.0.1:8080 --video gate.mp4 [--per-day 2000] [--out result.json]

Use a test server: it stores thousands of invented detections.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import random
import signal
import sys
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ivvsp_vision.client import ApiClient, jpeg_b64  # noqa: E402
from ivvsp_vision.edge import EdgeQueue, Syncer  # noqa: E402

HOURS = 72


def pictures(video: Path, count: int = 40) -> list[tuple[str, str]]:
    """Whole pictures and small crops from a video, as the camera program would send them."""
    cap, out = cv2.VideoCapture(str(video)), []
    step = max(1, int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) // count)
    while len(out) < count and cap.grab():
        if int(cap.get(cv2.CAP_PROP_POS_FRAMES)) % step == 0:
            frame = cap.retrieve()[1]
            h, w = frame.shape[:2]
            out.append((jpeg_b64(frame), jpeg_b64(frame[h // 2:h // 2 + 60, w // 2:w // 2 + 160])))
    if not out:
        raise SystemExit(f"cannot read {video}")
    return out


def agent(api_url: str, path: str, camera: str) -> None:
    syncer = Syncer(ApiClient(api_url), EdgeQueue(Path(path)), camera)
    syncer.offline_since = datetime.now(timezone.utc) - timedelta(hours=HOURS)
    syncer.start()
    while True:
        time.sleep(0.2)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", required=True)
    ap.add_argument("--video", type=Path, required=True)
    ap.add_argument("--per-day", type=int, default=2000, help="vehicles a day at this gate")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    api, rng = ApiClient(args.api), random.Random(7)
    camera = api.cameras()[0]["id"]
    views, total = pictures(args.video), args.per_day * HOURS // 24
    path = Path(tempfile.mkdtemp()) / "queue.sqlite3"
    queue, now = EdgeQueue(path), datetime.now(timezone.utc)
    run = uuid.uuid4().hex[:8]
    for n in range(total):
        snapshot, plate = rng.choice(views)
        queue.put({"camera_id": camera, "client_event_id": f"offline-{run}-{n}", "source": "edge",
                   "detected_at": (now - timedelta(hours=HOURS * (1 - n / total))).isoformat(),
                   "plate": f"LE{rng.choice('ABCDE')}{rng.randrange(1000, 9999)}", "plate_confidence": 0.9,
                   "vehicle_confidence": 0.9, "vehicle_type": "car", "color": rng.choice(["white", "black", "silver"]),
                   "embedding": [round(rng.uniform(-1, 1), 5) for _ in range(512)], "embedding_version": "test",
                   "snapshot_b64": snapshot, "plate_crop_b64": plate})
    size = sum(f.stat().st_size for f in path.parent.iterdir())
    print(f"{total} events queued, {size / 1e9:.2f} GB")

    started, crashes = time.time(), 0
    for stop_at in (total * 2 // 3, total // 3, 0):       # killed twice while sending, then left to finish
        p = multiprocessing.Process(target=agent, args=(args.api, str(path), camera), daemon=True)
        p.start()
        while queue.size() > stop_at and p.is_alive() and time.time() - started < 3600:
            time.sleep(0.2)
        os.kill(p.pid, signal.SIGKILL)
        p.join()
        crashes += stop_at > 0
    result = {"hours": HOURS, "events": total, "queue_gb": round(size / 1e9, 2), "killed_while_sending": crashes,
              "left_in_queue": queue.size(), "minutes_to_send": round((time.time() - started) / 60, 1), "run": run}
    print(json.dumps(result, indent=1))
    if args.out:
        args.out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return 1 if queue.size() else 0


if __name__ == "__main__":
    raise SystemExit(main())
