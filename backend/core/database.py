# -*- coding: utf-8 -*-
"""
FIELDOS — Core Database Layer (v2.0)
====================================
Non-destructive schema EXTENSION on top of existing fieldos.db.
Adds: Sessions, EventLogs, Recommendations, ExecutionLogs with
full user_id + session_id linkage across ALL tables.

Safe to run on existing DB — uses IF NOT EXISTS + ALTER TABLE
with nullable columns first, then can be hardened.
"""

import sqlite3
import uuid
import json
import logging
from datetime import datetime
from pathlib import Path
from contextlib import contextmanager
from threading import Lock as ThreadLock
from typing import Optional, Dict, Any, List

log = logging.getLogger("fieldos.db")

# ── New tables SQL (additive — never drops existing tables) ──────────────────

_UPGRADE_SCHEMA = """
-- ══════════════════════════════════════════════════════
-- NEW TABLE: workflow_sessions
-- Tracks each user's 9-stage pipeline lifecycle
-- ══════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS workflow_sessions (
    session_id    TEXT PRIMARY KEY,
    user_id       TEXT NOT NULL,
    current_stage TEXT NOT NULL DEFAULT 'scan_started',
    status        TEXT NOT NULL DEFAULT 'active',
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    metadata      TEXT DEFAULT '{}',
    FOREIGN KEY (user_id) REFERENCES users(id)
);
CREATE INDEX IF NOT EXISTS idx_ws_user   ON workflow_sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_ws_status ON workflow_sessions(status);

-- ══════════════════════════════════════════════════════
-- NEW TABLE: event_logs
-- Global event logging across ALL pages and actions
-- ══════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS event_logs (
    event_id    TEXT PRIMARY KEY,
    session_id  TEXT,
    user_id     TEXT NOT NULL,
    page_name   TEXT NOT NULL DEFAULT '',
    action_type TEXT NOT NULL,
    timestamp   REAL NOT NULL,
    metadata    TEXT DEFAULT '{}',
    device_id   TEXT DEFAULT NULL,
    latency_ms  REAL DEFAULT 0,
    FOREIGN KEY (user_id) REFERENCES users(id)
);
CREATE INDEX IF NOT EXISTS idx_el_session ON event_logs(session_id);
CREATE INDEX IF NOT EXISTS idx_el_user    ON event_logs(user_id);
CREATE INDEX IF NOT EXISTS idx_el_ts      ON event_logs(timestamp);
CREATE INDEX IF NOT EXISTS idx_el_action  ON event_logs(action_type);

-- ══════════════════════════════════════════════════════
-- NEW TABLE: scan_results (replaces / extends disease_scans)
-- Stores real model output with full session linkage
-- ══════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS scan_results (
    id                TEXT PRIMARY KEY,
    session_id        TEXT,
    user_id           TEXT NOT NULL,
    image_path        TEXT DEFAULT '',
    disease_predicted TEXT NOT NULL DEFAULT 'Unknown',
    confidence_score  REAL DEFAULT 0,
    raw_model_output  TEXT DEFAULT '{}',
    crop_type         TEXT DEFAULT '',
    field_name        TEXT DEFAULT '',
    location          TEXT DEFAULT '',
    area_acres        REAL DEFAULT 0,
    created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id)    REFERENCES users(id),
    FOREIGN KEY (session_id) REFERENCES workflow_sessions(session_id)
);
CREATE INDEX IF NOT EXISTS idx_sr_session ON scan_results(session_id);
CREATE INDEX IF NOT EXISTS idx_sr_user    ON scan_results(user_id);

-- ══════════════════════════════════════════════════════
-- NEW TABLE: recommendations
-- Chemical recommendation per session
-- ══════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS recommendations (
    id                  TEXT PRIMARY KEY,
    session_id          TEXT,
    user_id             TEXT NOT NULL,
    pesticide_name      TEXT NOT NULL DEFAULT '',
    dosage              TEXT DEFAULT '',
    reason              TEXT DEFAULT '',
    chemical_details    TEXT DEFAULT '{}',
    safety_restrictions TEXT DEFAULT '{}',
    created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id)    REFERENCES users(id),
    FOREIGN KEY (session_id) REFERENCES workflow_sessions(session_id)
);
CREATE INDEX IF NOT EXISTS idx_rec_session ON recommendations(session_id);
CREATE INDEX IF NOT EXISTS idx_rec_user    ON recommendations(user_id);

-- ══════════════════════════════════════════════════════
-- NEW TABLE: execution_logs
-- Dry run AND real dispensing with retry tracking
-- ══════════════════════════════════════════════════════
CREATE TABLE IF NOT EXISTS execution_logs (
    id              TEXT PRIMARY KEY,
    session_id      TEXT,
    user_id         TEXT NOT NULL,
    execution_type  TEXT NOT NULL DEFAULT 'dry_run',
    status          TEXT NOT NULL DEFAULT 'pending',
    hardware_metrics TEXT DEFAULT '{}',
    retry_count     INTEGER DEFAULT 0,
    failure_reason  TEXT DEFAULT '',
    device_response TEXT DEFAULT '{}',
    latency_ms      REAL DEFAULT 0,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id)    REFERENCES users(id),
    FOREIGN KEY (session_id) REFERENCES workflow_sessions(session_id)
);
CREATE INDEX IF NOT EXISTS idx_exlog_session ON execution_logs(session_id);
CREATE INDEX IF NOT EXISTS idx_exlog_user    ON execution_logs(user_id);
CREATE INDEX IF NOT EXISTS idx_exlog_type    ON execution_logs(execution_type);
"""

# ── Columns to inject into EXISTING tables (safe ALTER TABLE) ─────────────

_MIGRATION_COLUMNS = [
    # (table, column, definition)
    ("disease_scans",         "session_id",  "TEXT DEFAULT NULL"),
    ("dry_run_calibrations",  "session_id",  "TEXT DEFAULT NULL"),
    ("dispensing_logs",       "session_id",  "TEXT DEFAULT NULL"),
    ("billing_reports",       "session_id",  "TEXT DEFAULT NULL"),
    ("preliminary_assessments","session_id", "TEXT DEFAULT NULL"),
]


class FieldOSDatabase:
    """
    Drop-in extension of the existing FieldDatabase.
    Only adds new tables / columns — never drops or modifies existing schema.
    """

    def __init__(self, db_path: str = "field_data.db"):
        self.db_path = Path(db_path)
        self._pool: list = []
        self._pool_max = 8
        self._lock = ThreadLock()
        self._apply_schema()

    # ── Connection pool ──────────────────────────────────────────────────────

    def _new_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
            timeout=30,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA cache_size=-8000")
        conn.execute("PRAGMA temp_store=MEMORY")
        return conn

    def _get(self) -> sqlite3.Connection:
        with self._lock:
            if self._pool:
                return self._pool.pop()
        return self._new_conn()

    def _put(self, conn: sqlite3.Connection):
        try:
            conn.execute("SELECT 1")
            with self._lock:
                if len(self._pool) < self._pool_max:
                    self._pool.append(conn)
                    return
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass

    @contextmanager
    def db(self):
        conn = self._get()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            self._put(conn)

    # ── Schema application ───────────────────────────────────────────────────

    def _apply_schema(self):
        """Create new tables + inject session_id into old tables safely."""
        with self.db() as conn:
            conn.executescript(_UPGRADE_SCHEMA)

        # Inject session_id columns into legacy tables (idempotent)
        with self.db() as conn:
            for table, col, defn in _MIGRATION_COLUMNS:
                try:
                    conn.execute(
                        f"ALTER TABLE {table} ADD COLUMN {col} {defn}"
                    )
                    log.info("Migrated: %s.%s added", table, col)
                except sqlite3.OperationalError as e:
                    if "duplicate column" in str(e).lower():
                        pass  # already migrated
                    else:
                        log.warning("Migration skip %s.%s: %s", table, col, e)

        log.info("FieldOSDatabase schema ready: %s", self.db_path)

    # ══════════════════════════════════════════════════════════════════════════
    # SESSION MANAGEMENT
    # ══════════════════════════════════════════════════════════════════════════

    def create_session(self, user_id: str) -> Dict[str, Any]:
        """Create a fresh workflow session at stage scan_started."""
        session_id = str(uuid.uuid4())
        now = datetime.utcnow().isoformat()
        try:
            with self.db() as conn:
                conn.execute(
                    """INSERT INTO workflow_sessions
                       (session_id, user_id, current_stage, status,
                        created_at, updated_at, metadata)
                       VALUES (?,?,?,?,?,?,?)""",
                    (session_id, user_id, "scan_started", "active",
                     now, now, "{}")
                )
            return {"success": True, "session_id": session_id,
                    "current_stage": "scan_started"}
        except Exception as e:
            log.error("create_session: %s", e)
            return {"success": False, "error": str(e)}

    def get_active_session(self, user_id: str) -> Optional[Dict[str, Any]]:
        """Return the most recent active session for a user, or None."""
        try:
            with self.db() as conn:
                row = conn.execute(
                    """SELECT * FROM workflow_sessions
                       WHERE user_id=? AND status='active'
                       ORDER BY updated_at DESC LIMIT 1""",
                    (user_id,)
                ).fetchone()
            if not row:
                return None
            d = dict(row)
            d["metadata"] = json.loads(d.get("metadata") or "{}")
            return d
        except Exception as e:
            log.error("get_active_session: %s", e)
            return None

    def advance_session_stage(self, session_id: str, user_id: str,
                               next_stage: str,
                               metadata: Dict = None) -> Dict[str, Any]:
        """Advance a session to the next valid stage."""
        now = datetime.utcnow().isoformat()
        meta_str = json.dumps(metadata or {})
        try:
            with self.db() as conn:
                conn.execute(
                    """UPDATE workflow_sessions
                       SET current_stage=?, updated_at=?, metadata=?
                       WHERE session_id=? AND user_id=?""",
                    (next_stage, now, meta_str, session_id, user_id)
                )
            return {"success": True, "current_stage": next_stage}
        except Exception as e:
            log.error("advance_session_stage: %s", e)
            return {"success": False, "error": str(e)}

    def abandon_session(self, session_id: str, user_id: str) -> bool:
        """Mark a session as abandoned (never delete — keep for history)."""
        try:
            with self.db() as conn:
                conn.execute(
                    """UPDATE workflow_sessions SET status='abandoned',
                       updated_at=? WHERE session_id=? AND user_id=?""",
                    (datetime.utcnow().isoformat(), session_id, user_id)
                )
            return True
        except Exception as e:
            log.error("abandon_session: %s", e)
            return False

    def complete_session(self, session_id: str, user_id: str) -> bool:
        """Mark a session as completed."""
        try:
            with self.db() as conn:
                conn.execute(
                    """UPDATE workflow_sessions SET status='completed',
                       updated_at=? WHERE session_id=? AND user_id=?""",
                    (datetime.utcnow().isoformat(), session_id, user_id)
                )
            return True
        except Exception as e:
            log.error("complete_session: %s", e)
            return False

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Get a specific session by ID."""
        try:
            with self.db() as conn:
                row = conn.execute(
                    "SELECT * FROM workflow_sessions WHERE session_id=?",
                    (session_id,)
                ).fetchone()
            if not row:
                return None
            d = dict(row)
            d["metadata"] = json.loads(d.get("metadata") or "{}")
            return d
        except Exception as e:
            log.error("get_session: %s", e)
            return None

    def get_session_history(self, user_id: str,
                            limit: int = 20) -> List[Dict]:
        """Return all sessions for a user, newest first."""
        try:
            with self.db() as conn:
                rows = conn.execute(
                    """SELECT * FROM workflow_sessions
                       WHERE user_id=?
                       ORDER BY created_at DESC LIMIT ?""",
                    (user_id, limit)
                ).fetchall()
            return [dict(r) for r in rows]
        except Exception as e:
            log.error("get_session_history: %s", e)
            return []

    # ══════════════════════════════════════════════════════════════════════════
    # EVENT LOGGING
    # ══════════════════════════════════════════════════════════════════════════

    def log_event(self, user_id: str, action_type: str,
                  page_name: str = "",
                  session_id: str = None,
                  metadata: Dict = None,
                  device_id: str = None,
                  latency_ms: float = 0) -> str:
        """Insert one event log record. Returns event_id."""
        event_id = str(uuid.uuid4())
        try:
            with self.db() as conn:
                conn.execute(
                    """INSERT INTO event_logs
                       (event_id, session_id, user_id, page_name,
                        action_type, timestamp, metadata, device_id, latency_ms)
                       VALUES (?,?,?,?,?,?,?,?,?)""",
                    (event_id, session_id, user_id, page_name,
                     action_type,
                     datetime.utcnow().timestamp(),
                     json.dumps(metadata or {}, ensure_ascii=False),
                     device_id, latency_ms)
                )
        except Exception as e:
            log.error("log_event: %s", e)
        return event_id

    def get_user_events(self, user_id: str, session_id: str = None,
                        limit: int = 200) -> List[Dict]:
        """Fetch events for a user, optionally filtered by session."""
        try:
            with self.db() as conn:
                if session_id:
                    rows = conn.execute(
                        """SELECT * FROM event_logs
                           WHERE user_id=? AND session_id=?
                           ORDER BY timestamp DESC LIMIT ?""",
                        (user_id, session_id, limit)
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """SELECT * FROM event_logs
                           WHERE user_id=?
                           ORDER BY timestamp DESC LIMIT ?""",
                        (user_id, limit)
                    ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                try:
                    d["metadata"] = json.loads(d.get("metadata") or "{}")
                except Exception:
                    pass
                result.append(d)
            return result
        except Exception as e:
            log.error("get_user_events: %s", e)
            return []

    # ══════════════════════════════════════════════════════════════════════════
    # SCAN RESULTS (new table with session linkage)
    # ══════════════════════════════════════════════════════════════════════════

    def save_scan_result(self, user_id: str, session_id: str,
                         disease_predicted: str, confidence_score: float,
                         raw_model_output: Dict,
                         crop_type: str = "", field_name: str = "",
                         location: str = "", area_acres: float = 0,
                         image_path: str = "") -> Dict[str, Any]:
        scan_id = str(uuid.uuid4())
        try:
            with self.db() as conn:
                conn.execute(
                    """INSERT INTO scan_results
                       (id, session_id, user_id, image_path,
                        disease_predicted, confidence_score,
                        raw_model_output, crop_type, field_name,
                        location, area_acres, created_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (scan_id, session_id, user_id, image_path,
                     disease_predicted, float(confidence_score),
                     json.dumps(raw_model_output, ensure_ascii=False),
                     crop_type, field_name, location,
                     float(area_acres),
                     datetime.utcnow().isoformat())
                )
            return {"success": True, "id": scan_id}
        except Exception as e:
            log.error("save_scan_result: %s", e)
            return {"success": False, "error": str(e)}

    def get_session_scan(self, session_id: str) -> Optional[Dict]:
        """Get the scan result for a session."""
        try:
            with self.db() as conn:
                row = conn.execute(
                    """SELECT * FROM scan_results
                       WHERE session_id=? ORDER BY created_at DESC LIMIT 1""",
                    (session_id,)
                ).fetchone()
            if not row:
                return None
            d = dict(row)
            try:
                d["raw_model_output"] = json.loads(
                    d.get("raw_model_output") or "{}")
            except Exception:
                pass
            return d
        except Exception as e:
            log.error("get_session_scan: %s", e)
            return None

    # ══════════════════════════════════════════════════════════════════════════
    # RECOMMENDATIONS
    # ══════════════════════════════════════════════════════════════════════════

    def save_recommendation(self, user_id: str, session_id: str,
                            pesticide_name: str, dosage: str = "",
                            reason: str = "",
                            chemical_details: Dict = None,
                            safety_restrictions: Dict = None) -> Dict:
        rec_id = str(uuid.uuid4())
        try:
            with self.db() as conn:
                conn.execute(
                    """INSERT INTO recommendations
                       (id, session_id, user_id, pesticide_name, dosage,
                        reason, chemical_details, safety_restrictions, created_at)
                       VALUES (?,?,?,?,?,?,?,?,?)""",
                    (rec_id, session_id, user_id, pesticide_name,
                     dosage, reason,
                     json.dumps(chemical_details or {}, ensure_ascii=False),
                     json.dumps(safety_restrictions or {}, ensure_ascii=False),
                     datetime.utcnow().isoformat())
                )
            return {"success": True, "id": rec_id}
        except Exception as e:
            log.error("save_recommendation: %s", e)
            return {"success": False, "error": str(e)}

    def get_session_recommendations(self, session_id: str) -> List[Dict]:
        try:
            with self.db() as conn:
                rows = conn.execute(
                    """SELECT * FROM recommendations
                       WHERE session_id=? ORDER BY created_at""",
                    (session_id,)
                ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                for field in ("chemical_details", "safety_restrictions"):
                    try:
                        d[field] = json.loads(d.get(field) or "{}")
                    except Exception:
                        pass
                result.append(d)
            return result
        except Exception as e:
            log.error("get_session_recommendations: %s", e)
            return []

    # ══════════════════════════════════════════════════════════════════════════
    # EXECUTION LOGS (dry-run + dispensing)
    # ══════════════════════════════════════════════════════════════════════════

    def create_execution_log(self, user_id: str, session_id: str,
                             execution_type: str,
                             hardware_metrics: Dict = None) -> Dict:
        log_id = str(uuid.uuid4())
        now = datetime.utcnow().isoformat()
        try:
            with self.db() as conn:
                conn.execute(
                    """INSERT INTO execution_logs
                       (id, session_id, user_id, execution_type,
                        status, hardware_metrics, created_at, updated_at)
                       VALUES (?,?,?,?,?,?,?,?)""",
                    (log_id, session_id, user_id, execution_type,
                     "in_progress",
                     json.dumps(hardware_metrics or {}, ensure_ascii=False),
                     now, now)
                )
            return {"success": True, "id": log_id}
        except Exception as e:
            log.error("create_execution_log: %s", e)
            return {"success": False, "error": str(e)}

    def update_execution_log(self, log_id: str, status: str,
                             hardware_metrics: Dict = None,
                             retry_count: int = 0,
                             failure_reason: str = "",
                             device_response: Dict = None,
                             latency_ms: float = 0) -> bool:
        try:
            with self.db() as conn:
                conn.execute(
                    """UPDATE execution_logs
                       SET status=?, hardware_metrics=?, retry_count=?,
                           failure_reason=?, device_response=?,
                           latency_ms=?, updated_at=?
                       WHERE id=?""",
                    (status,
                     json.dumps(hardware_metrics or {}, ensure_ascii=False),
                     retry_count, failure_reason,
                     json.dumps(device_response or {}, ensure_ascii=False),
                     latency_ms,
                     datetime.utcnow().isoformat(),
                     log_id)
                )
            return True
        except Exception as e:
            log.error("update_execution_log: %s", e)
            return False

    def get_session_execution_logs(self, session_id: str) -> List[Dict]:
        try:
            with self.db() as conn:
                rows = conn.execute(
                    """SELECT * FROM execution_logs
                       WHERE session_id=? ORDER BY created_at""",
                    (session_id,)
                ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                for field in ("hardware_metrics", "device_response"):
                    try:
                        d[field] = json.loads(d.get(field) or "{}")
                    except Exception:
                        pass
                result.append(d)
            return result
        except Exception as e:
            log.error("get_session_execution_logs: %s", e)
            return []

    # ══════════════════════════════════════════════════════════════════════════
    # MIGRATION: assign session_id to orphaned legacy rows
    # ══════════════════════════════════════════════════════════════════════════

    def run_data_migration(self) -> Dict[str, int]:
        """
        One-time migration: For each legacy row without a session_id,
        create a synthetic completed session and link the row to it.
        Safe to run multiple times (idempotent).
        """
        counts: Dict[str, int] = {}
        tables = [
            ("disease_scans", "user_id", "scanned_at"),
            ("dry_run_calibrations", "user_id", "created_at"),
            ("dispensing_logs", "user_id", "recorded_at"),
            ("billing_reports", "user_id", "created_at"),
        ]

        with self.db() as conn:
            for table, uid_col, ts_col in tables:
                try:
                    rows = conn.execute(
                        f"""SELECT rowid, {uid_col}, {ts_col}
                            FROM {table}
                            WHERE session_id IS NULL
                            LIMIT 1000"""
                    ).fetchall()
                    c = 0
                    for row in rows:
                        sid = str(uuid.uuid4())
                        uid = row[uid_col]
                        ts = row[ts_col] or datetime.utcnow().isoformat()
                        # Insert synthetic session
                        conn.execute(
                            """INSERT OR IGNORE INTO workflow_sessions
                               (session_id, user_id, current_stage,
                                status, created_at, updated_at)
                               VALUES (?,?,'dispensing_completed',
                                       'completed',?,?)""",
                            (sid, uid, ts, ts)
                        )
                        # Link row
                        conn.execute(
                            f"UPDATE {table} SET session_id=? WHERE rowid=?",
                            (sid, row[0])
                        )
                        c += 1
                    counts[table] = c
                    if c:
                        log.info("Migrated %d rows in %s", c, table)
                except Exception as e:
                    log.warning("Migration error for %s: %s", table, e)
                    counts[table] = -1

        return counts


# ── Module-level singleton ────────────────────────────────────────────────────

_db_instance: Optional[FieldOSDatabase] = None


def get_db(db_path: str = "field_data.db") -> FieldOSDatabase:
    global _db_instance
    if _db_instance is None:
        _db_instance = FieldOSDatabase(db_path)
    return _db_instance
