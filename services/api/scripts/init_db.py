"""Create all tables and database-level protections. Safe to run repeatedly.

    .\\yolo_env\\Scripts\\python.exe services/api/scripts/init_db.py [--reset]

``--reset`` drops every IVVSP table first (development only).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text  # noqa: E402

from ivvsp import models  # noqa: E402,F401  (registers tables)
from ivvsp.db import Base, engine  # noqa: E402

AUDIT_SQL = """
CREATE OR REPLACE FUNCTION ivvsp_audit_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_logs is append-only: % is not allowed', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS audit_logs_no_update ON audit_logs;
CREATE TRIGGER audit_logs_no_update BEFORE UPDATE OR DELETE ON audit_logs
    FOR EACH ROW EXECUTE FUNCTION ivvsp_audit_immutable();

DROP TRIGGER IF EXISTS audit_logs_no_truncate ON audit_logs;
CREATE TRIGGER audit_logs_no_truncate BEFORE TRUNCATE ON audit_logs
    FOR EACH STATEMENT EXECUTE FUNCTION ivvsp_audit_immutable();
"""

EXTRA_INDEXES = """
CREATE EXTENSION IF NOT EXISTS pg_trgm;
-- plate search is "contains" (LIKE '%LEA18%'); a trigram index keeps it fast at millions of rows
CREATE INDEX IF NOT EXISTS ix_detections_plate_trgm ON detections USING gin (plate gin_trgm_ops);
CREATE INDEX IF NOT EXISTS ix_detections_detected_at_desc ON detections (detected_at DESC);
CREATE INDEX IF NOT EXISTS ix_alerts_open ON alerts (zone_id, created_at DESC) WHERE status <> 'closed';
CREATE INDEX IF NOT EXISTS ix_reports_status ON reports (status, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_complaints_status ON complaints (status, created_at DESC);
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="drop all tables first (destroys data)")
    args = ap.parse_args()
    if args.reset:
        with engine.begin() as conn:
            conn.execute(text("DROP TRIGGER IF EXISTS audit_logs_no_update ON audit_logs"))
            conn.execute(text("DROP TRIGGER IF EXISTS audit_logs_no_truncate ON audit_logs"))
        Base.metadata.drop_all(engine)
        print("Dropped all tables.")
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text(AUDIT_SQL))
        conn.execute(text(EXTRA_INDEXES))
    print(f"Database ready: {len(Base.metadata.tables)} tables, audit log is append-only.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
