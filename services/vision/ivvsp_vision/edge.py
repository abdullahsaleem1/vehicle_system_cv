"""Edge agent (FR-19): keep detecting when the link to the central server is down.

The agent runs the same vehicle pipeline as the worker, but every detection is first
written to a local SQLite queue (WAL mode, survives power loss and restarts). A sync
thread drains the queue to ``/api/v1/edge/sync`` in batches of up to 200, oldest
first, and deletes rows only after the server acknowledges them. Each detection carries
a ``client_event_id`` so a batch that is re-sent after a timeout is de-duplicated by
the server rather than stored twice.

While the server is unreachable the camera keeps running and, once the link returns,
its heartbeat reports ``offline_caching`` until the backlog is empty.

    yolo_env\\Scripts\\python.exe -m ivvsp_vision.edge --camera-name "Thokar Niaz Baig Cam 2" \\
        --source demo\\videos\\thokar.mp4 --realtime --loop

    # simulate a network outage for the demo: block sync for 60 s, then let it catch up
    ... --simulate-outage 60
"""
from __future__ import annotations

import argparse
import json
import logging
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import cv2
import requests

from .client import ApiClient
from .pipeline import LiveSource, PipelineConfig, VehiclePipeline, fps_meter, open_source
from .worker import Preview, refresh_settings, resolve_camera

log = logging.getLogger("ivvsp.edge")
CACHE_DIR = Path(__file__).resolve().parents[1] / "cache"
MAX_BATCH_BYTES = 8_000_000      # with pictures; a bigger request may not get through a slow link in time
REFUSED = (400, 413, 422)        # the server will never take this event, however often it is sent


class EdgeQueue:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS queue (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                        "client_event_id TEXT UNIQUE, detected_at TEXT, payload TEXT)")
        self.lock = threading.Lock()

    def put(self, payload: dict) -> None:
        with self.lock:
            self.db.execute("INSERT OR IGNORE INTO queue (client_event_id, detected_at, payload) VALUES (?,?,?)",
                            (payload["client_event_id"], payload.get("detected_at") or payload["occurred_at"], json.dumps(payload)))

    def peek(self, n: int, max_bytes: int = MAX_BATCH_BYTES) -> list[tuple[int, dict]]:
        """The oldest events: at most ``n``, and not more than fits in one request (but always one)."""
        rows, size = [], 0
        with self.lock:
            for i, p in self.db.execute("SELECT id, payload FROM queue ORDER BY id LIMIT ?", (n,)):
                size += len(p)
                if rows and size > max_bytes:
                    break
                rows.append((i, json.loads(p)))
        return rows

    def ack(self, ids: list[int]) -> None:
        with self.lock:
            self.db.executemany("DELETE FROM queue WHERE id=?", [(i,) for i in ids])

    def size(self) -> int:
        with self.lock:
            return self.db.execute("SELECT COUNT(*) FROM queue").fetchone()[0]


class Syncer(threading.Thread):
    def __init__(self, api: ApiClient, queue: EdgeQueue, camera_id: str, batch: int = 200) -> None:
        super().__init__(daemon=True)
        self.api, self.queue, self.camera_id, self.batch = api, queue, camera_id, batch
        self.online = False
        self.blocked_until = 0.0          # for --simulate-outage
        self.offline_since: datetime | None = None
        self.stop_event = threading.Event()
        self.synced = 0
        self.singly = 0                   # how many events to send one at a time

    def run(self) -> None:
        while not self.stop_event.is_set():
            if time.time() < self.blocked_until:
                self._went_offline()
                self.stop_event.wait(1)
                continue
            rows = self.queue.peek(1 if self.singly else self.batch)
            self.singly = max(0, self.singly - 1)
            if not rows:
                self._came_online()
                self.stop_event.wait(1)
                continue
            # behaviour incidents have no "detected_at"; the server ignores one it already has
            seen = [p for _, p in rows if "detected_at" in p]
            body = {"camera_id": self.camera_id, "events": seen,
                    "offline_from": self.offline_since.isoformat() if self.offline_since else None,
                    "offline_to": datetime.now(timezone.utc).isoformat()}
            try:
                for _, p in rows:
                    if "detected_at" not in p:
                        self.api.post_anomaly(p)
                res = self.api.edge_sync(body) if seen else {"inserted": 0, "duplicates": 0, "errors": 0}
            except requests.RequestException as exc:
                if exc.response is not None and exc.response.status_code in REFUSED:
                    # One bad event must not hold up all the others: find it by sending them one at a time
                    if len(rows) == 1:
                        log.error("the server refused event %s, dropping it: %s", rows[0][1].get("client_event_id"),
                                  exc.response.text[:300])
                        self.queue.ack([rows[0][0]])
                    self.singly = len(rows) if len(rows) > 1 else self.singly
                    continue
                self._went_offline(exc)
                self.stop_event.wait(5)
                continue
            self.queue.ack([i for i, _ in rows])
            self.synced += res["inserted"]
            log.info("synced batch: %s inserted, %s duplicates, %s errors, %s still queued",
                     res["inserted"], res["duplicates"], res["errors"], self.queue.size())
            if self.queue.size() == 0:
                self._came_online()

    def _went_offline(self, exc: Exception | None = None) -> None:
        if self.offline_since is None:
            self.offline_since = datetime.now(timezone.utc)
            log.warning("central server unreachable, caching locally (%s)", exc or "simulated outage")
        self.online = False

    def _came_online(self) -> None:
        if not self.online:
            log.info("link to central server OK")
        self.online = True
        self.offline_since = None

    def status(self) -> str:
        """One or two events on their way are normal; a long queue means there was an outage."""
        return "online" if self.online and self.queue.size() <= self.batch else "offline_caching"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="IVVSP edge agent (offline-capable)")
    ap.add_argument("--camera-id")
    ap.add_argument("--camera-name")
    ap.add_argument("--source")
    ap.add_argument("--api")
    ap.add_argument("--realtime", action="store_true")
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--max-frames", type=int, default=0)
    ap.add_argument("--preview-port", type=int, default=0)
    ap.add_argument("--simulate-outage", type=int, default=0, help="Block syncing for N seconds after start")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    api = ApiClient(args.api)
    cam = None
    while cam is None:                    # the camera list is needed once; retry until the server answers
        try:
            cam = resolve_camera(api, args.camera_id, args.camera_name)
        except requests.RequestException as exc:
            log.warning("server unreachable at start-up (%s); retrying", exc)
            time.sleep(5)
    source = args.source or cam["stream_url"]
    queue = EdgeQueue(CACHE_DIR / f"edge_{cam['id']}.sqlite3")
    log.info("edge agent for %s; %d event(s) already queued", cam["name"], queue.size())

    syncer = Syncer(api, queue, cam["id"])

    def sink(payload: dict) -> None:
        payload["source"] = "edge"
        queue.put(payload)

    pipe = VehiclePipeline(cam["id"], sink=sink, cfg=PipelineConfig(), on_incident=queue.put, lanes=cam.get("lanes"))
    if args.simulate_outage:              # start the clock once the models are loaded
        syncer.blocked_until = time.time() + args.simulate_outage
        log.warning("simulating a %ss network outage", args.simulate_outage)
    syncer.start()
    preview = Preview(args.preview_port) if args.preview_port else None
    tick = fps_meter()
    last_hb = 0.0
    processed = 0
    is_file = "://" not in source and not source.isdigit()
    try:
        while True:
            try:
                cap = open_source(source)
            except RuntimeError as exc:
                if is_file:
                    raise
                log.error("%s; trying again in 10 s", exc)
                if syncer.online:
                    api.heartbeat(cam["id"], "offline", detail=str(exc))
                time.sleep(10)
                continue
            if args.realtime or not is_file:
                cap = LiveSource(cap, 1.0 / (cap.get(cv2.CAP_PROP_FPS) or 25.0) if is_file else 0)
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                annotated = pipe.process(frame, datetime.now(timezone.utc), cap.skipped.take() if isinstance(cap, LiveSource) else None)
                processed += 1
                fps = tick()
                if preview:
                    preview.push(annotated)
                if time.time() - last_hb > 10:
                    if syncer.online or time.time() >= syncer.blocked_until:
                        api.heartbeat(cam["id"], syncer.status(), fps=round(fps, 1),
                                      detail=f"{queue.size()} queued", preview_port=args.preview_port or None,
                                      preview_key=preview.key if preview else None)
                        refresh_settings(api, cam["id"], pipe)
                    last_hb = time.time()
                    log.info("fps=%.1f queued=%d synced=%d %s", fps, queue.size(), syncer.synced, pipe.stats)
                if args.max_frames and processed >= args.max_frames:
                    raise KeyboardInterrupt
            cap.release()
            if is_file and not args.loop:
                break
            if not is_file:
                log.warning("stream ended; connecting again")
                pipe.flush()
                time.sleep(2)
            pipe.reset_tracker()
    except KeyboardInterrupt:
        pass
    finally:
        pipe.flush()
        deadline = time.time() + 30          # give the queue a chance to drain before exit
        while queue.size() and time.time() < deadline and time.time() >= syncer.blocked_until:
            time.sleep(0.5)
        syncer.stop_event.set()
        log.info("stopped; %d event(s) left in the local queue for next start", queue.size())


if __name__ == "__main__":
    main()
