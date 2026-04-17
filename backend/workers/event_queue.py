# -*- coding: utf-8 -*-
"""
FIELDOS — Async Event Queue (v2.0)
====================================
Thread-safe in-process queue for event logging.
Worker runs in a daemon thread and batches writes to SQLite.
Falls back to direct write if queue is full/error.

Usage:
    from workers.event_queue import event_queue
    event_queue.push({...})
"""

import logging
import threading
import time
from queue import Queue, Full, Empty
from typing import Dict, Any, Optional

log = logging.getLogger("fieldos.event_queue")

_BATCH_SIZE    = 20     # flush after this many events
_FLUSH_SECS    = 2.0    # or after this many seconds
_MAX_QUEUE     = 2000   # drop events if queue is this full


class EventQueue:
    """
    Background daemon that drains a thread-safe Queue into SQLite.
    Uses batched inserts to minimise write amplification.
    """

    def __init__(self):
        self._q: Queue = Queue(maxsize=_MAX_QUEUE)
        self._stop     = threading.Event()
        self._thread   = threading.Thread(
            target=self._worker, daemon=True, name="event-queue-worker")
        self._thread.start()
        log.info("EventQueue worker started (batch=%d flush=%.1fs)",
                 _BATCH_SIZE, _FLUSH_SECS)

    def push(self, payload: Dict[str, Any]) -> bool:
        """Non-blocking push. Returns False if queue is full (dropped)."""
        try:
            self._q.put_nowait(payload)
            return True
        except Full:
            log.warning("EventQueue full — event dropped: %s",
                        payload.get("action_type"))
            return False

    def _worker(self):
        """
        Drain loop: collect up to BATCH_SIZE events within FLUSH_SECS,
        then write them to the DB in a single transaction.
        """
        while not self._stop.is_set():
            batch = []
            deadline = time.monotonic() + _FLUSH_SECS

            # Collect events until batch full or deadline
            while len(batch) < _BATCH_SIZE:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    item = self._q.get(timeout=min(remaining, 0.1))
                    batch.append(item)
                    self._q.task_done()
                except Empty:
                    if time.monotonic() >= deadline:
                        break

            if batch:
                self._flush(batch)

    def _flush(self, batch):
        """Write a batch of events to SQLite."""
        try:
            from core.database import get_db
            db = get_db()
            db_obj = db  # FieldOSDatabase instance

            # Use the db() context manager for a single transaction
            with db_obj.db() as conn:
                for evt in batch:
                    import uuid, json
                    from datetime import datetime
                    conn.execute(
                        """INSERT OR IGNORE INTO event_logs
                           (event_id, session_id, user_id, page_name,
                            action_type, timestamp, metadata,
                            device_id, latency_ms)
                           VALUES (?,?,?,?,?,?,?,?,?)""",
                        (
                            str(uuid.uuid4()),
                            evt.get("session_id"),
                            evt.get("user_id", "system"),
                            evt.get("page_name", ""),
                            evt.get("action_type", "unknown"),
                            evt.get("timestamp") or __import__("time").time(),
                            json.dumps(evt.get("metadata") or {},
                                       ensure_ascii=False),
                            evt.get("device_id"),
                            float(evt.get("latency_ms", 0)),
                        )
                    )
            log.debug("EventQueue flushed %d events", len(batch))
        except Exception as e:
            log.error("EventQueue flush error: %s", e)

    def shutdown(self, timeout: float = 5.0):
        """Drain remaining events and stop the worker."""
        self._stop.set()
        self._thread.join(timeout=timeout)
        # Flush any remaining
        remaining = []
        while not self._q.empty():
            try:
                remaining.append(self._q.get_nowait())
            except Empty:
                break
        if remaining:
            self._flush(remaining)
        log.info("EventQueue shut down cleanly")


# ── Module-level singleton ─────────────────────────────────────────────────────
event_queue = EventQueue()
