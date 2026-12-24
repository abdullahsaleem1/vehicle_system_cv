"""Vision worker CLI.

Examples (from the repo root, with the API running):

    # Feed a demo video into the camera called "Liberty Chowk Cam 1", in real time, looping,
    # with an annotated live preview on port 8090 (watch it in the dashboard's Live Monitor)
    yolo_env\\Scripts\\python.exe -m ivvsp_vision.worker --camera-name "Liberty Chowk Cam 1" \\
        --source demo\\videos\\liberty.mp4 --realtime --loop --preview-port 8090

    # Use the camera's own stream_url (RTSP) as registered in the API
    yolo_env\\Scripts\\python.exe -m ivvsp_vision.worker --camera-id <uuid>

Run with ``--app-dir`` semantics: ``services/vision`` must be on PYTHONPATH (the
run_worker.ps1 script handles this).
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import logging
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import cv2
import requests

from .client import ApiClient
from .pipeline import Between, LiveSource, PipelineConfig, VehiclePipeline, fps_meter, open_source

log = logging.getLogger("ivvsp.vision.worker")


def preview_signature(key: str, expires: int) -> str:
    # must match camera_preview in services/api/ivvsp/routers/zones.py
    return hmac.new(key.encode(), str(expires).encode(), hashlib.sha256).hexdigest()


def preview_allowed(key: str, query: str, now: float | None = None) -> bool:
    """Whether a viewing link's query (?expires=...&sig=...) was signed by the API and is still valid."""
    q = parse_qs(query)
    try:
        expires = int(q["expires"][0])
        sig = q["sig"][0]
    except (KeyError, ValueError):
        return False
    if expires < (time.time() if now is None else now):
        return False
    return hmac.compare_digest(sig.encode(), preview_signature(key, expires).encode())


class Preview:
    """Serves the latest annotated frame as MJPEG for the dashboard's live view.

    Viewers need a link signed by the API (GET /cameras/{id}/preview). The key is new at every start and reaches the
    API with the heartbeat.
    """

    def __init__(self, port: int) -> None:
        self.key = secrets.token_urlsafe(32)
        self.frame: bytes | None = None
        self.cond = threading.Condition()
        preview = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # silence per-request logs
                pass

            def do_GET(self):
                url = urlsplit(self.path)
                if not preview_allowed(preview.key, url.query):
                    self.send_error(403)
                    return
                if url.path == "/snapshot.jpg":
                    with preview.cond:
                        data = preview.frame
                    if not data:
                        self.send_error(503)
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                    self.wfile.write(data)
                    return
                if url.path != "/stream.mjpg":
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    while True:
                        with preview.cond:
                            preview.cond.wait(timeout=2)
                            data = preview.frame
                        if data:
                            self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + data + b"\r\n")
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    return

        self.server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        log.info("live preview on port %s (open it from the dashboard's Live Monitor)", port)

    def push(self, frame) -> None:
        h, w = frame.shape[:2]
        if w > 960:
            frame = cv2.resize(frame, (960, int(h * 960 / w)))
        ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
        if ok:
            with self.cond:
                self.frame = buf.tobytes()
                self.cond.notify_all()


def resolve_camera(api: ApiClient, camera_id: str | None, camera_name: str | None) -> dict:
    cams = api.cameras()
    if len(cams) == 1 and not (camera_id or camera_name):
        return cams[0]                       # a device key belongs to one camera
    for c in cams:
        if (camera_id and c["id"] == camera_id) or (camera_name and c["name"].lower() == camera_name.lower()):
            return c
    names = ", ".join(c["name"] for c in cams)
    raise SystemExit(f"Camera not found. Enabled cameras: {names}")


def refresh_settings(api: ApiClient, camera_id: str, pipe: VehiclePipeline) -> None:
    """Lanes drawn in the dashboard, and accident alarms that staff called false, take effect without a restart."""
    try:
        cam = next((c for c in api.cameras() if c["id"] == camera_id), None)
    except requests.RequestException:
        return
    if cam:
        pipe.behaviour.set_lanes(cam.get("lanes") or [])
        if pipe.accidents:
            pipe.accidents.false_places = cam.get("false_accidents") or []


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="IVVSP vision worker")
    ap.add_argument("--camera-id")
    ap.add_argument("--camera-name")
    ap.add_argument("--source", help="Video file, RTSP URL or webcam index (default: camera stream_url)")
    ap.add_argument("--api", default=None, help="API base URL (default http://127.0.0.1:8080)")
    ap.add_argument("--realtime", action="store_true", help="Pace video files at their native FPS")
    ap.add_argument("--loop", action="store_true", help="Restart video files at the end (demo mode)")
    ap.add_argument("--stride", type=int, default=1, help="Process every Nth frame")
    ap.add_argument("--max-frames", type=int, default=0)
    ap.add_argument("--preview-port", type=int, default=0)
    ap.add_argument("--show", action="store_true", help="Open an OpenCV window")
    ap.add_argument("--conf", type=float, default=0.35)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not (args.camera_id or args.camera_name):
        ap.error("give --camera-id or --camera-name")

    api = ApiClient(args.api)
    cam = resolve_camera(api, args.camera_id, args.camera_name)
    source = args.source or cam["stream_url"]
    log.info("camera %s (%s) <- %s", cam["name"], cam["id"], source)

    pipe = VehiclePipeline(cam["id"], sink=lambda p: api.post_detection(p), cfg=PipelineConfig(vehicle_conf=args.conf),
                           on_incident=api.post_anomaly, lanes=cam.get("lanes"))
    preview = Preview(args.preview_port) if args.preview_port else None
    tick = fps_meter()
    last_hb = 0.0
    is_file = not (source.isdigit() or "://" in source)
    processed = 0

    try:
        while True:
            try:
                cap = open_source(source)
            except RuntimeError as exc:
                log.error("%s; retrying in 5 s", exc)
                api.heartbeat(cam["id"], "offline", detail=str(exc))
                time.sleep(5)
                continue
            native_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
            if args.realtime or not is_file:
                cap = LiveSource(cap, 1 / native_fps if is_file else 0)
            # A recording that is worked through at its own speed keeps its own time (it ends now); otherwise a slow
            # computer would stretch it, and speeds and accidents would be judged wrongly.
            own_time = is_file and not args.realtime
            began = datetime.now(timezone.utc) - timedelta(seconds=cap.get(cv2.CAP_PROP_FRAME_COUNT) / native_fps) if own_time else None
            skipped = cap.skipped if isinstance(cap, LiveSource) else Between()
            idx = 0
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                idx += 1
                at = began + timedelta(seconds=(idx - 1) / native_fps) if own_time else datetime.now(timezone.utc)
                if idx % args.stride:
                    if own_time:
                        skipped.add(frame, at)
                    continue
                annotated = pipe.process(frame, at, skipped.take())
                processed += 1
                fps = tick()
                if preview:
                    preview.push(annotated)
                if args.show:
                    cv2.imshow(cam["name"], annotated)
                    if cv2.waitKey(1) & 0xFF == 27:
                        raise KeyboardInterrupt
                if time.time() - last_hb > 10:
                    api.heartbeat(cam["id"], "online", fps=round(fps, 1), preview_port=args.preview_port or None,
                                  preview_key=preview.key if preview else None)
                    last_hb = time.time()
                    refresh_settings(api, cam["id"], pipe)
                    log.info("fps=%.1f %s", fps, pipe.stats)
                if args.max_frames and processed >= args.max_frames:
                    raise KeyboardInterrupt
            cap.release()
            pipe.flush()
            if not (is_file and args.loop):
                if is_file:
                    break
                log.warning("stream ended; reconnecting")
                api.heartbeat(cam["id"], "degraded", detail="stream interrupted")
                time.sleep(2)
            else:
                pipe.reset_tracker()
    except KeyboardInterrupt:
        pass
    finally:
        pipe.flush()
        api.heartbeat(cam["id"], "offline", detail="worker stopped")
        log.info("stopped: %s", pipe.stats)


if __name__ == "__main__":
    main()
