# -*- coding: utf-8 -*-
"""
FIELDOS — Hardware (ESP32) Module (v2.0)
=========================================
Wraps all ESP32 communications with:
  - max 3 retries with exponential backoff
  - per-attempt latency tracking
  - failure logging to execution_logs
  - all sensor reads return real data or structured defaults (never random)
"""

import logging
import time
import os
from typing import Dict, Any, Optional, Tuple

import requests

log = logging.getLogger("fieldos.hardware")

# ── Config ────────────────────────────────────────────────────────────────────

ESP32_IP          = os.environ.get("ESP32_IP", "192.168.1.100")
ESP32_TIMEOUT     = float(os.environ.get("ESP32_TIMEOUT", "2.0"))
ESP32_STREAM_URL  = f"http://{ESP32_IP}/stream"
ESP32_SENSORS_URL = f"http://{ESP32_IP}/sensors"
ESP32_VALVE_URL   = f"http://{ESP32_IP}/valve"
ESP32_EMERGENCY   = f"http://{ESP32_IP}/emergency"

MAX_RETRIES       = 3
RETRY_BACKOFF_SEC = [0.5, 1.0, 2.0]

# Structured defaults (realistic, not random)
SENSOR_DEFAULTS: Dict[str, Any] = {
    "distance_cm":  0.0,
    "flow_lpm":     0.0,
    "weight_kg":    0.0,
    "temp_c":       25.0,
    "pressure_bar": 0.0,
    "battery_pct":  85.0,
    "sensor_ok":    False,
    "source":       "default",
}


# ──────────────────────────────────────────────────────────────────────────────
# Core retry wrapper
# ──────────────────────────────────────────────────────────────────────────────

def _esp32_request(method: str, url: str,
                   payload: Dict = None,
                   timeout: float = None) -> Tuple[bool, Any, float, int]:
    """
    Execute an HTTP request to ESP32 with retries.
    Returns: (success, response_data, latency_ms, retry_count)
    """
    timeout = timeout or ESP32_TIMEOUT
    last_err = None
    retries  = 0

    for attempt in range(MAX_RETRIES):
        t0 = time.time()
        try:
            if method == "GET":
                resp = requests.get(url, timeout=timeout)
            else:
                resp = requests.post(url, json=payload or {}, timeout=timeout)
            latency_ms = (time.time() - t0) * 1000
            resp.raise_for_status()
            return True, resp.json(), round(latency_ms, 2), attempt
        except requests.exceptions.Timeout:
            last_err = f"Timeout after {timeout}s"
        except requests.exceptions.ConnectionError:
            last_err = "ESP32 unreachable"
        except Exception as e:
            last_err = str(e)

        retries = attempt + 1
        if attempt < MAX_RETRIES - 1:
            wait = RETRY_BACKOFF_SEC[attempt]
            log.warning("ESP32 attempt %d/%d failed (%s) — retry in %.1fs",
                        attempt + 1, MAX_RETRIES, last_err, wait)
            time.sleep(wait)

    latency_ms = (time.time() - t0) * 1000
    log.error("ESP32 all %d attempts failed: %s", MAX_RETRIES, last_err)
    return False, {"error": last_err}, round(latency_ms, 2), retries


# ──────────────────────────────────────────────────────────────────────────────
# Public API
# ──────────────────────────────────────────────────────────────────────────────

def fetch_sensors() -> Dict[str, Any]:
    """
    Read live sensor data from ESP32.
    Returns real data with sensor_ok=True, or structured defaults with source='default'.
    NEVER uses random() — defaults are realistic fixed values.
    """
    ok, data, latency_ms, retries = _esp32_request("GET", ESP32_SENSORS_URL)

    if ok and isinstance(data, dict):
        data["sensor_ok"]  = True
        data["source"]     = "esp32"
        data["latency_ms"] = latency_ms
        data["retries"]    = retries
        # Fill missing fields with defaults
        for k, v in SENSOR_DEFAULTS.items():
            if k not in data:
                data[k] = v
        return data

    log.warning("Using sensor defaults (ESP32 unavailable)")
    return {
        **SENSOR_DEFAULTS,
        "latency_ms": latency_ms,
        "retries":    retries,
        "error":      data.get("error"),
    }


def set_valve_pwm(duty: int,
                  execution_log_id: str = None,
                  db=None) -> Dict[str, Any]:
    """
    Set pump valve PWM duty (0-100).
    Logs result to execution_log if log_id provided.
    """
    duty = max(0, min(100, int(duty)))
    ok, resp, latency_ms, retries = _esp32_request(
        "POST", ESP32_VALVE_URL, {"duty": duty})

    result = {
        "success":    ok,
        "duty_set":   duty,
        "latency_ms": latency_ms,
        "retries":    retries,
        "response":   resp,
    }

    if execution_log_id and db:
        db.update_execution_log(
            log_id=execution_log_id,
            status="completed" if ok else "failed",
            hardware_metrics={"duty": duty},
            retry_count=retries,
            failure_reason="" if ok else resp.get("error", ""),
            device_response=resp if isinstance(resp, dict) else {},
            latency_ms=latency_ms,
        )

    if ok:
        log.info("Valve PWM set to %d%% (%.0fms, %d retries)",
                 duty, latency_ms, retries)
    else:
        log.error("Valve PWM failed: %s", resp.get("error"))

    return result


def emergency_stop(execution_log_id: str = None, db=None) -> Dict[str, Any]:
    """
    Send emergency stop to ESP32 — closes all valves immediately.
    Attempted even on first try without backoff (urgency).
    """
    t0 = time.time()
    try:
        resp = requests.post(ESP32_EMERGENCY, timeout=3.0)
        latency_ms = (time.time() - t0) * 1000
        ok = resp.ok
        data = resp.json() if resp.ok else {"error": resp.text[:200]}
    except Exception as e:
        latency_ms = (time.time() - t0) * 1000
        ok = False
        data = {"error": str(e)}
        log.critical("EMERGENCY STOP FAILED TO REACH ESP32: %s", e)

    if execution_log_id and db:
        db.update_execution_log(
            log_id=execution_log_id,
            status="completed" if ok else "failed",
            retry_count=0,
            failure_reason="" if ok else data.get("error", ""),
            device_response=data,
            latency_ms=latency_ms,
        )

    log.critical("Emergency stop: success=%s latency=%.0fms", ok, latency_ms)
    return {"success": ok, "latency_ms": latency_ms, "response": data}


def start_dispensing(duty: int, session_id: str, user_id: str,
                     db=None) -> Dict[str, Any]:
    """
    Full dispensing start:
    1. Create execution log
    2. Set valve PWM
    3. Update log with result
    Returns: {success, execution_log_id, valve_result, sensors}
    """
    execution_log_id = None
    if db and session_id:
        log_result = db.create_execution_log(
            user_id=user_id,
            session_id=session_id,
            execution_type="dispensing",
            hardware_metrics={"duty": duty, "phase": "start"},
        )
        execution_log_id = log_result.get("id")

    sensors    = fetch_sensors()
    valve_res  = set_valve_pwm(duty, execution_log_id=execution_log_id, db=db)

    return {
        "success":          valve_res["success"],
        "execution_log_id": execution_log_id,
        "valve_result":     valve_res,
        "sensors":          sensors,
    }


def stop_dispensing(duty: int = 0, session_id: str = None,
                    user_id: str = None, db=None,
                    execution_log_id: str = None) -> Dict[str, Any]:
    """Stop dispensing by setting duty to 0."""
    sensors   = fetch_sensors()
    valve_res = set_valve_pwm(0, execution_log_id=execution_log_id, db=db)

    if execution_log_id and db:
        db.update_execution_log(
            log_id=execution_log_id,
            status="completed" if valve_res["success"] else "failed",
            hardware_metrics={
                **sensors,
                "final_duty": 0,
            },
            retry_count=valve_res.get("retries", 0),
            latency_ms=valve_res.get("latency_ms", 0),
        )

    return {
        "success":    valve_res["success"],
        "sensors":    sensors,
        "valve_result": valve_res,
    }


def start_dry_run(session_id: str, user_id: str, db=None) -> Dict[str, Any]:
    """Create an execution log for dry run and fetch initial sensor state."""
    execution_log_id = None
    sensors = fetch_sensors()

    if db and session_id:
        log_result = db.create_execution_log(
            user_id=user_id,
            session_id=session_id,
            execution_type="dry_run",
            hardware_metrics=sensors,
        )
        execution_log_id = log_result.get("id")

    return {
        "success":          True,
        "execution_log_id": execution_log_id,
        "sensors":          sensors,
    }


def stop_dry_run(execution_log_id: str = None, db=None) -> Dict[str, Any]:
    """Finalize dry run execution log."""
    sensors = fetch_sensors()
    if execution_log_id and db:
        db.update_execution_log(
            log_id=execution_log_id,
            status="completed",
            hardware_metrics=sensors,
        )
    return {"success": True, "sensors": sensors}
