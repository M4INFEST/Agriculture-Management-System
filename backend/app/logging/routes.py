# -*- coding: utf-8 -*-
"""
FIELDOS — Logging Routes (v2.0)
================================
POST /api/logging/event     — log UI events from frontend
GET  /api/logging/events    — fetch all events for user (+ session filter)
GET  /api/logging/timeline  — session timeline for Activity page
"""

import logging
from flask import Blueprint, request, jsonify

from core.middleware import authenticateUser, attachUserContext, logEvent
from core.database import get_db
from workers.event_queue import event_queue

log = logging.getLogger("fieldos.logging")
bp  = Blueprint("logging", __name__, url_prefix="/api/logging")


@bp.post("/event")
@authenticateUser
@attachUserContext
def log_ui_event():
    """
    Frontend sends UI events here (fire-and-forget).
    Pushed to async queue — never blocks the UI.
    """
    data = request.get_json(silent=True) or {}
    if not data.get("action_type"):
        return jsonify({"success": False,
                        "error": "action_type required"}), 400

    event_queue.push({
        "user_id":     request.user_id,
        "session_id":  data.get("session_id") or
                       request.headers.get("X-Session-ID"),
        "action_type": data["action_type"],
        "page_name":   data.get("page_name", ""),
        "metadata":    data.get("metadata", {}),
        "device_id":   data.get("device_id"),
        "latency_ms":  float(data.get("latency_ms", 0)),
    })
    return jsonify({"success": True, "queued": True}), 202


@bp.get("/events")
@authenticateUser
@attachUserContext
def get_events():
    """
    Fetch event history for logged-in user.
    Optional query params:
      ?session_id=...   filter by session
      ?limit=100        max rows (default 200)
      ?action_type=...  filter by action
    """
    db         = get_db()
    session_id = request.args.get("session_id")
    limit      = min(int(request.args.get("limit", 200)), 1000)
    action_flt = request.args.get("action_type")

    events = db.get_user_events(
        user_id=request.user_id,
        session_id=session_id,
        limit=limit,
    )

    if action_flt:
        events = [e for e in events if e.get("action_type") == action_flt]

    return jsonify({
        "success": True,
        "count":   len(events),
        "events":  events,
    }), 200


@bp.get("/timeline")
@authenticateUser
@attachUserContext
def get_timeline():
    """
    Full Activity Timeline for the UI timeline page.
    Returns sessions + their associated events grouped together.
    """
    db    = get_db()
    limit = min(int(request.args.get("limit", 10)), 50)

    sessions = db.get_session_history(request.user_id, limit=limit)
    timeline = []

    for sess in sessions:
        sid    = sess["session_id"]
        events = db.get_user_events(
            user_id=request.user_id,
            session_id=sid,
            limit=50,
        )
        scan   = db.get_session_scan(sid)
        recs   = db.get_session_recommendations(sid)
        exlogs = db.get_session_execution_logs(sid)

        timeline.append({
            "session":         sess,
            "events":          events,
            "scan_result":     scan,
            "recommendations": recs,
            "execution_logs":  exlogs,
        })

    return jsonify({
        "success":  True,
        "count":    len(timeline),
        "timeline": timeline,
    }), 200
