"""
Input Validator — field range checks and type coercion
before any data reaches the ML models.
"""

import logging
from typing import Dict, Any, List, Tuple

logger = logging.getLogger("input_validator")

# Field: (min, max, default_if_invalid)
FIELD_RULES: Dict[str, Tuple[float, float, float]] = {
    "land_size":      (0.01,   1000.0,  1.0),
    "farmer_budget":  (100.0,  10000000.0, 5000.0),
    "temperature":    (-10.0,  60.0,    28.0),
    "humidity":       (0.0,    100.0,   65.0),
    "wind_speed":     (0.0,    200.0,   10.0),
    "rainfall":       (0.0,    500.0,   0.0),
    "yield_before":   (0.0,    10000.0, 300.0),
    "yield_after":    (0.0,    10000.0, 400.0),
    "cost_incurred":  (0.0,    10000000.0, 3000.0),
    "quantity_used_l":(0.01,   10000.0, 1.0),
    "effectiveness_score": (0.0, 1.0,   0.7),
    "farmer_rating":  (1.0,    5.0,     3.0),
    "land_size":      (0.01,   1000.0,  1.0),
}

VALID_CATEGORICALS: Dict[str, List[str]] = {
    "season":         ["kharif", "rabi", "zaid", "summer", "winter"],
    "crop_stage":     ["seedling", "vegetative", "flowering",
                       "fruiting", "harvest"],
    "disease_severity": ["low", "medium", "high", "severe"],
    "soil_type":      ["loamy", "sandy", "clay", "silt",
                       "black", "red", "alluvial"],
}

def validate_and_clean(data: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """
    Validate all input fields. Auto-correct out-of-range numerics.
    Returns (cleaned_data, list_of_warnings).
    """
    warnings = []
    cleaned  = data.copy()

    # Numeric range checks
    for field, (min_val, max_val, default) in FIELD_RULES.items():
        if field not in cleaned or cleaned[field] is None:
            continue
        try:
            val = float(cleaned[field])
        except (TypeError, ValueError):
            warnings.append(
                f"{field}={cleaned[field]!r} is not numeric — "
                f"replaced with default {default}"
            )
            cleaned[field] = default
            continue

        if not (min_val <= val <= max_val):
            corrected = max(min_val, min(max_val, val))
            warnings.append(
                f"{field}={val} out of range [{min_val}, {max_val}] — "
                f"clamped to {corrected}"
            )
            cleaned[field] = corrected

    # Categorical checks
    for field, valid_values in VALID_CATEGORICALS.items():
        val = cleaned.get(field)
        if val is None:
            continue
        val_lower = str(val).lower().strip()
        if val_lower not in valid_values:
            warnings.append(
                f"{field}={val!r} not in valid set {valid_values} — kept as-is"
            )
        else:
            cleaned[field] = val_lower

    # String sanitation — strip whitespace from all string fields
    for key, value in cleaned.items():
        if isinstance(value, str):
            cleaned[key] = value.strip().lower()

    # Log all warnings
    for w in warnings:
        logger.warning("[VALIDATE] %s", w)

    return cleaned, warnings


def is_valid_for_inference(data: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """
    Hard check — these fields MUST be present and non-null
    for the pipeline to run at all.
    Returns (True, []) if OK, or (False, [list of blocking issues]).
    """
    REQUIRED = [
        "crop_name", "district", "season",
        "land_size", "farmer_budget",
    ]
    issues = []
    for field in REQUIRED:
        if field not in data or data[field] is None or str(data[field]).strip() == "":
            issues.append(f"Required field missing or empty: {field}")

    if issues:
        for i in issues:
            logger.error("[VALIDATE] BLOCKING: %s", i)
    return (len(issues) == 0), issues
