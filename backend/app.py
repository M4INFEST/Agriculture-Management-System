"""
FIELD OS - Flask Backend (app.py)
Real pipeline: ESP32-CAM -> OpenCV -> YOLOv8 -> SQLite -> UI

SETUP:
  pip install flask flask-cors flask-sock requests opencv-python numpy ultralytics

RUN:
  python app.py

SET YOUR ESP32 IP:
  export ESP32_IP=192.168.1.100  (or edit ESP32_IP below)
"""

# =============================================================
# SECTION 1 - IMPORTS
# =============================================================
import os, time, json, sqlite3, threading, logging
from datetime import datetime
from typing import Optional, Generator

import cv2
import numpy as np
import requests
from flask import Flask, request, jsonify, Response, stream_with_context
from flask_cors import CORS
from flask_sock import Sock

# =============================================================
# SECTION 2 - CONFIG & DEFAULT VALUES
# =============================================================

# ESP32 Network
ESP32_IP            = os.getenv("ESP32_IP",     "192.168.1.100")
ESP32_STREAM_URL    = f"http://{ESP32_IP}/stream"        # MJPEG
ESP32_SENSORS_URL   = f"http://{ESP32_IP}/sensors"       # JSON
ESP32_VALVE_URL     = f"http://{ESP32_IP}/valve"         # POST {duty: 0-100}
ESP32_EMERGENCY_URL = f"http://{ESP32_IP}/emergency"     # POST
ESP32_TIMEOUT       = float(os.getenv("ESP32_TIMEOUT", "2.0"))

# YOLO
YOLO_MODEL_PATH     = os.getenv("YOLO_MODEL",  "models/plant_yolov8n.pt")
YOLO_CONF_THRESHOLD = float(os.getenv("YOLO_CONF", "0.45"))
YOLO_IMG_SIZE       = 640

# Database
DB_PATH = os.getenv("DB_PATH", "fieldos.db")

# Default sensor values (used when ESP32 is unreachable)
# sensor_ok: False is returned so the UI shows the DEFAULT badge
SENSOR_DEFAULTS = {
    "distance_cm":  0.0,    # HC-SR04 ultrasonic
    "flow_lpm":     0.0,    # YF-S201 flow meter
    "weight_kg":    0.0,    # HX711 load cell
    "temp_c":       25.0,   # DS18B20 (ambient fallback, not zero)
    "pressure_bar": 0.0,    # BMP280 (if fitted)
    "sensor_ok":    False,
    "source":       "default",
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("fieldos")

# =============================================================
# SECTION 3 - FLASK APP INIT
# =============================================================
app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}})
sock = Sock(app)

_emergency_active = False
_detection_clients: set = set()
_sensor_clients:    set = set()
_clients_lock = threading.Lock()

# =============================================================
# SECTION 4 - YOLO MODEL
# =============================================================
_yolo_model = None
_yolo_lock  = threading.Lock()

def get_yolo():
    """Lazy-load YOLOv8 model. Returns None if unavailable."""
    global _yolo_model
    if _yolo_model is not None:
        return _yolo_model
    with _yolo_lock:
        if _yolo_model is not None:
            return _yolo_model
        try:
            from ultralytics import YOLO
            path = YOLO_MODEL_PATH if os.path.exists(YOLO_MODEL_PATH) else "yolov8n.pt"
            _yolo_model = YOLO(path)
            log.info(f"YOLOv8 loaded: {path}")
        except Exception as e:
            log.error(f"YOLOv8 load failed: {e}")
    return _yolo_model


def run_yolo(frame: np.ndarray) -> list:
    """Run YOLOv8 on BGR frame. Returns list of detection dicts."""
    model = get_yolo()
    if model is None or frame is None:
        return []
    try:
        results = model.predict(frame, imgsz=YOLO_IMG_SIZE, conf=YOLO_CONF_THRESHOLD, verbose=False)
        detections = []
        for r in results:
            for box in r.boxes:
                x1, y1, x2, y2 = map(float, box.xyxy[0])
                detections.append({
                    "class":      model.names[int(box.cls[0])],
                    "confidence": round(float(box.conf[0]), 4),
                    "bbox_xyxy":  [round(x1), round(y1), round(x2), round(y2)],
                    "width_px":   round(x2 - x1),
                })
        return detections
    except Exception as e:
        log.warning(f"YOLO inference error: {e}")
        return []


def px_to_cm(width_px: float, distance_cm: float, focal_px: float = 500) -> float:
    """Convert pixel width to real-world cm using pinhole camera model."""
    if focal_px <= 0 or distance_cm <= 0:
        return 0.0
    return round((width_px * distance_cm) / focal_px, 1)


def compute_speed_ms(dist_now: float, dist_prev: float, elapsed_s: float) -> float:
    """Derive walking speed from HC-SR04 distance delta. Returns m/s."""
    if elapsed_s <= 0:
        return 0.0
    return round(min(abs(dist_now - dist_prev) / 100.0 / elapsed_s, 3.0), 3)


# =============================================================
# SECTION 5 - DATABASE
# =============================================================
def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS calibration_sessions (
            id                   INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id              TEXT NOT NULL DEFAULT 'default',
            session_id           TEXT,
            timestamp            TEXT NOT NULL,
            session_duration_s   REAL,
            frame_count          INTEGER,
            plant_spacing_avg_cm REAL,
            plant_width_avg_cm   REAL,
            walking_speed_avg_ms REAL,
            detection_confidence REAL,
            plants_detected      INTEGER,
            empty_spaces         INTEGER,
            sensor_source        TEXT,
            raw_json             TEXT
        );

        CREATE TABLE IF NOT EXISTS dispensing_events (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id          TEXT NOT NULL DEFAULT 'default',
            timestamp        TEXT NOT NULL,
            action           TEXT,
            flow_rate        REAL,
            pressure         REAL,
            delay_s          REAL,
            chemical         TEXT,
            volume_ml        REAL,
            plants_covered   INTEGER,
            tank_level       REAL,
            pwm_duty         INTEGER,
            duration_s       REAL,
            sensor_ok        INTEGER DEFAULT 0
        );
    """)
    conn.commit()
    conn.close()
    log.info("Database ready")

# =============================================================
# SECTION 6 - ESP32 INTERFACE
# =============================================================
def fetch_sensors() -> dict:
    """
    GET ESP32 /sensors. Returns real data or SENSOR_DEFAULTS.
    Always sets sensor_ok to indicate data source.
    """
    try:
        r = requests.get(ESP32_SENSORS_URL, timeout=ESP32_TIMEOUT)
        r.raise_for_status()
        data = r.json()
        data["sensor_ok"] = True
        data["source"]    = "esp32"
        for k, v in SENSOR_DEFAULTS.items():
            if k not in data:
                data[k] = v
        return data
    except Exception as e:
        log.warning(f"ESP32 sensors unreachable: {e} — using defaults")
        return dict(SENSOR_DEFAULTS)


def set_valve_pwm(duty: int) -> bool:
    """POST valve PWM duty (0-100) to ESP32. Returns success bool."""
    try:
        r = requests.post(ESP32_VALVE_URL, json={"duty": int(duty)}, timeout=ESP32_TIMEOUT)
        r.raise_for_status()
        log.info(f"Valve PWM: {duty}%")
        return True
    except Exception as e:
        log.error(f"Valve command failed: {e}")
        return False


def trigger_esp32_emergency() -> bool:
    """Immediately close all valves via ESP32 /emergency."""
    try:
        r = requests.post(ESP32_EMERGENCY_URL, timeout=ESP32_TIMEOUT)
        r.raise_for_status()
        log.critical("Emergency stop confirmed by ESP32")
        return True
    except Exception as e:
        log.critical(f"Emergency FAILED to reach ESP32: {e}")
        return False


def fetch_mjpeg_frame() -> Optional[np.ndarray]:
    """Pull one JPEG frame from ESP32 MJPEG stream. Returns BGR ndarray or None."""
    try:
        r   = requests.get(ESP32_STREAM_URL, stream=True, timeout=ESP32_TIMEOUT)
        buf = b""
        for chunk in r.iter_content(chunk_size=8192):
            buf += chunk
            s = buf.find(b'\xff\xd8')
            e = buf.find(b'\xff\xd9')
            if s != -1 and e > s:
                arr   = np.frombuffer(buf[s:e+2], dtype=np.uint8)
                frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                return frame
            if len(buf) > 500_000:
                break
        return None
    except Exception as e:
        log.warning(f"MJPEG frame fetch failed: {e}")
        return None

# =============================================================
# SECTION 7 - BACKGROUND DETECTION LOOP (dry run)
# =============================================================
_detection_running  = False
_prev_dist_cm       = 0.0
_prev_dist_time     = time.time()

def _detection_loop():
    global _prev_dist_cm, _prev_dist_time
    log.info("Detection loop started")
    while _detection_running:
        t0 = time.time()

        frame   = fetch_mjpeg_frame()
        sensors = fetch_sensors()

        now_dist  = sensors.get("distance_cm", 0.0)
        elapsed   = time.time() - _prev_dist_time
        speed_ms  = compute_speed_ms(now_dist, _prev_dist_cm, elapsed)
        _prev_dist_cm   = now_dist
        _prev_dist_time = time.time()

        detections = []
        if frame is not None:
            for d in run_yolo(frame):
                d["distance_cm"] = sensors.get("distance_cm", 0.0)
                d["width_cm"]    = px_to_cm(d["width_px"], d["distance_cm"])
                detections.append(d)

        h, w   = (frame.shape[:2] if frame is not None else (480, 640))
        payload = json.dumps({
            "type":         "detection",
            "sensor_ok":    sensors.get("sensor_ok", False),
            "source":       sensors.get("source", "default"),
            "timestamp":    time.time(),
            "detections":   detections,
            "empty":        len(detections) == 0,
            "speed_ms":     speed_ms,
            "frame_width":  w,
            "frame_height": h,
            "sensors": {
                "distance_cm": sensors.get("distance_cm", SENSOR_DEFAULTS["distance_cm"]),
                "flow_lpm":    sensors.get("flow_lpm",    SENSOR_DEFAULTS["flow_lpm"]),
                "weight_kg":   sensors.get("weight_kg",   SENSOR_DEFAULTS["weight_kg"]),
                "temp_c":      sensors.get("temp_c",      SENSOR_DEFAULTS["temp_c"]),
            },
        })

        with _clients_lock:
            dead = set()
            for client in _detection_clients:
                try:
                    client.send(payload)
                except Exception:
                    dead.add(client)
            _detection_clients -= dead

        time.sleep(max(0.0, 0.1 - (time.time() - t0)))   # target 10 fps
    log.info("Detection loop stopped")


def start_detection_loop():
    global _detection_running
    if not _detection_running:
        _detection_running = True
        threading.Thread(target=_detection_loop, daemon=True).start()

def stop_detection_loop():
    global _detection_running
    _detection_running = False

# =============================================================
# SECTION 8 - BACKGROUND SENSOR BROADCAST LOOP (dispensing)
# =============================================================
_sensor_bcast_running = False

def _sensor_broadcast_loop():
    log.info("Sensor broadcast loop started")
    while _sensor_bcast_running:
        data    = fetch_sensors()
        payload = json.dumps({
            "type":         "sensors",
            "sensor_ok":    data.get("sensor_ok", False),
            "flow_lpm":     data.get("flow_lpm",     SENSOR_DEFAULTS["flow_lpm"]),
            "pressure_bar": data.get("pressure_bar", SENSOR_DEFAULTS["pressure_bar"]),
            "weight_kg":    data.get("weight_kg",    SENSOR_DEFAULTS["weight_kg"]),
            "temp_c":       data.get("temp_c",       SENSOR_DEFAULTS["temp_c"]),
            "distance_cm":  data.get("distance_cm",  SENSOR_DEFAULTS["distance_cm"]),
            "timestamp":    time.time(),
        })
        with _clients_lock:
            dead = set()
            for client in _sensor_clients:
                try:
                    client.send(payload)
                except Exception:
                    dead.add(client)
            _sensor_clients -= dead
        time.sleep(0.5)   # 2 Hz poll
    log.info("Sensor broadcast loop stopped")

# =============================================================
# SECTION 9 - REST ROUTES
# =============================================================

@app.get("/api/health")
def api_health():
    esp32_ok = False
    try:
        esp32_ok = requests.get(ESP32_SENSORS_URL, timeout=1.5).ok
    except Exception:
        pass
    return jsonify({
        "status":           "ok",
        "esp32_reachable":  esp32_ok,
        "esp32_ip":         ESP32_IP,
        "yolo_loaded":      get_yolo() is not None,
        "emergency_active": _emergency_active,
        "timestamp":        datetime.utcnow().isoformat() + "Z",
    })


@app.get("/api/stream/mjpeg")
def api_mjpeg_proxy():
    """Proxy ESP32 MJPEG to browser (avoids CORS)."""
    def generate():
        try:
            r = requests.get(ESP32_STREAM_URL, stream=True, timeout=10)
            for chunk in r.iter_content(chunk_size=4096):
                yield chunk
        except Exception as e:
            log.error(f"MJPEG proxy: {e}")
    return Response(
        stream_with_context(generate()),
        mimetype="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-cache", "Access-Control-Allow-Origin": "*"},
    )


@app.get("/api/sensors")
def api_sensors():
    return jsonify(fetch_sensors())


@app.post("/api/calibration/save")
def api_calibration_save():
    body = request.get_json(silent=True) or {}
    uid  = body.get("user_id", "default")
    cal  = body.get("calibration_data", {})
    if not cal:
        return jsonify({"success": False, "error": "No calibration_data"}), 400
    try:
        conn = get_db()
        cur  = conn.execute("""
            INSERT INTO calibration_sessions
              (user_id, session_id, timestamp, session_duration_s, frame_count,
               plant_spacing_avg_cm, plant_width_avg_cm, walking_speed_avg_ms,
               detection_confidence, plants_detected, empty_spaces,
               sensor_source, raw_json)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            uid,
            cal.get("session_id"),
            cal.get("timestamp", datetime.utcnow().isoformat()),
            cal.get("session_duration_s"),
            cal.get("frame_count"),
            cal.get("plant_spacing_avg_cm"),
            cal.get("plant_width_avg_cm"),
            cal.get("walking_speed_avg_ms"),
            cal.get("detection_confidence"),
            cal.get("plants_detected"),
            cal.get("empty_spaces"),
            cal.get("sensor_source", "unknown"),
            json.dumps(cal),
        ))
        conn.commit()
        row_id = cur.lastrowid
        conn.close()
        return jsonify({"success": True, "id": row_id})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.get("/api/calibration/latest")
def api_calibration_latest():
    uid = request.args.get("user_id", "default")
    try:
        conn = get_db()
        row  = conn.execute(
            "SELECT * FROM calibration_sessions WHERE user_id=? ORDER BY id DESC LIMIT 1",
            (uid,)
        ).fetchone()
        conn.close()
        if row:
            data = dict(row)
            if data.get("raw_json"):
                try:
                    data.update(json.loads(data["raw_json"]))
                except Exception:
                    pass
            return jsonify({"success": True, "data": data})
        return jsonify({"success": False, "error": "No calibration found"})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.post("/api/dispensing/start")
def api_dispensing_start():
    global _emergency_active, _sensor_bcast_running
    if _emergency_active:
        return jsonify({"success": False, "error": "Emergency active — reset first"}), 403

    body     = request.get_json(silent=True) or {}
    pwm_duty = int(body.get("pwm_duty", 50))
    esp32_ok = set_valve_pwm(pwm_duty)

    if not _sensor_bcast_running:
        _sensor_bcast_running = True
        threading.Thread(target=_sensor_broadcast_loop, daemon=True).start()

    try:
        conn = get_db()
        conn.execute("""
            INSERT INTO dispensing_events
              (user_id, timestamp, action, flow_rate, pressure, delay_s,
               chemical, tank_level, pwm_duty, sensor_ok)
            VALUES (?,?,?,?,?,?,?,?,?,?)
        """, (
            body.get("user_id", "default"),
            datetime.utcnow().isoformat(), "start",
            body.get("flow_rate"), body.get("pressure"), body.get("delay_s"),
            body.get("chemical", "neem_oil"), body.get("tank_level"),
            pwm_duty, 1 if esp32_ok else 0,
        ))
        conn.commit()
        conn.close()
    except Exception as e:
        log.warning(f"Dispensing log error: {e}")

    return jsonify({"success": True, "pwm_duty": pwm_duty, "esp32_ok": esp32_ok})


@app.post("/api/dispensing/pause")
def api_dispensing_pause():
    set_valve_pwm(0)
    return jsonify({"success": True})


@app.post("/api/dispensing/resume")
def api_dispensing_resume():
    body = request.get_json(silent=True) or {}
    duty = int(body.get("pwm_duty", 50))
    set_valve_pwm(duty)
    return jsonify({"success": True, "pwm_duty": duty})


@app.post("/api/dispensing/stop")
def api_dispensing_stop():
    global _sensor_bcast_running
    body = request.get_json(silent=True) or {}
    set_valve_pwm(0)
    _sensor_bcast_running = False
    try:
        conn = get_db()
        conn.execute("""
            INSERT INTO dispensing_events
              (user_id, timestamp, action, flow_rate, pressure, chemical, volume_ml, plants_covered, pwm_duty)
            VALUES (?,?,?,?,?,?,?,?,?)
        """, (
            body.get("user_id", "default"),
            datetime.utcnow().isoformat(), "stop",
            body.get("flow_rate"), body.get("pressure"),
            body.get("chemical"), body.get("volume_ml"), body.get("plants"), 0,
        ))
        conn.commit()
        conn.close()
    except Exception as e:
        log.warning(f"Stop log error: {e}")
    return jsonify({"success": True})


@app.post("/api/emergency/stop")
def api_emergency_stop():
    global _emergency_active, _sensor_bcast_running
    _emergency_active     = True
    _sensor_bcast_running = False
    set_valve_pwm(0)
    esp32_ok = trigger_esp32_emergency()
    stop_detection_loop()
    return jsonify({"success": True, "esp32_confirmed": esp32_ok})


@app.post("/api/emergency/reset")
def api_emergency_reset():
    global _emergency_active
    _emergency_active = False
    log.info("Emergency reset — system ready")
    return jsonify({"success": True})


@app.post("/api/dryrun/start")
def api_dryrun_start():
    start_detection_loop()
    return jsonify({"success": True})


@app.post("/api/dryrun/stop")
def api_dryrun_stop():
    stop_detection_loop()
    return jsonify({"success": True})

# =============================================================
# SECTION 10 - WEBSOCKET ROUTES
# =============================================================

@sock.route("/ws/detection")
def ws_detection(ws):
    """WebSocket for dry_run.html — streams YOLO detection events."""
    with _clients_lock:
        _detection_clients.add(ws)
    log.info(f"Detection WS connected — clients: {len(_detection_clients)}")
    try:
        while True:
            if ws.receive(timeout=30) is None:
                break
    except Exception:
        pass
    finally:
        with _clients_lock:
            _detection_clients.discard(ws)
        log.info("Detection WS disconnected")


@sock.route("/ws/sensors")
def ws_sensors(ws):
    """WebSocket for dispensing.html — streams live sensor readings."""
    with _clients_lock:
        _sensor_clients.add(ws)
    log.info(f"Sensor WS connected — clients: {len(_sensor_clients)}")
    try:
        while True:
            if ws.receive(timeout=30) is None:
                break
    except Exception:
        pass
    finally:
        with _clients_lock:
            _sensor_clients.discard(ws)
        log.info("Sensor WS disconnected")

# =============================================================
# SECTION 11 - STARTUP
# =============================================================
if __name__ == "__main__":
    init_db()
    threading.Thread(target=get_yolo, daemon=True).start()

    log.info("=" * 55)
    log.info("  FIELD OS Flask Backend")
    log.info(f"  ESP32 IP     : {ESP32_IP}")
    log.info(f"  YOLO model   : {YOLO_MODEL_PATH}")
    log.info(f"  Database     : {DB_PATH}")
    log.info("  WS /ws/detection  -> dry_run.html")
    log.info("  WS /ws/sensors    -> dispensing.html")
    log.info("=" * 55)

    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)