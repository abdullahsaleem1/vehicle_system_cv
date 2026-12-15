"""Forward Model 2 (behaviour detection) incidents to the IVVSP API as anomaly alerts.

Model 2 writes ``events.json`` into its run directory and rewrites it after every event.
This bridge reads (and with ``--follow`` keeps watching) that file and posts each new
incident once to ``/api/v1/ingest/anomalies``. Forwarded event ids are remembered in
``services/vision/cache/model2_forwarded.json`` so restarts never duplicate alerts.

    yolo_env\\Scripts\\python.exe -m ivvsp_vision.model2_bridge --camera-name "Thokar Cam 1" \\
        --events model2_behavior\\outputs\\<run>\\events.json --follow
"""
from __future__ import annotations

import argparse
import base64
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

from .client import ApiClient
from .worker import resolve_camera

log = logging.getLogger("ivvsp.vision.model2")
CACHE = Path(__file__).resolve().parents[1] / "cache" / "model2_forwarded.json"
SEVERITY = {"high": "high", "medium": "medium", "low": "low"}


def _load_seen() -> set[str]:
    try:
        return set(json.loads(CACHE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return set()


def _save_seen(seen: set[str]) -> None:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(sorted(seen)), encoding="utf-8")


def _occurred_at(ts: str | None, use_now: bool) -> str:
    if not use_now and ts:
        try:
            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            if dt.year >= 2000:          # file sources may carry stream-relative times
                return dt.isoformat()
        except ValueError:
            pass
    return datetime.now(timezone.utc).isoformat()


def to_payload(event: dict, camera_id: str, base_dir: Path, use_now: bool = False) -> dict:
    snap_b64 = None
    snap = (event.get("evidence") or {}).get("snapshot_path")
    if snap:
        p = Path(snap)
        if not p.is_absolute():
            p = base_dir / p
        if p.is_file() and p.stat().st_size < 8 * 1024 * 1024:
            snap_b64 = base64.b64encode(p.read_bytes()).decode()
    tracks = event.get("track_ids") or []
    return {
        "camera_id": camera_id,
        "event_type": event["incident_type"],
        "occurred_at": _occurred_at(event.get("timestamp"), use_now),
        "severity": SEVERITY.get(str(event.get("severity", "medium")).lower(), "medium"),
        "track_id": tracks[0] if tracks else None,
        "confidence": event.get("confidence"),
        "details": {"model2_event_id": event.get("event_id"), "track_ids": tracks,
                    "vehicle_classes": event.get("vehicle_classes"), "roi_zone": event.get("zone_id"),
                    "frame_index": event.get("frame_index"), "rule_params": event.get("rule_params")},
        "snapshot_b64": snap_b64,
    }


def forward_once(api: ApiClient, events_path: Path, camera_id: str, seen: set[str], use_now: bool) -> int:
    try:
        doc = json.loads(events_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0                         # file missing or mid-write; try again next poll
    sent = 0
    for ev in doc.get("events", []):
        eid = ev.get("event_id")
        if not eid or eid in seen:
            continue
        if api.post_anomaly(to_payload(ev, camera_id, events_path.parent, use_now)) is not None:
            seen.add(eid)
            sent += 1
            log.info("forwarded %s (%s)", ev["incident_type"], eid[:8])
    if sent:
        _save_seen(seen)
    return sent


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Forward Model 2 incidents to the IVVSP API")
    ap.add_argument("--events", required=True, help="events.json or the Model 2 run directory")
    ap.add_argument("--camera-id")
    ap.add_argument("--camera-name")
    ap.add_argument("--api")
    ap.add_argument("--follow", action="store_true", help="Keep watching the file")
    ap.add_argument("--now", action="store_true", help="Stamp incidents with the current time (demo replays)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    path = Path(args.events)
    if path.is_dir():
        path = path / "events.json"
    api = ApiClient(args.api)
    cam = resolve_camera(api, args.camera_id, args.camera_name)
    seen = _load_seen()
    total = forward_once(api, path, cam["id"], seen, args.now)
    while args.follow:
        time.sleep(2)
        total += forward_once(api, path, cam["id"], seen, args.now)
    log.info("forwarded %d incident(s) to %s", total, cam["name"])


if __name__ == "__main__":
    main()
