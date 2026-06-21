import re
import os

with open('backend/main1.py', 'r', encoding='utf-8') as f:
    content = f.read()

# ARCH-01: __version__ constant
if '__version__ = "4.2.0"' not in content:
    content = re.sub(
        r'(import os.*?)(?=\n\n|\nclass |\ndef )',
        r'\1\n\n__version__ = "4.2.0"\n__author__  = "Field OS ∞ Team"\n__compliance__ = "CIBRC-2024-2025 | Tamil Nadu Agriculture Dept."\n',
        content, count=1, flags=re.DOTALL
    )

# BUG-01: ChemicalRecommendationEngine._audit()
audit_replacement = """    def _audit(self, crop, disease, severity, recommendations, farmer_id, location):
        if not self.audit_logger:
            return
        try:
            self.audit_logger.log_event(AuditTrailEntry(
                event_id=str(uuid.uuid4()),
                event_type=AuditEventType.CHEMICAL_RECOMMENDED,
                timestamp=datetime.now(),
                farmer_id=farmer_id or "system",
                device_id=platform.node(),
                location=None,
                details={
                    "crop": crop,
                    "disease": disease,
                    "severity": severity,
                    "top_chemical": recommendations[0]["chemical_name"] if recommendations else "none",
                    "count": len(recommendations),
                    "location": location,
                },
            ))
        except Exception as exc:
            log.warning("ChemicalEngine audit log failed: %s", exc)"""

content = re.sub(
    r'    def _audit\(self, crop, disease, severity, recommendations, farmer_id, location\):.*?log\.warning\("ChemicalEngine audit log failed: %s", exc\)',
    audit_replacement,
    content, flags=re.DOTALL
)

# BUG-02: scan_for_pests()
content = re.sub(
    r'(return result)(\n\s+except Exception as e:)',
    r'self.set_system_status(SystemStatus.READY)\n        \1\2',
    content
)
content = re.sub(
    r'(self\.set_system_status\(SystemStatus\.ERROR\)\n\s+return \{\"success\": False)',
    r'self.set_system_status(SystemStatus.READY)\n            \1',
    content
)

# BUG-03: SPRAY/EMERGENCY/REPORT ROUTES NEVER REGISTERED
# We fix indentation of api_ai_pipeline
lines = content.split('\n')
in_pipeline = False
for i, line in enumerate(lines):
    if line.startswith('def api_ai_pipeline():'):
        in_pipeline = True
        lines[i] = '        def api_ai_pipeline():'
        if lines[i-1].startswith('    @self.app.route("/api/pipeline"'):
            lines[i-1] = '        ' + lines[i-1].strip()
        elif lines[i-1].startswith('@self.app.route("/api/pipeline"'):
            lines[i-1] = '        ' + lines[i-1].strip()
        continue
    if in_pipeline:
        if line.startswith('        @self.app.route(') or line.startswith('    def _setup_sockets(self):'):
            in_pipeline = False
        else:
            if line.strip() and not line.startswith('        '):
                if line.startswith('    '):
                    lines[i] = '    ' + line
                else:
                    lines[i] = '        ' + line
content = '\n'.join(lines)


# BUG-04: Hardcoded Supabase key
if '_SUPABASE_URL = os.environ.get("SUPABASE_URL", "")' not in content:
    content = re.sub(
        r'(import os\n)',
        r'\1\n_SUPABASE_URL = os.environ.get("SUPABASE_URL", "")\n_SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")\n\ndef _get_supabase_client():\n    if not _SUPABASE_URL or not _SUPABASE_KEY:\n        raise RuntimeError("SUPABASE_URL and SUPABASE_KEY env vars required")\n    from supabase import create_client\n    return create_client(_SUPABASE_URL, _SUPABASE_KEY)\n',
        content, count=1
    )
content = re.sub(r'create_client\([^,]+,\s*[^)]+\)', '_get_supabase_client()', content)


# BUG-05: Insecure Password Hashing
hash_pw = """    @staticmethod
    def _hash_password(password: str) -> str:
        try:
            import bcrypt
            return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()
        except ImportError:
            import hashlib, os
            salt = hashlib.sha256(os.urandom(32)).hexdigest()[:16]
            h = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 260000)
            return salt + ":" + h.hex()

    @staticmethod
    def _verify_password(password: str, stored_hash: str) -> bool:
        try:
            import bcrypt
            return bcrypt.checkpw(password.encode(), stored_hash.encode())
        except ImportError:
            if ":" in stored_hash:
                salt, h = stored_hash.split(":", 1)
                test = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 260000)
                return test.hex() == h
            return False"""

content = re.sub(
    r'    @staticmethod\n    def _hash_password\(password: str\) -> str:\n.*?return hashlib\.sha256\(.*?\)\.hexdigest\(\)',
    hash_pw,
    content, flags=re.DOTALL
)
content = re.sub(
    r'if row\["password_hash"\] != self\._hash_password\(password\):',
    r'if not self._verify_password(password, row["password_hash"]):',
    content
)


# BUG-06: reset_emergency() bypasses state machine
reset_em = """    def reset_emergency(self) -> bool:
        with self._state_lock:
            if not self.emergency_stop_activated:
                return False
            self.emergency_stop_activated = False
        self.hardware.reset_emergency_stop()
        self.set_system_status(SystemStatus.READY)
        self.logger.info("Emergency stop reset")
        return True"""
content = re.sub(
    r'    def reset_emergency\(self\) -> bool:.*?return True',
    reset_em,
    content, flags=re.DOTALL
)


# FIX-07: SESSION TABLE NEVER POPULATED
if "INSERT OR REPLACE INTO sessions" not in content:
    content = re.sub(
        r'(new_token = secrets\.token_hex\(32\)\n\s+conn\.execute\(\n\s+"UPDATE users SET session_token=\? WHERE id=\?",\n\s+\(new_token, row\["id"\]\)\n\s+\))',
        r'\1\n                expiry = (datetime.utcnow() + timedelta(hours=24)).isoformat()\n                conn.execute("INSERT OR REPLACE INTO sessions (token, user_id, expires_at) VALUES (?,?,?)", (new_token, row["id"], expiry))',
        content
    )
    content = re.sub(
        r'(conn\.execute\("UPDATE users SET session_token=NULL WHERE session_token=\?", \(token,\)\))',
        r'\1\n                conn.execute("DELETE FROM sessions WHERE token=?", (token,))',
        content
    )


# FIX-08: RATE LIMITER BLIND BEHIND PROXY
if "def _client_ip(req)" not in content:
    client_ip_code = """    @staticmethod
    def _client_ip(req) -> str:
        forwarded = req.headers.get("X-Forwarded-For", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return req.headers.get("X-Real-IP", req.remote_addr or "unknown")"""
    
    content = re.sub(
        r'(class _BoundedRateLimiter:.*?)(def is_allowed)',
        r'\1' + client_ip_code + '\n\n    \2',
        content, flags=re.DOTALL
    )
    content = re.sub(
        r'ip = request\.remote_addr',
        r'ip = self._client_ip(request)',
        content
    )


# FIX-09: SCAN_FOR_PESTS CHEMICAL LOOKUPS ARE SERIAL
concurrent_lookups = """        from concurrent.futures import as_completed
        futures = {
            self.thread_pool.submit(
                self.chemical_engine.recommend_chemicals,
                crop_name=getattr(crop_info, "scientific_name", "unknown"),
                disease_name=d["pest_type"],
                severity=sev_map.get(d.get("severity_level","medium"), DiseaseSeverity.MEDIUM),
                farmer_id=fid,
            ): d for d in det["detections"]
        }
        recommendations = []
        for future, d in futures.items():
            try:
                recs = future.result(timeout=5)
            except Exception as e:
                self.logger.warning(f"recommend_chemicals failed: {e}")
                recs = {"recommendations": []}
            recommendations.append({
                "pest": d["pest_type"],
                "pest_name_tamil": d.get("pest_name_tamil", d["pest_type"]),
                "detection_confidence": d["confidence"],
                "recommendations": recs.get("recommendations", [])[:3],
            })"""

content = re.sub(
    r'recommendations = \[\]\n\s+for d in det\["detections"\]:.*?recommendations\.append\(.*?\}\)',
    concurrent_lookups,
    content, flags=re.DOTALL
)

# FIX-10: WIRE REAL INFERENCE INTO PestDetectionEngine
if "self._real_engine: Optional[ModelInferenceEngine] = None" not in content:
    real_engine_init = """        self._real_engine: Optional[ModelInferenceEngine] = None
        try:
            self._real_engine = ModelInferenceEngine(
                model_type=self.model_type, device="auto")
            log.info("PestDetectionEngine: real ModelInferenceEngine wired")
        except Exception as exc:
            log.warning("Real inference engine unavailable, using mock: %s", exc)"""
    content = re.sub(
        r'(self\._initialize_models\(\))',
        r'\1\n' + real_engine_init,
        content
    )
    
    run_model_fix = """    def _run_model(self, model: dict, image: np.ndarray) -> List[dict]:
        if self._real_engine:
            result = self._real_engine.analyze_frame(image)
            return result.get("detections", [])
        # True last-resort mock — logs a warning so it's never silent
        log.warning("MOCK inference active — no real model loaded")"""
    content = re.sub(
        r'    def _run_model\(self, model: dict, image: np\.ndarray\) -> List\[dict\]:',
        run_model_fix,
        content
    )

# FIX-11: MERGE DUPLICATE CACHE CLASSES
content = re.sub(r'class _LRUCache:', 'class _TTLLRUCache:', content)
# remove _TTLCache completely
content = re.sub(r'class _TTLCache.*?def __init__.*?def get.*?def set.*?def clear.*?(?=\nclass |\ndef )', '', content, flags=re.DOTALL)
content = re.sub(r'_TTLCache', '_TTLLRUCache', content)
content = re.sub(r'_LRUCache', '_TTLLRUCache', content)

# FIX-12: AUDIT SIGNATURE TRUNCATED
content = re.sub(
    r'self\.digital_signature = hashlib\.sha256\(raw\.encode\(\)\)\.hexdigest\(\)\[:32\]',
    r'self.digital_signature = hashlib.sha256(raw.encode()).hexdigest()',
    content
)

# FIX-13: HOME PAGE HTML INJECTION / XSS
if 'import html as _html' not in content:
    content = re.sub(r'(def _serve_home_page\(self\):)', r'import html as _html\n        \1', content)
    # The prompt says wrap every stats.get() call with _html.escape(str(...))
    # We can use regex to replace {stats.get(...)} with {_html.escape(str(stats.get(...)))}
    content = re.sub(r'\{(stats\.get\([^}]+\))\}', r'{_html.escape(str(\1))}', content)

# FIX-14: ADD REGULATION DATA VERSION CONSTANT
if 'DATA_VERSION: str = "CIBRC-2024-2025"' not in content:
    content = re.sub(
        r'(class TamilNaduAgriculturalRegulations2024:)',
        r'\1\n    DATA_VERSION: str = "CIBRC-2024-2025"\n    DATA_EFFECTIVE_DATE: str = "2024-04-01"\n    DATA_NEXT_REVIEW: str = "2025-03-31"',
        content
    )

# FIX-15: calibrate_nozzle blocks Flask thread
calibrate_async = """    def calibrate_nozzle_async(self, duration_sec: int, farmer_id: str, user_id: str) -> str:
        \"\"\"Submits calibration to hardware thread pool. Returns job_id.\"\"\"
        job_id = str(uuid.uuid4())
        if not hasattr(self, '_calibration_futures'):
            self._calibration_futures = {}
        from concurrent.futures import ThreadPoolExecutor
        self._calibration_futures[job_id] = \\
            ThreadPoolExecutor(max_workers=1).submit(
                self.calibrate_nozzle, duration_sec, farmer_id, user_id)
        return job_id"""
content = re.sub(
    r'(    def calibrate_nozzle\(self, duration_sec: int, farmer_id: str, user_id: str\):)',
    calibrate_async + '\n\n' + r'\1',
    content
)

# FIX-16: MAGIC TANK VOLUME CONSTANT
if '"tank_volume_ml": 15000' not in content:
    content = re.sub(
        r'("api_timeout":\s*30,?)',
        r'\1\n            "tank_volume_ml": 15000,',
        content
    )
    content = re.sub(
        r'(def __init__\(self, field_db=None, audit_logger=None\):\n.*?self\.logger = logging\.getLogger\("fieldos\.hw"\))',
        r'\1\n        self._tank_volume_ml = float(self.field_db.get_config().get("tank_volume_ml", 15000) if self.field_db else 15000)',
        content, flags=re.DOTALL
    )
    content = re.sub(
        r's\["tank_level_pct"\] = max\(\s*0,\s*s\["tank_level_pct"\] - drain / 1500 \* 100\)',
        r's["tank_level_pct"] = max(0, s["tank_level_pct"] - drain / self._tank_volume_ml * 100)',
        content
    )

# FIX-17: MISSING LANGUAGE TEMPLATES
content = re.sub(r'("tamil":\s*".*?",\n\s*"english":\s*".*?",\n\s*"hindi":\s*".*?")', r'\1,\n        "telugu": "",\n        "kannada": "",\n        "malayalam": ""', content)

# FIX-18: get_user_scans() RACE CONDITION
race_fix = """        with self._db() as conn:
            disease_rows = conn.execute("SELECT * FROM disease_scans WHERE user_id=? ORDER BY created_at DESC", (user_id,)).fetchall()
            ai_rows = conn.execute("SELECT * FROM ai_predictions WHERE user_id=? ORDER BY created_at DESC", (user_id,)).fetchall()"""
content = re.sub(
    r'        with self\._db\(\) as conn:\n\s+disease_rows = conn\.execute\(.*?\)\.fetchall\(\)\n\s+with self\._db\(\) as conn:\n\s+ai_rows = conn\.execute\(.*?\)\.fetchall\(\)',
    race_fix,
    content, flags=re.DOTALL
)

# PERF-01: INCREASE CONNECTION POOL + ADD SEMAPHORE GUARD
content = re.sub(r'self\._pool_max = 5', r'self._pool_max = 15\n        import threading\n        self._pool_sem = threading.Semaphore(15)', content)
content = re.sub(
    r'(def _get_connection\(self\):)',
    r'\1\n        self._pool_sem.acquire()',
    content
)
content = re.sub(
    r'(def _return_connection\(self, conn\):)',
    r'\1\n        self._pool_sem.release()',
    content
)

# PERF-02: COMPACT JSON IN AUDIT CHAIN
content = re.sub(
    r'json\.dump\(self\.chain, f, indent=2, default=str\)',
    r'json.dump(self.chain, f, separators=(",",":"), default=str)',
    content
)

# PERF-03: INCREMENTAL CHAIN VALIDATION
content = re.sub(r'(self\.chain: List\[dict\] = \[\])', r'\1\n        self._last_valid_hash: str = ""', content)
content = re.sub(
    r'(def _validate_chain\(self\) -> bool:.*?for i in range\(1, len\(self\.chain\)\):)',
    r'def _validate_chain(self) -> bool:\n        for i in range(1, len(self.chain)):\n            if self._last_valid_hash == self.chain[i].get("previous_hash"):\n                continue',
    content, flags=re.DOTALL
)

# PERF-04: REDUCE EMERGENCY STOP POLLING FREQUENCY
content = re.sub(r'check_interval=0\.05', r'check_interval=0.1', content)

# PERF-05: ADD MODEL SINGLETON MAX AGE EVICTION
singleton_code = """class _ModelSingleton:
    _models: Dict[str, Tuple[Any, float]] = {}
    _lock = threading.Lock()
    
    @classmethod
    def get(cls, key: str, max_age_hours=24) -> Optional[Any]:
        with cls._lock:
            if key in cls._models:
                model, ts = cls._models[key]
                if time.time() - ts <= max_age_hours * 3600:
                    return model
                del cls._models[key]
            return None

    @classmethod
    def set(cls, key: str, model: Any):
        with cls._lock:
            cls._models[key] = (model, time.time())"""
content = re.sub(
    r'class _ModelSingleton:.*?def set\(cls, key: str, model: Any\):\n.*?cls\._models\[key\] = model',
    singleton_code,
    content, flags=re.DOTALL
)

content = re.sub(
    r'(class ModelInferenceEngine:.*?)',
    r'\1\n    def reload_models(self):\n        self._load_models()\n',
    content, count=1, flags=re.DOTALL
)


# ARCH-02: CONFIG SCHEMA VALIDATION
config_schema = """    def _validate_config(self, cfg: dict) -> dict:
        schema = {
            "max_workers":           (int,   1,  32,    4),
            "auto_backup_hours":     (float, 1,  168,   24.0),
            "max_spray_area_per_day":(float, 0,  1000,  10.0),
            "api_timeout":           (int,   5,  300,   30),
            "tank_volume_ml":        (float, 1000, 50000, 15000.0),
            "safety_failure_threshold": (int, 1, 20,    5),
            "sensor_poll_interval":  (float, 0.1, 60,   1.0),
        }
        for key, (typ, mn, mx, default) in schema.items():
            val = cfg.get(key, default)
            try:
                val = typ(val)
                if not (mn <= val <= mx):
                    raise ValueError(f"{val} not in [{mn},{mx}]")
                cfg[key] = val
            except (ValueError, TypeError) as exc:
                self.logger.warning("Config key '%s' invalid (%s) — using default %s",
                                    key, exc, default)
                cfg[key] = default
        return cfg"""
if 'def _validate_config' not in content:
    content = re.sub(
        r'(    def _load_config\(self\):)',
        config_schema + '\n\n' + r'\1',
        content
    )
    content = re.sub(
        r'(cfg = json\.load\(f\)\n.*?)(self\.config = cfg)',
        r'\1cfg = self._validate_config(cfg)\n        \2',
        content, flags=re.DOTALL
    )

# ARCH-03: ADD CONTENT-SECURITY-POLICY HEADER
csp_code = """        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline';"
            "img-src 'self' data:; connect-src 'self'"
        )
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=()" """
content = re.sub(
    r'(def _after\(self, response\):)',
    r'\1\n' + csp_code,
    content
)

# ARCH-04: ADD /api/system/ai_health ENDPOINT
if 'pest_stats  = self.field_os.pest_engine.get_performance_stats()' not in content:
    health_code = """        @self.app.route("/api/system/ai_health", methods=["GET"])
        def ai_health():
            try:
                pest_stats  = self.field_os.pest_engine.get_performance_stats()
                chem_cache  = len(self.field_os.chemical_engine._cache._store)
                fb_stats    = feedback_stats() if 'feedback_stats' in globals() else {}
                hw          = self.field_os.hardware.get_hardware_status()
                return jsonify({
                    "success":            True,
                    "timestamp":          datetime.now().isoformat(),
                    "pest_detection":     pest_stats,
                    "chemical_cache_size":chem_cache,
                    "feedback_stats":     fb_stats,
                    "hardware_safe":      hw.get("safe_to_spray", False),
                    "system_status":      self.field_os.system_status.name,
                    "version":            __version__,
                })
            except Exception as exc:
                return jsonify({"success": False, "error": str(exc)}), 500"""
    content = re.sub(
        r'        @self\.app\.route\("/api/system/ai_health", methods=\["GET"\]\)\n        def ai_health\(\):.*?return jsonify\(\{"success": False, "error": str\(e\)\}\), 500',
        health_code,
        content, flags=re.DOTALL
    )

# ARCH-05: ADD AI PREDICTION QUERY ENDPOINT
ai_query = """    def get_ai_predictions(self, user_id: str, limit: int = 50) -> list:
        try:
            with self._db() as conn:
                rows = conn.execute(
                    "SELECT * FROM ai_predictions WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
                    (user_id, limit)
                ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                if d.get("top3_pests"):
                    try: d["top3_pests"] = json.loads(d["top3_pests"])
                    except: d["top3_pests"] = []
                result.append(d)
            return result
        except Exception as exc:
            self.logger.error("get_ai_predictions: %s", exc)
            return []"""
if 'def get_ai_predictions' not in content:
    content = re.sub(
        r'(class FieldDatabase:.*?)',
        r'\1\n' + ai_query + '\n',
        content, count=1, flags=re.DOTALL
    )

with open('backend/main1.py', 'w', encoding='utf-8') as f:
    f.write(content)
