"""
FieldOS Phase 2 Patcher
Applies all remaining gaps in one pass:
  1. /api/feedback route (C1)
  2. Unify scan table writes (C4) — save_scan_result now writes to disease_scans  
  3. Wildcard CORS removal (H1) — already in prev diff, re-apply
  4. Flask serves /frontend static (already applied)
  5. /api/config route (already applied)
  6. Waitress (already applied)
  7. Frontend /api/config retry loop (already applied)
  8. Persistent FLASK_SECRET_KEY (already applied)
"""

import re, sys

SRC = 'backend/main1.py'

with open(SRC, encoding='utf-8') as f:
    code = f.read()

original = code  # keep a backup

# ─────────────────────────────────────────────────────────────────────────────
# PATCH 1 — Re-apply Phase 1 approved changes that were reverted
# ─────────────────────────────────────────────────────────────────────────────

# 1a: Flask static serving
code = code.replace(
    "self.app        = Flask(__name__)",
    "self.app        = Flask(__name__, static_folder='../frontend', static_url_path='')"
)
print("[P1a] Flask static_folder patched:", "static_folder='../frontend'" in code)

# 1b: Persistent secret key
old_secret = '''        self.app.config["SECRET_KEY"]         = _secrets.token_hex(32)'''
new_secret = '''        flask_secret = os.environ.get("FLASK_SECRET_KEY")
        if not flask_secret:
            flask_secret = _secrets.token_hex(32)
            try:
                env_path = os.path.join(os.path.dirname(__file__), "..", ".env")
                if os.path.exists(env_path):
                    with open(env_path, "a", encoding="utf-8") as ef:
                        ef.write(f"\\nFLASK_SECRET_KEY={flask_secret}\\n")
                os.environ["FLASK_SECRET_KEY"] = flask_secret
            except Exception as ke:
                self.field_os.logger.warning(f"[STARTUP] Could not write FLASK_SECRET_KEY: {ke}")
        self.app.config["SECRET_KEY"] = flask_secret'''
code = code.replace(old_secret, new_secret)
print("[P1b] SECRET_KEY patched:", "os.environ.get(\"FLASK_SECRET_KEY\")" in code)

# 1c: Remove wildcard CORS override
old_cors_block = '''            # CORS
            response.headers["Access-Control-Allow-Origin"]  = "*"
            response.headers["Access-Control-Allow-Methods"] = \\
                "GET, POST, PUT, DELETE, OPTIONS"
            response.headers["Access-Control-Allow-Headers"] = \\
                "Content-Type, Authorization, X-Requested-With, Accept, apikey, X-Session-Token, x-session-token"
            # Security'''
new_cors_block = '''            # Security (Wildcard CORS override removed — Flask-CORS handles this)'''
code = code.replace(old_cors_block, new_cors_block)
print("[P1c] Wildcard CORS removed:", "Access-Control-Allow-Origin" not in code.split("CORS")[1][:2000])

# 1d: Add /api/config to PUBLIC_ROUTES
code = code.replace(
    "'/api/pipeline', '/api/feedback']  # AI routes",
    "'/api/pipeline', '/api/feedback', '/api/config']  # AI routes"
)
print("[P1d] /api/config in PUBLIC_ROUTES:", "'/api/config']" in code)

# 1e: Replace home route to serve from frontend folder
old_home = '''        @self.app.route("/")
        def home():
            return self._serve_home_page()'''
new_home = '''        @self.app.route("/")
        def home():
            from flask import send_from_directory
            return send_from_directory('../frontend', 'index.html')

        @self.app.route("/api/config", methods=["GET"])
        def api_config():
            return jsonify({
                "supabase_url": os.environ.get("SUPABASE_URL", ""),
                "supabase_anon_key": os.environ.get("SUPABASE_ANON_KEY", ""),
            }), 200'''
code = code.replace(old_home, new_home)
print("[P1e] Home route + /api/config added:", "send_from_directory('../frontend'" in code)

# 1f: Waitress server
old_run = '''            self.app.run(host=host, port=port, debug=debug,
                         use_reloader=False, threaded=True)'''
new_run = '''            import platform
            if platform.system() == "Windows" and not debug:
                self.field_os.logger.info("Serving via Waitress...")
                from waitress import serve
                serve(self.app, host=host, port=port, threads=8)
            else:
                self.app.run(host=host, port=port, debug=debug,
                             use_reloader=False, threaded=True)'''
code = code.replace(old_run, new_run)
print("[P1f] Waitress patched:", "from waitress import serve" in code)

# ─────────────────────────────────────────────────────────────────────────────
# PATCH 2 — add /api/feedback route (C1 fix)
# ─────────────────────────────────────────────────────────────────────────────

FEEDBACK_ROUTE = '''
        # ── Farmer Feedback (C1 Fix) ──────────────────────────────────────────

        @self.app.route("/api/feedback", methods=["POST", "OPTIONS"])
        def api_feedback():
            if request.method == "OPTIONS":
                return jsonify({"status": "ok"}), 200
            data = request.get_json(silent=True) or {}
            if not data.get("user_id"):
                return jsonify({
                    "status": "error", "message": "user_id required"
                }), 400

            # Save to local SQLite ai_feedback table
            result = self.field_os.database.save_ai_feedback(data)

            # Best-effort store in feedback_loop module (triggers auto-retraining)
            try:
                if feedback_stats is not None:
                    from feedback_loop import create_feedback, store_feedback  # type: ignore
                    fb_obj = create_feedback(
                        user_id=data.get("user_id", "anonymous"),
                        prediction_id=data.get("prediction_id", ""),
                        pesticide_used=data.get("pesticide_used", ""),
                        effectiveness_score=float(data.get("effectiveness_score", 0.0)),
                        farmer_rating=int(data.get("farmer_rating", 3)),
                        roi_actual=float(data.get("roi_actual", 0.0)),
                        yield_before=float(data.get("yield_before", 0.0)),
                        yield_after=float(data.get("yield_after", 0.0)),
                        comments=data.get("comments", ""),
                    )
                    store_feedback(fb_obj)
            except Exception as fb_exc:
                self.field_os.logger.warning(
                    "feedback_loop store failed (non-critical): %s", fb_exc
                )

            return (
                jsonify(result),
                201 if result.get("success") else 500,
            )

'''

# Insert before "# ── Spray workflow" 
spray_anchor = "        # ── Spray workflow ────────────────────────────────────────────────"
code = code.replace(spray_anchor, FEEDBACK_ROUTE + spray_anchor, 1)
print("[P2] /api/feedback route added:", "/api/feedback" in code)

# ─────────────────────────────────────────────────────────────────────────────
# PATCH 3 — fix save_scan_result to dual-write to disease_scans (C4 fix)
# ─────────────────────────────────────────────────────────────────────────────

# Replace the broken save_scan_result method with a clean implementation
old_scan_result = '''    def save_scan_result(self, user_id, data):
        """
        Dual-write: SQLite always runs first (source of truth).
        Supabase is best-effort — failure is logged logic for Cloud sync.
        """
        scan_id = str(uuid.uuid4())
        now     = datetime.now().isoformat()

        # ── PRIMARY: SQLite ──────────────────────────────────────────────────────
        try:
            with self._db() as conn:
                conn.execute("""
                    INSERT INTO scans
                        (id, user_id, field_name, location, area_acres, crop_type,
                         disease_name, severity, confidence, all_diseases, model_info,
                         preliminary_assessment_id, scanned_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    scan_id, user_id,
                    data.get('field_name', ''),
                    data.get('location', ''),
                    data.get('area_acres') or 0.0,
                    data.get('crop_type', ''),
                    data.get('disease_name', 'Unknown'),
                    data.get('severity', 'Low'),
                    data.get('confidence', 0),
                    json.dumps(data.get('all_diseases', []), ensure_ascii=False),
                    json.dumps(data.get('model_info', {}), ensure_ascii=False),
                    data.get('preliminary_assessment_id'),
                    now
                ))
            log.info(f"[DB] Scan {scan_id} saved locally")
        except Exception as e:
            log.error(f"[DB] Local save failed: {e}")
            raise RuntimeError(f"Database error: {e}")

        # ── SECONDARY: Supabase (non-fatal) ──────────────────────────────────────
        def _sync_to_supabase():'''

new_scan_result = '''    def save_scan_result(self, user_id, data):
        """
        Dual-write: SQLite (disease_scans) first, then Supabase best-effort.
        C4 Fix: writes to disease_scans (canonical table) so history is unified.
        """
        scan_id = str(uuid.uuid4())
        now     = datetime.now().isoformat()

        # ── PRIMARY: SQLite ──────────────────────────────────────────────────────
        try:
            with self._db() as conn:
                # Write to disease_scans — the canonical table read by get_user_scans
                conn.execute("""
                    INSERT INTO disease_scans
                        (id, user_id, field_name, location, area_acres, crop_type,
                         disease_name, severity, confidence, all_diseases,
                         preliminary_assessment_id, scanned_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    scan_id, user_id,
                    data.get('field_name', ''),
                    data.get('location', ''),
                    data.get('area_acres') or 0.0,
                    data.get('crop_type', ''),
                    data.get('disease_name', 'Unknown'),
                    data.get('severity', 'Low'),
                    data.get('confidence', 0),
                    json.dumps(data.get('all_diseases', []), ensure_ascii=False),
                    data.get('preliminary_assessment_id'),
                    now
                ))
            log.info(f"[DB] Scan {scan_id} saved to disease_scans")
        except Exception as e:
            log.error(f"[DB] Local save failed: {e}")
            raise RuntimeError(f"Database error: {e}")

        # ── SECONDARY: Supabase (non-fatal) ──────────────────────────────────────
        def _sync_to_supabase():'''

if old_scan_result in code:
    code = code.replace(old_scan_result, new_scan_result, 1)
    print("[P3] save_scan_result patched to write to disease_scans: OK")
else:
    print("[P3] WARN: Could not find save_scan_result anchor — skipping")

# ─────────────────────────────────────────────────────────────────────────────
# PATCH 4 — fix audit verification read_entries
# ─────────────────────────────────────────────────────────────────────────────

READ_ENTRIES = '''
    def read_entries(self, limit: int = 1000) -> List[AuditTrailEntry]:
        """Read recent audit trail entries. Used by AuditChainVerifier."""
        all_events: List[AuditTrailEntry] = []

        def _collect(chain_dict: Dict):
            for block in chain_dict.get("blocks", []):
                try:
                    all_events.append(self._block_to_entry(block))
                except Exception:
                    pass

        _collect(self.chain)
        for af in (list(self.archived_dir.glob("*.json"))
                   + list(self.archived_dir.glob("*.json.gz"))):
            try:
                if af.suffix == ".gz":
                    with gzip.open(af, "rt", encoding="utf-8") as f:
                        _collect(json.load(f))
                else:
                    with open(af, "r") as f:
                        _collect(json.load(f))
            except Exception:
                pass

        all_events.sort(key=lambda e: e.timestamp, reverse=True)
        return all_events[:limit]

'''

# Insert after verify_integrity closes (before export_for_compliance)
export_anchor = "    def export_for_compliance("
if READ_ENTRIES.strip()[:40] not in code:
    code = code.replace(export_anchor, READ_ENTRIES + "    " + export_anchor[4:], 1)
    print("[P4] read_entries method added: OK")
else:
    print("[P4] read_entries already exists: SKIP")

# ─────────────────────────────────────────────────────────────────────────────
# WRITE RESULT
# ─────────────────────────────────────────────────────────────────────────────

if code == original:
    print("\n❌ ERROR: No changes applied. Check patch anchors above.")
    sys.exit(1)

with open(SRC, 'w', encoding='utf-8') as f:
    f.write(code)

print("\n✅ All patches written to backend/main1.py")
