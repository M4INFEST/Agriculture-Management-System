# -*- coding: utf-8 -*-
"""
FIELDOS — Workflow State Machine (v2.0)
========================================
Enforces the strict 9-stage pipeline.
No stage can be skipped — invalid transitions are rejected.
"""

import logging
from typing import Dict, Any, Optional, Tuple

log = logging.getLogger("fieldos.workflow")

# ── Stage definitions ─────────────────────────────────────────────────────────

STAGES = [
    "scan_started",
    "scan_completed",
    "ai_result_generated",
    "recommendation_viewed",
    "purchase_confirmed",
    "dry_run_started",
    "dry_run_completed",
    "dispensing_started",
    "dispensing_completed",
]

STAGE_INDEX = {s: i for i, s in enumerate(STAGES)}

# Valid transitions: each stage can only go to the NEXT stage
VALID_TRANSITIONS: Dict[str, list] = {
    STAGES[i]: [STAGES[i + 1]]
    for i in range(len(STAGES) - 1)
}
# Terminal stage has no outgoing transitions
VALID_TRANSITIONS[STAGES[-1]] = []

# Stage → Frontend page mapping
STAGE_TO_PAGE: Dict[str, str] = {
    "scan_started":         "scan",
    "scan_completed":       "scan",
    "ai_result_generated":  "results",
    "recommendation_viewed":"purchase",
    "purchase_confirmed":   "purchase",
    "dry_run_started":      "dryrun",
    "dry_run_completed":    "dryrun",
    "dispensing_started":   "dispensing",
    "dispensing_completed": "billing",
}


class WorkflowEngine:
    """
    Enforce stage transitions and provide resume information.
    Stateless — all state is stored in the database.
    """

    @staticmethod
    def is_valid_transition(current: str, next_stage: str) -> Tuple[bool, str]:
        """
        Returns (True, "") if transition is valid.
        Returns (False, reason) if invalid.
        """
        if current not in STAGE_INDEX:
            return False, f"Unknown current stage: '{current}'"
        if next_stage not in STAGE_INDEX:
            return False, f"Unknown next stage: '{next_stage}'"

        allowed = VALID_TRANSITIONS.get(current, [])
        if next_stage not in allowed:
            if STAGE_INDEX[next_stage] < STAGE_INDEX[current]:
                return False, (
                    f"Cannot go backwards: '{current}' → '{next_stage}'. "
                    "Start a new session instead.")
            if STAGE_INDEX[next_stage] > STAGE_INDEX[current] + 1:
                skipped = STAGES[STAGE_INDEX[current] + 1]
                return False, (
                    f"Stage skipped: must complete '{skipped}' before "
                    f"'{next_stage}'.")
            return False, (
                f"Invalid transition: '{current}' → '{next_stage}'")

        return True, ""

    @staticmethod
    def get_resume_page(current_stage: str) -> str:
        """Return the frontend page name for the given stage."""
        return STAGE_TO_PAGE.get(current_stage, "scan")

    @staticmethod
    def advance(db, session_id: str, user_id: str,
                next_stage: str,
                metadata: Dict = None) -> Dict[str, Any]:
        """
        Validate and apply a stage transition.
        db: FieldOSDatabase instance
        Returns: {"success": bool, "current_stage": str, "error": str}
        """
        session = db.get_session(session_id)
        if not session:
            return {"success": False,
                    "error": "Session not found",
                    "code": "SESSION_NOT_FOUND"}

        if session["user_id"] != user_id:
            return {"success": False,
                    "error": "Forbidden",
                    "code": "FORBIDDEN"}

        if session["status"] != "active":
            return {"success": False,
                    "error": f"Session is {session['status']} — cannot advance",
                    "code": "SESSION_INACTIVE"}

        current = session["current_stage"]
        valid, reason = WorkflowEngine.is_valid_transition(current, next_stage)
        if not valid:
            return {"success": False,
                    "error": reason,
                    "code": "INVALID_TRANSITION",
                    "current_stage": current,
                    "next_stage": next_stage}

        result = db.advance_session_stage(
            session_id=session_id,
            user_id=user_id,
            next_stage=next_stage,
            metadata=metadata,
        )

        if result["success"] and next_stage == "dispensing_completed":
            db.complete_session(session_id, user_id)

        log.info("Session %s advanced: %s → %s", session_id, current, next_stage)
        return {
            "success":       result["success"],
            "current_stage": next_stage,
            "from_stage":    current,
            "resume_page":   WorkflowEngine.get_resume_page(next_stage),
            "error":         result.get("error", ""),
        }

    @staticmethod
    def build_resume_payload(session: Dict, db) -> Dict[str, Any]:
        """
        Build the full payload to restore a session in the frontend.
        Includes scan, recommendation, and execution data.
        """
        sid = session["session_id"]
        uid = session["user_id"]

        scan = db.get_session_scan(sid)
        recs = db.get_session_recommendations(sid)
        exlogs = db.get_session_execution_logs(sid)

        return {
            "session_id":    sid,
            "user_id":       uid,
            "current_stage": session["current_stage"],
            "status":        session["status"],
            "resume_page":   WorkflowEngine.get_resume_page(
                session["current_stage"]),
            "created_at":    session.get("created_at"),
            "updated_at":    session.get("updated_at"),
            "scan_result":   scan,
            "recommendations": recs,
            "execution_logs":  exlogs,
            "stage_progress": {
                "current_index": STAGE_INDEX.get(
                    session["current_stage"], 0),
                "total_stages":  len(STAGES),
                "stages":        STAGES,
                "completed": [
                    s for s in STAGES
                    if STAGE_INDEX.get(s, 999) <
                    STAGE_INDEX.get(session["current_stage"], 0)
                ],
            }
        }
