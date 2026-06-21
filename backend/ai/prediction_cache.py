"""
Prediction Cache — TTL-based in-memory cache for predict_api().
Identical crop+district+season+disease inputs skip the full pipeline.
"""

import hashlib
import time
import logging
from typing import Dict, Any, Optional, Tuple

logger  = logging.getLogger("prediction_cache")

CACHE_TTL_SECONDS = 6 * 3600   # 6 hours
_cache: Dict[str, Tuple[dict, float]] = {}


def _make_key(data: Dict[str, Any]) -> str:
    """Build a deterministic cache key from stable input fields."""
    KEY_FIELDS = [
        "crop_name", "district", "season", "soil_type",
        "crop_stage", "disease_name", "disease_severity",
    ]
    key_dict = {k: str(data.get(k, "")).strip().lower() for k in KEY_FIELDS}
    raw      = str(sorted(key_dict.items()))
    return hashlib.md5(raw.encode()).hexdigest()


def get_cached(data: Dict[str, Any]) -> Optional[dict]:
    """Return cached result if it exists and is not expired. Else None."""
    key     = _make_key(data)
    entry   = _cache.get(key)
    if entry is None:
        return None
    result, stored_at = entry
    age = time.time() - stored_at
    if age > CACHE_TTL_SECONDS:
        del _cache[key]
        logger.debug("[CACHE] Expired entry for key %s (age %.0fs)", key, age)
        return None
    logger.info("[CACHE] HIT key=%s age=%.0fs", key, age)
    return result


def store_result(data: Dict[str, Any], result: dict):
    """Store a pipeline result in cache."""
    key = _make_key(data)
    _cache[key] = (result, time.time())
    logger.info("[CACHE] STORED key=%s total_entries=%d", key, len(_cache))


def invalidate_all():
    """Clear the entire cache — call after model retraining."""
    count = len(_cache)
    _cache.clear()
    logger.info("[CACHE] Invalidated all %d entries after retrain", count)


def cache_stats() -> dict:
    """Return current cache state for health monitoring."""
    now     = time.time()
    valid   = sum(1 for _, (_, t) in _cache.items()
                  if now - t <= CACHE_TTL_SECONDS)
    expired = len(_cache) - valid
    return {
        "total_entries":   len(_cache),
        "valid_entries":   valid,
        "expired_entries": expired,
        "ttl_seconds":     CACHE_TTL_SECONDS,
    }
