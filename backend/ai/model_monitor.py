"""
Model Monitor — confidence scoring, drift detection,
and per-prediction performance logging.
"""

import os
import json
import time
import logging
import numpy as np
from datetime import datetime
from typing import Dict, Any, Optional

logger = logging.getLogger("model_monitor")

MONITOR_LOG_DIR = os.path.join(os.path.dirname(__file__), "monitor_logs")
os.makedirs(MONITOR_LOG_DIR, exist_ok=True)
MONITOR_LOG     = os.path.join(MONITOR_LOG_DIR, "prediction_monitor.jsonl")
CONFIDENCE_THRESHOLD    = 0.60   # below this → low confidence flag
DRIFT_THRESHOLD         = 2.5    # z-score threshold for out-of-distribution


# ── Training distribution statistics ────────────────────────────────────────
# These should be updated each time models are retrained.
# Format: { "feature_name": (mean, std) }
TRAINING_STATS: Dict[str, tuple] = {
    "temperature":  (28.0,  6.0),
    "humidity":     (65.0, 15.0),
    "wind_speed":   (10.0,  5.0),
    "rainfall":     (50.0, 40.0),
    "land_size":    (2.0,   1.5),
    "farmer_budget":(5000.0, 3000.0),
}


def score_confidence(probabilities: np.ndarray) -> Dict[str, float]:
    """
    Given the full class probability array from predict_proba(),
    return confidence metrics.
    """
    sorted_probs = np.sort(probabilities)[::-1]
    top1     = float(sorted_probs[0])
    top2     = float(sorted_probs[1]) if len(sorted_probs) > 1 else 0.0
    entropy  = float(-np.sum(probabilities * np.log(probabilities + 1e-10)))
    gap      = top1 - top2

    return {
        "confidence":           round(top1, 4),
        "confidence_gap":       round(gap, 4),
        "prediction_entropy":   round(entropy, 4),
        "low_confidence_flag":  top1 < CONFIDENCE_THRESHOLD,
    }


def score_drift(input_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Compare input numeric fields against training distribution.
    Returns a drift score and per-field z-scores.
    """
    z_scores  = {}
    max_drift = 0.0

    for feature, (mean, std) in TRAINING_STATS.items():
        val = input_data.get(feature)
        if val is None:
            continue
        try:
            z = abs((float(val) - mean) / (std + 1e-8))
            z_scores[feature] = round(z, 3)
            max_drift = max(max_drift, z)
        except (TypeError, ValueError):
            continue

    return {
        "max_drift_z_score":      round(max_drift, 3),
        "out_of_distribution":    max_drift > DRIFT_THRESHOLD,
        "per_field_z_scores":     z_scores,
        "drifted_fields":         [f for f, z in z_scores.items()
                                   if z > DRIFT_THRESHOLD],
    }


def log_prediction(
    prediction_id:  str,
    input_data:     Dict[str, Any],
    result:         Dict[str, Any],
    probabilities:  Optional[np.ndarray] = None,
    latency_ms:     float = 0.0,
    model_used:     str   = "pest_model",
) -> Dict[str, Any]:
    """
    Build and store a full monitoring record for one prediction.
    Call this immediately after predict_api() returns.
    """
    confidence_metrics = (
        score_confidence(probabilities)
        if probabilities is not None
        else {"confidence": None, "low_confidence_flag": None}
    )
    drift_metrics = score_drift(input_data)

    monitor_record = {
        "prediction_id":      prediction_id,
        "timestamp":          datetime.now().isoformat(),
        "model_used":         model_used,
        "latency_ms":         round(latency_ms, 2),
        "input_crop":         input_data.get("crop_name"),
        "input_district":     input_data.get("district"),
        "input_season":       input_data.get("season"),
        "primary_pest":       result.get("pest_prediction", {}).get("primary_pest"),
        "top_pesticide":      (result.get("pesticide_recommendation", {})
                                     .get("top3", [{}])[0]
                                     .get("pesticide")),
        "predicted_roi":      result.get("cost_optimization", {}).get("best_roi"),
        **confidence_metrics,
        **drift_metrics,
        # These are filled in later when feedback arrives
        "actual_pest":        None,
        "was_correct":        None,
        "actual_roi":         None,
        "roi_error":          None,
    }

    # Append to JSONL log
    try:
        with open(MONITOR_LOG, "a") as f:
            f.write(json.dumps(monitor_record) + "\n")
    except Exception as e:
        logger.error("[MONITOR] Failed to write log: %s", e)

    # Alert on concerning signals
    if monitor_record.get("low_confidence_flag"):
        logger.warning(
            "[MONITOR] LOW CONFIDENCE prediction_id=%s confidence=%.2f "
            "crop=%s district=%s",
            prediction_id,
            confidence_metrics.get("confidence", 0),
            input_data.get("crop_name"),
            input_data.get("district"),
        )
    if monitor_record.get("out_of_distribution"):
        logger.warning(
            "[MONITOR] OUT-OF-DISTRIBUTION input prediction_id=%s "
            "drifted_fields=%s",
            prediction_id,
            drift_metrics.get("drifted_fields"),
        )

    return monitor_record


def update_with_feedback(prediction_id: str,
                          actual_pest: str,
                          actual_roi:  float) -> bool:
    """
    After feedback arrives, update the monitoring record with ground truth.
    Rewrites the matching line in the JSONL log.
    """
    if not os.path.exists(MONITOR_LOG):
        return False
    records   = []
    updated   = False
    try:
        with open(MONITOR_LOG) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                if rec.get("prediction_id") == prediction_id:
                    rec["actual_pest"]  = actual_pest
                    rec["was_correct"]  = (actual_pest == rec.get("primary_pest"))
                    rec["actual_roi"]   = actual_roi
                    rec["roi_error"]    = (
                        actual_roi - rec["predicted_roi"]
                        if rec.get("predicted_roi") is not None else None
                    )
                    updated = True
                records.append(json.dumps(rec))
        with open(MONITOR_LOG, "w") as f:
            f.write("\n".join(records) + "\n")
    except Exception as e:
        logger.error("[MONITOR] update_with_feedback failed: %s", e)
        return False
    return updated


def get_recent_performance(last_n: int = 100) -> Dict[str, Any]:
    """
    Summarise model performance over the last N predictions.
    Call this from a health endpoint or admin dashboard.
    """
    if not os.path.exists(MONITOR_LOG):
        return {"status": "no_data"}
    try:
        with open(MONITOR_LOG) as f:
            records = [json.loads(l) for l in f if l.strip()]
        records = records[-last_n:]
        evaluated = [r for r in records if r.get("was_correct") is not None]
        ood_count = sum(1 for r in records if r.get("out_of_distribution"))
        low_conf  = sum(1 for r in records if r.get("low_confidence_flag"))

        result = {
            "total_predictions":         len(records),
            "evaluated_with_feedback":   len(evaluated),
            "accuracy":                  (
                round(sum(r["was_correct"] for r in evaluated) / len(evaluated), 3)
                if evaluated else None
            ),
            "avg_confidence":            (
                round(np.mean([r["confidence"] for r in records
                               if r.get("confidence") is not None]), 3)
                if records else None
            ),
            "avg_latency_ms":            (
                round(np.mean([r["latency_ms"] for r in records]), 1)
                if records else None
            ),
            "low_confidence_count":      low_conf,
            "out_of_distribution_count": ood_count,
            "low_confidence_rate":       round(low_conf / len(records), 3) if records else 0,
            "ood_rate":                  round(ood_count / len(records), 3) if records else 0,
        }
        return result
    except Exception as e:
        logger.error("[MONITOR] get_recent_performance error: %s", e)
        return {"status": "error", "msg": str(e)}
