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

-- Hash chain (FR-08 tamper evidence). Columns may be missing on databases created before the chain existed.
ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS chain_seq bigint UNIQUE;
ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS prev_hash varchar(64);
ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS hash varchar(64);

-- One definition of an entry's hash, used by the insert trigger and by verification. Epoch seconds and jsonb text
-- are independent of the session's time zone and key order, so the same row always hashes the same way.
CREATE OR REPLACE FUNCTION ivvsp_audit_hash(r audit_logs) RETURNS text LANGUAGE sql STABLE AS $$
    SELECT encode(sha256(convert_to(concat_ws('|', r.chain_seq, extract(epoch FROM r.created_at),
        coalesce(r.actor_id::text, ''), coalesce(r.actor_role, ''), r.action, coalesce(r.resource_type, ''),
        coalesce(r.resource_id, ''), coalesce(r.details::text, '{}'), coalesce(r.ip_address, ''), r.prev_hash),
        'UTF8')), 'hex')
$$;

-- Appends are serialised by a transaction-level advisory lock, so API workers in different processes cannot fork
-- the chain: the next insert waits until the previous one commits, then links to it.
CREATE OR REPLACE FUNCTION ivvsp_audit_chain() RETURNS trigger AS $$
DECLARE last_seq bigint; last_hash text;
BEGIN
    PERFORM pg_advisory_xact_lock(734222);
    SELECT chain_seq, hash INTO last_seq, last_hash FROM audit_logs
        WHERE chain_seq IS NOT NULL ORDER BY chain_seq DESC LIMIT 1;
    NEW.chain_seq := coalesce(last_seq, 0) + 1;
    NEW.prev_hash := coalesce(last_hash, 'GENESIS');
    NEW.hash := ivvsp_audit_hash(NEW);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS audit_logs_chain ON audit_logs;
CREATE TRIGGER audit_logs_chain BEFORE INSERT ON audit_logs FOR EACH ROW EXECUTE FUNCTION ivvsp_audit_chain();
"""

EXTRA_INDEXES = """
ALTER TABLE cameras ADD COLUMN IF NOT EXISTS preview_port integer;
ALTER TABLE cameras ADD COLUMN IF NOT EXISTS preview_key varchar(64);
ALTER TABLE cameras ADD COLUMN IF NOT EXISTS lanes jsonb NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_secret_enc text;
ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_enabled boolean NOT NULL DEFAULT false;
ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_last_step bigint;
ALTER TABLE users ADD COLUMN IF NOT EXISTS recovery_codes jsonb NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE users ADD COLUMN IF NOT EXISTS failed_logins integer NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN IF NOT EXISTS locked_until timestamptz;
ALTER TABLE users ADD COLUMN IF NOT EXISTS tokens_valid_after timestamptz;
ALTER TABLE zones ADD COLUMN IF NOT EXISTS society_id uuid REFERENCES societies(id);
ALTER TABLE users ADD COLUMN IF NOT EXISTS society_id uuid REFERENCES societies(id);
ALTER TABLE cameras ADD COLUMN IF NOT EXISTS gate_id uuid REFERENCES gates(id);
ALTER TABLE cameras ADD COLUMN IF NOT EXISTS gate_direction varchar(32);
ALTER TABLE detections ADD COLUMN IF NOT EXISTS corrected_by uuid REFERENCES users(id);
ALTER TABLE detections ADD COLUMN IF NOT EXISTS corrected_at timestamptz;
ALTER TABLE detections ADD COLUMN IF NOT EXISTS make varchar(50);
ALTER TABLE detections ADD COLUMN IF NOT EXISTS model varchar(50);
ALTER TABLE detections ADD COLUMN IF NOT EXISTS model_confidence double precision;
ALTER TABLE detections ADD COLUMN IF NOT EXISTS body_type varchar(30);
ALTER TABLE detections ADD COLUMN IF NOT EXISTS body_type_confidence double precision;
ALTER TABLE detections ADD COLUMN IF NOT EXISTS embedding_version varchar(32);
ALTER TABLE cases ADD COLUMN IF NOT EXISTS archived_at timestamptz;
ALTER TABLE cases ADD COLUMN IF NOT EXISTS archive_path varchar(500);
ALTER TABLE cases ADD COLUMN IF NOT EXISTS archive_sha256 varchar(64);
ALTER TABLE citizen_vehicles ADD COLUMN IF NOT EXISTS locked_at timestamptz;
ALTER TABLE citizen_vehicles ADD COLUMN IF NOT EXISTS unlocked_at timestamptz;
ALTER TABLE citizen_vehicles ADD COLUMN IF NOT EXISTS night_lock_from varchar(5);
ALTER TABLE citizen_vehicles ADD COLUMN IF NOT EXISTS night_lock_to varchar(5);
ALTER TABLE reports ADD COLUMN IF NOT EXISTS occurred_at timestamptz;
ALTER TABLE reports ADD COLUMN IF NOT EXISTS time_margin_min integer;
ALTER TABLE reports ADD COLUMN IF NOT EXISTS due_at timestamptz;
ALTER TABLE reports ADD COLUMN IF NOT EXISTS late_at timestamptz;
ALTER TABLE reports ADD COLUMN IF NOT EXISTS reopened_at timestamptz;
ALTER TABLE complaints ADD COLUMN IF NOT EXISTS occurred_at timestamptz;
ALTER TABLE complaints ADD COLUMN IF NOT EXISTS time_margin_min integer;
ALTER TABLE complaints ADD COLUMN IF NOT EXISTS due_at timestamptz;
ALTER TABLE complaints ADD COLUMN IF NOT EXISTS late_at timestamptz;
ALTER TABLE complaints ADD COLUMN IF NOT EXISTS reopened_at timestamptz;
CREATE INDEX IF NOT EXISTS ix_reports_due ON reports (due_at) WHERE late_at IS NULL;
CREATE INDEX IF NOT EXISTS ix_complaints_due ON complaints (due_at) WHERE late_at IS NULL;
CREATE INDEX IF NOT EXISTS ix_zones_society_id ON zones (society_id);
CREATE INDEX IF NOT EXISTS ix_users_society_id ON users (society_id);
CREATE INDEX IF NOT EXISTS ix_cameras_gate_id ON cameras (gate_id);
-- only one open visit per plate and society
CREATE UNIQUE INDEX IF NOT EXISTS uq_visits_inside ON visits (society_id, plate) WHERE status = 'inside';
CREATE EXTENSION IF NOT EXISTS pg_trgm;
-- plate search is "contains" (LIKE '%LEA18%'); a trigram index keeps it fast at millions of rows
CREATE INDEX IF NOT EXISTS ix_detections_plate_trgm ON detections USING gin (plate gin_trgm_ops);
CREATE INDEX IF NOT EXISTS ix_detections_detected_at_desc ON detections (detected_at DESC);
CREATE INDEX IF NOT EXISTS ix_alerts_open ON alerts (zone_id, created_at DESC) WHERE status <> 'closed';
-- /media looks a file up by its path to check the viewer's zone
CREATE INDEX IF NOT EXISTS ix_detections_snapshot_path ON detections (snapshot_path) WHERE snapshot_path IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_detections_plate_crop_path ON detections (plate_crop_path) WHERE plate_crop_path IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_alerts_snapshot_path ON alerts ((details ->> 'snapshot_path')) WHERE details ? 'snapshot_path';
CREATE INDEX IF NOT EXISTS ix_evidence_file_path ON evidence (file_path);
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
            conn.execute(text("DROP FUNCTION IF EXISTS ivvsp_audit_hash(audit_logs) CASCADE"))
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
