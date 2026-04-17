# -*- coding: utf-8 -*-
"""
FIELDOS — Auth Routes (v2.0)
==============================
POST /api/auth/login   → returns JWT + legacy session_token
POST /api/auth/signup  
POST /api/auth/logout
GET  /api/auth/me
"""

import logging
from flask import Blueprint, request, jsonify

from core.middleware import (authenticateUser, attachUserContext,
                              generate_jwt, logEvent)
from core.database import get_db
from workers.event_queue import event_queue

log = logging.getLogger("fieldos.auth")
bp  = Blueprint("auth", __name__, url_prefix="/api/auth")


@bp.post("/signup")
def auth_signup():
    """Register a new user. Returns user info (no auto-login)."""
    data = request.get_json(silent=True) or {}
    required = ["full_name", "username", "password", "mobile"]
    for field in required:
        if not str(data.get(field, "")).strip():
            return jsonify({"success": False,
                            "error": f"{field} is required"}), 400
    if len(data["password"]) < 6:
        return jsonify({"success": False,
                        "error": "Password min 6 characters"}), 400

    # Delegate to existing FieldDatabase.create_user
    try:
        from main import _get_field_os_db  # compatibility bridge
        db_legacy = _get_field_os_db()
        result = db_legacy.create_user(
            full_name=data["full_name"].strip(),
            username=data["username"].strip().lower(),
            password=data["password"],
            mobile=data["mobile"].strip(),
            user_type=data.get("user_type", "user"),
        )
    except ImportError:
        # Fallback: use core DB directly (reads from same SQLite file)
        db = get_db()
        result = _create_user_direct(db, data)

    if result["success"]:
        event_queue.push({
            "user_id":     result["user"]["id"],
            "action_type": "user_signup",
            "page_name":   "login",
            "metadata":    {"username": result["user"]["username"]},
        })
        return jsonify({"success": True,
                        "message": "Account created",
                        "user": result["user"]}), 201
    return jsonify({"success": False,
                    "error": result.get("error")}), 409


@bp.post("/login")
def auth_login():
    """
    Authenticate user. Returns:
      - JWT (Authorization: Bearer) — new standard
      - session_token — legacy compatibility
    Also checks for active sessions for resume prompt.
    """
    data = request.get_json(silent=True) or {}
    for field in ["username", "password", "mobile"]:
        if not str(data.get(field, "")).strip():
            return jsonify({"success": False,
                            "error": f"{field} is required"}), 400

    try:
        from main import _get_field_os_db
        db_legacy = _get_field_os_db()
        result = db_legacy.login_user(
            username=data["username"].strip().lower(),
            password=data["password"],
            mobile=data["mobile"].strip(),
            user_type=data.get("user_type", "user"),
        )
    except ImportError:
        db = get_db()
        result = _login_user_direct(db, data)

    if not result["success"]:
        return jsonify({"success": False,
                        "error": result.get("error", "Invalid credentials")}), 401

    user = result["user"]
    jwt  = generate_jwt(
        user_id=user["id"],
        user_type=user.get("user_type", "user"),
        username=user.get("username", ""),
    )

    # Check for active session → resume prompt
    db = get_db()
    active_session = db.get_active_session(user["id"])
    has_session    = active_session is not None

    event_queue.push({
        "user_id":     user["id"],
        "action_type": "user_login",
        "page_name":   "login",
        "metadata":    {
            "username":    user.get("username"),
            "has_session": has_session,
        },
    })

    return jsonify({
        "success":       True,
        "message":       "Login successful",
        "jwt":           jwt,
        "user":          user,          # includes legacy session_token
        "has_session":   has_session,
        "active_session": {
            "session_id":    active_session["session_id"],
            "current_stage": active_session["current_stage"],
            "resume_page": __import__("app.workflow.engine",
                            fromlist=["WorkflowEngine"]).WorkflowEngine
                            .get_resume_page(active_session["current_stage"]),
        } if has_session else None,
    }), 200


@bp.post("/logout")
@authenticateUser
def auth_logout():
    """Invalidate the session token and log the event."""
    user_id = getattr(request, "user_id", None)
    # Invalidate legacy session_token
    try:
        from main import _get_field_os_db
        db_legacy = _get_field_os_db()
        with db_legacy._db() as conn:
            conn.execute(
                "UPDATE users SET session_token=NULL WHERE id=?",
                (user_id,)
            )
    except Exception:
        pass

    if user_id:
        event_queue.push({
            "user_id":     user_id,
            "action_type": "user_logout",
            "page_name":   "any",
        })

    return jsonify({"success": True, "message": "Logged out"}), 200


@bp.get("/me")
@authenticateUser
@attachUserContext
def auth_me():
    """Return current user profile + active session info."""
    try:
        from main import _get_field_os_db
        db_legacy = _get_field_os_db()
        with db_legacy._db() as conn:
            row = conn.execute(
                "SELECT id, full_name, username, mobile, user_type, "
                "created_at FROM users WHERE id=?",
                (request.user_id,)
            ).fetchone()
        user = dict(row) if row else {}
    except Exception:
        user = {"id": request.user_id}

    db             = get_db()
    active_session = db.get_active_session(request.user_id)

    return jsonify({
        "success": True,
        "user":    user,
        "active_session": active_session,
    }), 200


# ── Helpers when main.py bridge is unavailable ────────────────────────────────

def _create_user_direct(db, data):
    import hashlib, uuid, secrets
    uid     = str(uuid.uuid4())
    pw_hash = hashlib.sha256(
        ("FIELDOS_SALT_2024_TN_AGRI" + data["password"]).encode()
    ).hexdigest()
    token   = secrets.token_hex(32)
    try:
        with db.db() as conn:
            conn.execute(
                """INSERT INTO users (id, full_name, username, password_hash,
                   mobile, user_type, session_token)
                   VALUES (?,?,?,?,?,?,?)""",
                (uid, data["full_name"].strip(),
                 data["username"].strip().lower(),
                 pw_hash, data["mobile"].strip(),
                 data.get("user_type", "user"), token)
            )
        return {"success": True, "user": {
            "id": uid, "full_name": data["full_name"].strip(),
            "username": data["username"].strip().lower(),
            "mobile": data["mobile"].strip(),
            "user_type": data.get("user_type", "user"),
            "session_token": token,
        }}
    except Exception as e:
        return {"success": False, "error": str(e)}


def _login_user_direct(db, data):
    import hashlib
    pw_hash = hashlib.sha256(
        ("FIELDOS_SALT_2024_TN_AGRI" + data["password"]).encode()
    ).hexdigest()
    try:
        with db.db() as conn:
            row = conn.execute(
                """SELECT * FROM users
                   WHERE username=? AND password_hash=?
                   AND mobile=? AND is_active=1""",
                (data["username"].strip().lower(), pw_hash,
                 data["mobile"].strip())
            ).fetchone()
        if not row:
            return {"success": False, "error": "Invalid credentials"}
        return {"success": True, "user": {
            "id": row["id"], "full_name": row["full_name"],
            "username": row["username"], "mobile": row["mobile"],
            "user_type": row["user_type"],
            "session_token": row["session_token"],
        }}
    except Exception as e:
        return {"success": False, "error": str(e)}
