"""Small HTTP client for the IVVSP API (machine-to-machine, X-Ingest-Token)."""
from __future__ import annotations

import base64
import logging
import os
from pathlib import Path

import cv2
import numpy as np
import requests

log = logging.getLogger("ivvsp.vision.client")
REPO_ROOT = Path(__file__).resolve().parents[3]


def _env_file_value(key: str) -> str | None:
    env = REPO_ROOT / "services" / "api" / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip()
    return None


def jpeg_b64(img: np.ndarray | None, quality: int = 85, max_side: int = 960) -> str | None:
    if img is None or img.size == 0:
        return None
    h, w = img.shape[:2]
    if max(h, w) > max_side:
        s = max_side / max(h, w)
        img = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    return base64.b64encode(buf.tobytes()).decode() if ok else None


class ApiClient:
    def __init__(self, base_url: str | None = None, token: str | None = None, timeout: float = 10.0) -> None:
        self.base = (base_url or os.environ.get("IVVSP_API_URL") or "http://127.0.0.1:8080").rstrip("/")
        self.token = token or os.environ.get("IVVSP_INGEST_TOKEN") or _env_file_value("IVVSP_INGEST_TOKEN")
        if not self.token:
            raise RuntimeError("No ingest token: set IVVSP_INGEST_TOKEN to this camera's device key "
                               "(Zones & Devices > Cameras), or create services/api/.env")
        self.timeout = timeout
        self.s = requests.Session()
        self.s.headers["X-Ingest-Token"] = self.token

    def _url(self, path: str) -> str:
        return f"{self.base}/api/v1{path}"

    def cameras(self, edge: bool | None = None) -> list[dict]:
        params = {} if edge is None else {"edge": str(edge).lower()}
        r = self.s.get(self._url("/ingest/cameras"), params=params, timeout=self.timeout)
        r.raise_for_status()
        return r.json()

    def post_detection(self, payload: dict) -> dict | None:
        r = self.s.post(self._url("/ingest/detections"), json=payload, timeout=self.timeout)
        if r.status_code >= 400:
            log.warning("detection rejected (%s): %s", r.status_code, r.text[:300])
            return None
        return r.json()

    def post_anomaly(self, payload: dict) -> dict | None:
        r = self.s.post(self._url("/ingest/anomalies"), json=payload, timeout=self.timeout)
        if r.status_code >= 500:
            r.raise_for_status()                 # the server is in trouble: the edge agent keeps it and tries again
        if r.status_code >= 400:
            log.warning("anomaly rejected (%s): %s", r.status_code, r.text[:300])
            return None
        return r.json()

    def heartbeat(self, camera_id: str, status: str = "online", fps: float | None = None,
                  detail: str | None = None, preview_port: int | None = None, preview_key: str | None = None) -> None:
        try:
            self.s.post(self._url(f"/cameras/{camera_id}/heartbeat"),
                        json={"status": status, "fps": fps, "detail": detail, "preview_port": preview_port,
                              "preview_key": preview_key},
                        timeout=5)
        except requests.RequestException as exc:
            log.debug("heartbeat failed: %s", exc)

    def edge_sync(self, payload: dict) -> dict:
        r = self.s.post(self._url("/edge/sync"), json=payload, timeout=60)
        r.raise_for_status()
        return r.json()
