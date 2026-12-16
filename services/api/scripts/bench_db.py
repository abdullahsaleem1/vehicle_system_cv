"""Database scale test (NFR-17): API query times with 10 million detection records.

Creates a separate database ``ivvsp_bench`` (the demo database is never touched), loads
N synthetic detections spread over 90 days, 10 cameras and 300,000 distinct plates,
then times the real API endpoints in-process (FastAPI TestClient, so routing, SQL,
pagination and JSON serialisation are all included, network excluded).

    yolo_env\\Scripts\\python.exe services\\api\\scripts\\bench_db.py --rows 10000000 --tag before
    yolo_env\\Scripts\\python.exe services\\api\\scripts\\bench_db.py --skip-load --tag after

Results: docs/report/results/db_scale_<tag>.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
API = REPO / "services" / "api"


def env_value(key: str) -> str:
    for line in (API / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith(key + "="):
            return line.split("=", 1)[1].strip()
    raise SystemExit(f"{key} missing from services/api/.env")


BASE_URL = env_value("IVVSP_DATABASE_URL")
BENCH_URL = re.sub(r"/[^/]+$", "/ivvsp_bench", BASE_URL)


def superuser_sql(sql: str) -> None:
    import psycopg
    dsn = re.sub(r"//[^@]+@", f"//postgres:{env_value('PG_SUPERUSER_PASSWORD')}@", BASE_URL)
    dsn = re.sub(r"/[^/]+$", "/postgres", dsn).replace("+psycopg", "")
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute(sql)


def load(rows: int) -> dict:
    superuser_sql("DROP DATABASE IF EXISTS ivvsp_bench WITH (FORCE)")
    superuser_sql("CREATE DATABASE ivvsp_bench OWNER ivvsp")
    env = {**os.environ, "IVVSP_DATABASE_URL": BENCH_URL}
    subprocess.run([sys.executable, str(API / "scripts" / "init_db.py")], check=True, env=env)

    from sqlalchemy import text
    from ivvsp.db import SessionLocal, engine
    from ivvsp.models import Camera, Role, User, Zone
    from ivvsp.security import hash_password

    with SessionLocal() as db:
        cams = []
        for z in range(5):
            lat, lng = 31.45 + z * 0.03, 74.25 + z * 0.03
            zone = Zone(name=f"Bench Zone {z + 1}", city="Lahore", center_lat=lat + 0.01, center_lng=lng + 0.01,
                        boundary={"type": "Polygon", "coordinates": [[[lng, lat], [lng + 0.02, lat],
                                  [lng + 0.02, lat + 0.02], [lng, lat + 0.02], [lng, lat]]]})
            db.add(zone)
            db.flush()
            for c in range(2):
                cams.append(Camera(name=f"Bench Cam {z + 1}.{c + 1}", zone_id=zone.id, stream_url="rtsp://bench",
                                   lat=lat + 0.005 + c * 0.01, lng=lng + 0.005 + c * 0.01))
        db.add_all(cams)
        db.add(User(name="Bench Admin", email="bench@ivvsp.example.com", password_hash=hash_password("BenchPass123"),
                    role=Role.SUPER_ADMIN, is_verified=True))
        db.commit()

    t0 = time.perf_counter()
    chunk = 500_000
    for start in range(0, rows, chunk):
        n = min(chunk, rows - start)
        with engine.begin() as conn:
            conn.execute(text("CREATE TEMP TABLE IF NOT EXISTS _cams AS "
                              "SELECT row_number() OVER () AS n, id, zone_id FROM cameras"))
            conn.execute(text("""
                INSERT INTO detections (id, camera_id, zone_id, plate, plate_confidence, vehicle_confidence,
                                        vehicle_type, color, source, detected_at, created_at)
                SELECT gen_random_uuid(), c.id, c.zone_id,
                       CASE WHEN r.p < 0.75 THEN
                         (ARRAY['LEA','LEB','LEC','LED','LEE','LEF','LEH','LEJ','LEK','LEM','LEN','LEP',
                                'LER','LES','LET','LEU','LEV','LEW','LEX','LEZ','RIA','FDA','GJA','MNA'])
                           [1 + (r.k % 24)] || lpad(((r.k / 24) % 12500)::text, 4, '0')
                       END,
                       CASE WHEN r.p < 0.75 THEN 0.6 + random() * 0.4 END, 0.5 + random() * 0.5,
                       (ARRAY['car','car','car','motorcycle','motorcycle','truck','bus'])[1 + (r.k % 7)],
                       (ARRAY['white','silver','black','grey','red','blue'])[1 + (r.k % 6)],
                       'seed', ts, ts
                FROM (SELECT random() AS p, (random() * 300000)::int AS k, 1 + (random() * 9)::int AS cam,
                             now() - random() * interval '90 days' AS ts
                      FROM generate_series(1, :n)) r
                JOIN _cams c ON c.n = r.cam
            """), {"n": n})
        print(f"  loaded {start + n:,} rows ({time.perf_counter() - t0:.0f} s)", flush=True)
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("VACUUM ANALYZE detections"))
    return {"rows": rows, "load_seconds": round(time.perf_counter() - t0)}


def timed(client, method: str, url: str, headers: dict, runs: int, **kw) -> dict:
    out = []
    for i in range(runs + 1):
        t0 = time.perf_counter()
        r = getattr(client, method)(url, headers=headers, **kw)
        ms = (time.perf_counter() - t0) * 1000
        assert r.status_code < 300, (url, r.status_code, r.text[:200])
        if i:                          # first call warms caches; report the rest
            out.append(ms)
    return {"median_ms": round(statistics.median(out), 1), "max_ms": round(max(out), 1), "runs": runs}


def run_queries(runs: int) -> dict:
    from datetime import datetime, timedelta, timezone

    from fastapi.testclient import TestClient
    from sqlalchemy import text

    from ivvsp.db import engine
    from ivvsp.main import app

    with engine.connect() as c:
        total = c.execute(text("SELECT count(*) FROM detections")).scalar()
        size = c.execute(text("SELECT pg_size_pretty(pg_total_relation_size('detections'))")).scalar()
        zone = c.execute(text("SELECT id FROM zones ORDER BY name LIMIT 1")).scalar()
        cam = c.execute(text("SELECT id FROM cameras ORDER BY name LIMIT 1")).scalar()
        busy = c.execute(text("SELECT plate FROM detections WHERE plate IS NOT NULL LIMIT 1")).scalar()
    now = datetime.now(timezone.utc)
    since = (now - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with TestClient(app) as client:
        tok = client.post("/api/v1/auth/login", json={"email": "bench@ivvsp.example.com",
                                                       "password": "BenchPass123"}).json()["access_token"]
        h = {"Authorization": f"Bearer {tok}"}
        ingest_h = {"X-Ingest-Token": env_value("IVVSP_INGEST_TOKEN")}
        q = {
            "GET /detections (newest 25, dashboard default)": ("get", "/api/v1/detections?page_size=25", {}),
            "GET /detections?plate=<exact>": ("get", f"/api/v1/detections?plate={busy}", {}),
            "GET /detections?plate=<partial, 5 chars>": ("get", f"/api/v1/detections?plate={busy[:5]}", {}),
            "GET /detections?zone_id&since=24h": ("get", f"/api/v1/detections?zone_id={zone}&since={since}", {}),
            "GET /detections?vehicle_type=bus&color=red": ("get", "/api/v1/detections?vehicle_type=bus&color=red", {}),
            "GET /vehicles/{plate}/path (30 days)": ("get", f"/api/v1/vehicles/{busy}/path?hours=720", {}),
            "GET /stats/overview": ("get", "/api/v1/stats/overview", {}),
            "GET /stats/detections-timeseries (24 h)": ("get", "/api/v1/stats/detections-timeseries?hours=24", {}),
            "GET /stats/breakdown?field=vehicle_type (7 days)": ("get", "/api/v1/stats/breakdown?field=vehicle_type&days=7", {}),
            "GET /stats/hotspots": ("get", "/api/v1/stats/hotspots", {}),
        }
        res = {name: timed(client, m, url, h, runs) for name, (m, url, _) in q.items()}
        # write path at scale: ingest runs the watchlist + clone rules against the big table
        times = []
        for i in range(runs + 1):
            body = {"camera_id": str(cam), "detected_at": datetime.now(timezone.utc).isoformat(), "plate": busy,
                    "plate_confidence": 0.9, "vehicle_confidence": 0.9}
            t0 = time.perf_counter()
            r = client.post("/api/v1/ingest/detections", json=body, headers=ingest_h)
            assert r.status_code == 201, r.text
            if i:
                times.append((time.perf_counter() - t0) * 1000)
        res["POST /ingest/detections (rules: watchlist + clone check)"] = {
            "median_ms": round(statistics.median(times), 1), "max_ms": round(max(times), 1), "runs": runs}
    return {"detections_in_table": total, "table_size_with_indexes": size, "endpoints": res}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=int, default=10_000_000)
    ap.add_argument("--skip-load", action="store_true")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--tag", default="run")
    a = ap.parse_args()
    os.environ["IVVSP_DATABASE_URL"] = BENCH_URL
    os.environ["IVVSP_RATE_LIMIT_PER_MINUTE"] = "100000000"
    os.environ["IVVSP_REALTIME_BUS"] = "false"
    sys.path.insert(0, str(API))
    info = {} if a.skip_load else load(a.rows)
    if not a.skip_load:
        print(json.dumps(info))
    res = {**info, **run_queries(a.runs)}
    dst = REPO / "docs" / "report" / "results" / f"db_scale_{a.tag}.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
