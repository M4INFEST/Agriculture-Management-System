# -*- coding: utf-8 -*-
"""
FIELDOS — Middleware Layer (v2.0)
==================================
Provides:
  1. authenticateUser  — JWT Bearer token validation
  2. attachUserContext — Attaches user_id + session_id to request
  3. validateSessionOwnership — IDOR prevention
  4. logEvent          — Async event queue decorator
  5. require_json      — Content-type guard
"""

import time
import json
import uuid
import logging
from functools import wraps
from datetime import datetime, timedelta

from flask import request, jsonify, g

log = logging.getLogger("fieldos.middleware")

# ── JWT constants ─────────────────────────────────────────────────────────────
# Import from config — fallback to env var or hardcoded dev key
import os
JWT_SECRET = os.environ.get("FIELDOS_JWT_SECRET", "FIELDOS_JWT_DEV_SECRET_CHANGE_IN_PROD")
JWT_ALG    = "HS256"
JWT_EXPIRY_HOURS = 24

# ──────────────────────────────────────────────────────────────────────────────
# 1. JWT Utilities
# ──────────────────────────────────────────────────────────────────────────────

def _b64url_encode(data: bytes) -> str:
    import base64
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

def _b64url_decode(s: str) -> bytes:
    import base64
    padding = 4 - len(s) % 4
    return base64.urlsafe_b64decode(s + "=" * padding)

def generate_jwt(user_id: str, user_type: str = "user",
                 username: str = "") -> str:
    """Issue a signed JWT valid for JWT_EXPIRY_HOURS."""
    import hmac
    import hashlib

    header  = _b64url_encode(json.dumps(
        {"alg": JWT_ALG, "typ": "JWT"}).encode())
    payload = _b64url_encode(json.dumps({
        "user_id":   user_id,
        "user_type": user_type,
        "username":  username,
        "iat":       int(time.time()),
        "exp":       int(time.time()) + JWT_EXPIRY_HOURS * 3600,
        "jti":       str(uuid.uuid4()),
    }).encode())

    sig_input = f"{header}.{payload}".encode()
    sig = hmac.new(JWT_SECRET.encode(), sig_input, hashlib.sha256).digest()
    signature = _b64url_encode(sig)
    return f"{header}.{payload}.{signature}"

def validate_jwt(token: str) -> dict:
    """
    Validate JWT and return payload dict.
    Raises ValueError on bad signature or expiry.
    """
    import hmac
    import hashlib

    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("Malformed JWT")
        header, payload, sig = parts

        expected_input = f"{header}.{payload}".encode()
        expected_sig = hmac.new(
            JWT_SECRET.encode(), expected_input, hashlib.sha256).digest()
        expected_b64 = _b64url_encode(expected_sig)

        if not hmac.compare_digest(sig, expected_b64):
            raise ValueError("Invalid signature")

        data = json.loads(_b64url_decode(payload).decode())

        if data.get("exp", 0) < int(time.time()):
            raise ValueError("Token expired")

        return data
    except ValueError:
        raise
    except Exception as e:
        raise ValueError(f"JWT decode error: {e}")


# ──────────────────────────────────────────────────────────────────────────────
# 2. authenticateUser — JWT Bearer decorator
# ──────────────────────────────────────────────────────────────────────────────

def authenticateUser(f):
    """
    Validates Authorization: Bearer <JWT> header.
    Also accepts legacy X-Session-Token (DB lookup) for backwards compat.
    Sets request.user_id, request.user_type.
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        # ── Try new JWT first ─────────────────────────────────────────
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
            try:
                payload = validate_jwt(token)
                request.user_id   = payload["user_id"]
                request.user_type = payload.get("user_type", "user")
                request.username  = payload.get("username", "")
                return f(*args, **kwargs)
            except ValueError as e:
                return jsonify({
                    "success": False,
                    "error": str(e),
                    "code": "INVALID_JWT"
                }), 401

        # ── Fallback: legacy X-Session-Token (DB lookup) ──────────────
        legacy_token = request.headers.get("X-Session-Token", "")
        if legacy_token:
            try:
                from core.database import get_db
                db = get_db()
                with db.db() as conn:
                    row = conn.execute(
                        "SELECT id, user_type, username FROM users "
                        "WHERE session_token=? AND is_active=1",
                        (legacy_token,)
                    ).fetchone()
                if not row:
                    return jsonify({
                        "success": False,
                        "error": "Invalid or expired session token",
                        "code": "INVALID_TOKEN"
                    }), 401
                request.user_id   = row["id"]
                request.user_type = row["user_type"]
                request.username  = row.get("username", "")
                return f(*args, **kwargs)
            except Exception as e:
                return jsonify({
                    "success": False,
                    "error": str(e),
                    "code": "AUTH_ERROR"
                }), 500

        return jsonify({
            "success": False,
            "error": "Authentication required — provide Authorization: Bearer <JWT>",
            "code": "NO_AUTH"
        }), 401

    return decorated


# ──────────────────────────────────────────────────────────────────────────────
# 3. attachUserContext — sets g.user_id from request for child calls
# ──────────────────────────────────────────────────────────────────────────────

def attachUserContext(f):
    """
    Must be applied AFTER authenticateUser.
    Copies request.user_id → g.user_id so nested helpers can access it.
    Also grabs X-Session-ID from headers if present.
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        g.user_id   = getattr(request, "user_id", None)
        g.user_type = getattr(request, "user_type", "user")
        g.session_id = request.headers.get("X-Session-ID", "") or None
        return f(*args, **kwargs)
    return decorated


# ──────────────────────────────────────────────────────────────────────────────
# 4. validateSessionOwnership — IDOR prevention
# ──────────────────────────────────────────────────────────────────────────────

def validateSessionOwnership(f):
    """
    Verifies that the session_id in X-Session-ID header belongs to the
    authenticated user. Must be applied after authenticateUser.
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        session_id = request.headers.get("X-Session-ID", "")
        if not session_id:
            # Some routes don't require a session
            return f(*args, **kwargs)

        user_id = getattr(request, "user_id", None)
        if not user_id:
            return jsonify({
                "success": False,
                "error": "Authentication context missing",
                "code": "NO_USER_CONTEXT"
            }), 401

        try:
            from core.database import get_db
            db = get_db()
            session = db.get_session(session_id)
            if not session:
                return jsonify({
                    "success": False,
                    "error": "Session not found",
                    "code": "SESSION_NOT_FOUND"
                }), 404
            if session["user_id"] != user_id:
                log.warning(
                    "IDOR attempt: user=%s tried to access session=%s (owner=%s)",
                    user_id, session_id, session["user_id"]
                )
                return jsonify({
                    "success": False,
                    "error": "Forbidden — you do not own this session",
                    "code": "FORBIDDEN_SESSION"
                }), 403
            # Attach to request for downstream use
            request.session_id    = session_id
            request.session_stage = session.get("current_stage")
            request.session_status = session.get("status")
        except Exception as e:
            return jsonify({
                "success": False,
                "error": str(e),
                "code": "SESSION_LOOKUP_ERROR"
            }), 500

        return f(*args, **kwargs)
    return decorated


# ──────────────────────────────────────────────────────────────────────────────
# 5. logEvent — async decorator that logs to the event queue
# ──────────────────────────────────────────────────────────────────────────────

def logEvent(action_type: str, page_name: str = ""):
    """
    Decorator factory. Logs the event AFTER the route executes.
    Non-blocking: uses the background event queue worker.
    Usage:
        @logEvent("scan_started", "scan_page")
        def my_route(): ...
    """
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            t0 = time.time()
            response = f(*args, **kwargs)
            latency_ms = (time.time() - t0) * 1000

            # Fire-and-forget via queue
            try:
                from workers.event_queue import event_queue
                uid = getattr(request, "user_id", None)
                sid = getattr(request, "session_id", None) or \
                      request.headers.get("X-Session-ID")
                if uid:
                    event_queue.push({
                        "user_id":     uid,
                        "session_id":  sid,
                        "action_type": action_type,
                        "page_name":   page_name,
                        "latency_ms":  round(latency_ms, 2),
                        "device_id":   request.headers.get("X-Device-ID"),
                        "metadata": {
                            "path":   request.path,
                            "method": request.method,
                            "ip":     request.remote_addr,
                        },
                    })
            except Exception as e:
                log.debug("logEvent push failed (non-fatal): %s", e)

            return response
        return decorated
    return decorator


# ──────────────────────────────────────────────────────────────────────────────
# 6. require_json — content-type guard for POST routes
# ──────────────────────────────────────────────────────────────────────────────

def require_json(f):
    """Reject POST requests without JSON content-type."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if request.method == "POST":
            ct = request.content_type or ""
            if "application/json" not in ct and \
               "multipart/form-data" not in ct and \
               "application/x-www-form-urlencoded" not in ct:
                return jsonify({
                    "success": False,
                    "error": "Content-Type must be application/json",
                    "code": "BAD_CONTENT_TYPE"
                }), 415
        return f(*args, **kwargs)
    return decorated
