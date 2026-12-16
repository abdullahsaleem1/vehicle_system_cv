"""Backup / restore timing (NFR-12) on the 10-million-row scale database.

Uses the API's own backup job (ivvsp.jobs.run_backup, the one the scheduler runs daily),
then restores the dump into a scratch database and checks row counts match. The demo
database is never touched. Run bench_db.py first so ivvsp_bench exists.

    yolo_env\\Scripts\\python.exe services\\api\\scripts\\bench_backup.py

Writes docs/report/results/backup_restore.json
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
API = REPO / "services" / "api"
sys.path.insert(0, str(API / "scripts"))
from bench_db import BENCH_URL, superuser_sql  # noqa: E402

os.environ["IVVSP_DATABASE_URL"] = BENCH_URL
sys.path.insert(0, str(API))


def count(url: str) -> dict:
    import psycopg
    with psycopg.connect(url.replace("+psycopg", "")) as c:
        return {t: c.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                for t in ("detections", "cameras", "zones", "users", "audit_logs")}


def main() -> None:
    from sqlalchemy.engine import make_url

    from ivvsp.config import get_settings
    from ivvsp.jobs import run_backup

    with tempfile.TemporaryDirectory() as tmp:
        s = get_settings().model_copy(update={"backup_dir": Path(tmp), "backup_keep": 1})
        before = count(BENCH_URL)
        info = run_backup(s)
        dump = Path(tmp) / info["file"]

        superuser_sql("DROP DATABASE IF EXISTS ivvsp_restore_test WITH (FORCE)")
        superuser_sql("CREATE DATABASE ivvsp_restore_test OWNER ivvsp")
        url = make_url(BENCH_URL)
        restore_url = re.sub(r"/[^/]+$", "/ivvsp_restore_test", BENCH_URL)
        exe = str(Path(s.pg_bin_dir) / ("pg_restore.exe" if os.name == "nt" else "pg_restore"))
        t0 = time.perf_counter()
        subprocess.run([exe, "-h", url.host, "-p", str(url.port), "-U", url.username, "-d", "ivvsp_restore_test",
                        "-j", "4", "--no-owner", str(dump)],
                       env={**os.environ, "PGPASSWORD": url.password}, check=True, capture_output=True)
        restore_s = time.perf_counter() - t0
        after = count(restore_url)
        superuser_sql("DROP DATABASE IF EXISTS ivvsp_restore_test WITH (FORCE)")

    res = {"source_rows": before, "dump_bytes": info["bytes"], "dump_mb": round(info["bytes"] / 1e6),
           "backup_seconds": info["seconds"], "restore_seconds": round(restore_s, 1), "restore_jobs": 4,
           "restored_rows": after, "rows_match": before == after}
    dst = REPO / "docs" / "report" / "results" / "backup_restore.json"
    dst.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
