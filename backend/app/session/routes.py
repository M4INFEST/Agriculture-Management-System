# -*- coding: utf-8 -*-
"""
FIELDOS — Session Routes (v2.0)
================================
Handles:
  POST /api/session/start
  POST /api/session/abandon
  GET  /api/session/resume
  GET  /api/session/active
  POST /api/session/advance
  GET  /api/session/history
"""

import logging
from flask import Blueprint, request, jsonify

from core.middleware import (authenticateUser, attachUserContext,
                              validateSessionOwnership, logEvent)
from core.database import get_db
from app.workflow.engine import WorkflowEngine

log = logging.getLogger("fieldos.session")
bp  = Blueprint("session", __name__, url_prefix="/api/session")


# ──────────────────────────────────────────────────────────────────────────────

@bp.post("/start")
@authenticateUser
@attachUserContext
@logEvent("session_started", "any")
def session_start():
    """Create a new workflow session."""
    db = get_db()
    result = db.create_session(user_id=request.user_id)
    if result["success"]:
        return jsonify({
            "success":    True,
            "session_id": result["session_id"],
            "stage":      result["current_stage"],
            "message":    "New session started",
        }), 201
    return jsonify({"success": False, "error": result.get("error")}), 500


@bp.post("/abandon")
@authenticateUser
@attachUserContext
@validateSessionOwnership
@logEvent("session_abandoned", "any")
def session_abandon():
    """Mark the current session as abandoned (kept for history)."""
    session_id = request.session_id or \
                 (request.get_json(silent=True) or {}).get("session_id")
    if not session_id:
        return jsonify({"success": False,
                        "error": "session_id required"}), 400
    db = get_db()
    ok = db.abandon_session(session_id, request.user_id)
    return jsonify({"success": ok,
                    "message": "Session abandoned" if ok else "Failed"}), \
           200 if ok else 500


@bp.get("/active")
@authenticateUser
@attachUserContext
def session_active():
    """Return the user's current active session, or null."""
    db = get_db()
    session = db.get_active_session(request.user_id)
    if session:
        return jsonify({
            "success":      True,
            "has_session":  True,
            "session":      session,
            "resume_page":  WorkflowEngine.get_resume_page(
                session["current_stage"]),
        }), 200
    return jsonify({"success": True, "has_session": False,
                    "session": None}), 200


@bp.get("/resume")
@authenticateUser
@attachUserContext
def session_resume():
    """Return full context to resume a session."""
    db = get_db()
    session = db.get_active_session(request.user_id)
    if not session:
        return jsonify({
            "success":     False,
            "has_session": False,
            "message":     "No active session found",
        }), 404

    payload = WorkflowEngine.build_resume_payload(session, db)
    return jsonify({"success": True, **payload}), 200


@bp.post("/advance")
@authenticateUser
@attachUserContext
@validateSessionOwnership
def session_advance():
    """Advance session to next stage (enforced by workflow engine)."""
    body = request.get_json(silent=True) or {}
    next_stage = body.get("next_stage", "")
    metadata   = body.get("metadata", {})
    session_id = getattr(request, "session_id", None) or \
                 body.get("session_id")

    if not session_id or not next_stage:
        return jsonify({"success": False,
                        "error": "session_id and next_stage required"}), 400

    db     = get_db()
    result = WorkflowEngine.advance(
        db=db, session_id=session_id,
        user_id=request.user_id,
        next_stage=next_stage, metadata=metadata,
    )

    # Log the stage transition event
    if result["success"]:
        from workers.event_queue import event_queue
        event_queue.push({
            "user_id":     request.user_id,
            "session_id":  session_id,
            "action_type": next_stage,
            "page_name":   result.get("resume_page", "unknown"),
            "metadata":    {"from_stage": result.get("from_stage")},
        })

    status = 200 if result["success"] else 400
    return jsonify(result), status


@bp.get("/history")
@authenticateUser
@attachUserContext
def session_history():
    """Return paginated session history for the user."""
    limit = min(int(request.args.get("limit", 20)), 100)
    db    = get_db()
    sessions = db.get_session_history(request.user_id, limit=limit)
    return jsonify({
        "success":  True,
        "count":    len(sessions),
        "sessions": sessions,
    }), 200
