"""
=============================================================================
FEEDBACK LOOP & CONTINUOUS LEARNING SYSTEM
Agricultural AI — Real-World Data Collection + Scheduled Retraining
=============================================================================
Accepts post-usage farmer feedback → stores → triggers incremental retraining.
=============================================================================
"""

import os, json, time, uuid, warnings
import numpy as np
import pandas as pd
import joblib
from datetime import datetime, timedelta
from dataclasses import dataclass, asdict
from typing import Optional, List

warnings.filterwarnings("ignore")

BASE_DIR      = os.path.dirname(__file__)
MODEL_DIR     = os.path.join(BASE_DIR, "..", "..", "cloud_node", "models")
FEEDBACK_DIR  = os.path.join(BASE_DIR, "feedback_data")
RETRAIN_DIR   = os.path.join(BASE_DIR, "retrain_logs")
os.makedirs(FEEDBACK_DIR, exist_ok=True)
os.makedirs(RETRAIN_DIR,  exist_ok=True)

FEEDBACK_STORE = os.path.join(FEEDBACK_DIR, "feedback_records.jsonl")
RETRAIN_CONFIG = os.path.join(MODEL_DIR,    "retrain_state.json")
MIN_FEEDBACK_FOR_RETRAIN = 500    # retrain when this many new records accumulate


# ─────────────────────────────────────────────────────────────────────────────
# FEEDBACK SCHEMA
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class FarmerFeedback:
    """Structured feedback collected after a farmer applies a pesticide."""
    # ── Identity ─────────────────────────────────────────────────────────────
    feedback_id:       str            # auto UUID
    timestamp:         str            # ISO
    farmer_id:         Optional[str]  # optional anonymised ID

    # ── Original prediction context ──────────────────────────────────────────
    predicted_pest:    str
    actual_pest:       Optional[str]  # what farmer identified on ground (nullable)
    crop_name:         str
    district:          str
    land_size:         float
    season:            str

    # ── Application details ──────────────────────────────────────────────────
    pesticide_used:    str
    application_date:  str            # ISO date
    quantity_used_l:   float          # litres used

    # ── Outcome metrics ──────────────────────────────────────────────────────
    effectiveness_score: float        # 0.0 – 1.0 (self-reported)
    yield_before:        float        # kg/acre before treatment
    yield_after:         float        # kg/acre after treatment
    cost_incurred:       float        # actual INR spent

    # ── Farmer rating ─────────────────────────────────────────────────────────
    farmer_rating:     int            # 1-5 stars
    comments:          Optional[str]

    # ── Derived (auto-filled) ─────────────────────────────────────────────────
    roi_actual:        float = 0.0
    yield_gain_pct:    float = 0.0
    prediction_correct: bool = False


def create_feedback(
    predicted_pest:    str,
    crop_name:         str,
    district:          str,
    land_size:         float,
    season:            str,
    pesticide_used:    str,
    application_date:  str,
    quantity_used_l:   float,
    effectiveness_score: float,
    yield_before:      float,
    yield_after:       float,
    cost_incurred:     float,
    farmer_rating:     int,
    actual_pest:       Optional[str] = None,
    farmer_id:         Optional[str] = None,
    comments:          Optional[str] = None,
) -> FarmerFeedback:
    """Factory function — computes derived fields automatically."""
    roi = ((yield_after - yield_before) * 50) / (cost_incurred + 1)   # ₹50/kg crop price
    ygp = (yield_after - yield_before) / (yield_before + 1e-3)
    correct = (actual_pest == predicted_pest) if actual_pest else False

    return FarmerFeedback(
        feedback_id        = str(uuid.uuid4()),
        timestamp          = datetime.now().isoformat(),
        farmer_id          = farmer_id,
        predicted_pest     = predicted_pest,
        actual_pest        = actual_pest,
        crop_name          = crop_name,
        district           = district,
        land_size          = land_size,
        season             = season,
        pesticide_used     = pesticide_used,
        application_date   = application_date,
        quantity_used_l    = quantity_used_l,
        effectiveness_score= float(np.clip(effectiveness_score, 0, 1)),
        yield_before       = float(yield_before),
        yield_after        = float(yield_after),
        cost_incurred      = float(cost_incurred),
        farmer_rating      = int(np.clip(farmer_rating, 1, 5)),
        comments           = comments,
        roi_actual         = float(round(roi, 4)),
        yield_gain_pct     = float(round(ygp, 4)),
        prediction_correct = correct,
    )


# ─────────────────────────────────────────────────────────────────────────────
# STORAGE
# ─────────────────────────────────────────────────────────────────────────────

def store_feedback(fb: FarmerFeedback) -> str:
    """Append feedback to JSONL store. Thread-safe via file append."""
    with open(FEEDBACK_STORE, "a") as f:
        f.write(json.dumps(asdict(fb)) + "\n")
    print(f"Stored feedback {fb.feedback_id}")
    _check_retrain_trigger()
    return fb.feedback_id


def load_feedback_df(days: Optional[int] = None) -> pd.DataFrame:
    """Load all stored feedback into a DataFrame. Optionally filter by recency."""
    if not os.path.exists(FEEDBACK_STORE):
        return pd.DataFrame()
    recs = [json.loads(l) for l in open(FEEDBACK_STORE)]
    df   = pd.DataFrame(recs)
    if days and len(df):
        cutoff = datetime.now() - timedelta(days=days)
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        df = df[df["timestamp"] >= cutoff]
    return df


def feedback_stats() -> dict:
    """Summary statistics of collected feedback."""
    df = load_feedback_df()
    if df.empty:
        return {"status": "no_feedback"}
    return {
        "total_records":        len(df),
        "unique_crops":         df["crop_name"].nunique(),
        "unique_districts":     df["district"].nunique(),
        "avg_effectiveness":    round(df["effectiveness_score"].mean(), 3),
        "avg_farmer_rating":    round(df["farmer_rating"].mean(), 2),
        "avg_roi":              round(df["roi_actual"].mean(), 3),
        "prediction_accuracy":  round(df["prediction_correct"].mean(), 3)
                                if "prediction_correct" in df else None,
        "pesticide_usage":      df["pesticide_used"].value_counts().head(5).to_dict(),
        "district_coverage":    df["district"].value_counts().head(5).to_dict(),
    }


# ─────────────────────────────────────────────────────────────────────────────
# RETRAIN TRIGGER
# ─────────────────────────────────────────────────────────────────────────────

def _get_retrain_state() -> dict:
    if os.path.exists(RETRAIN_CONFIG):
        return json.load(open(RETRAIN_CONFIG))
    return {"last_count": 0, "last_retrain": None, "total_retrains": 0}


def _save_retrain_state(state: dict):
    json.dump(state, open(RETRAIN_CONFIG, "w"), indent=2)


def _check_retrain_trigger():
    """Auto-trigger incremental retrain if enough new feedback accumulated."""
    state = _get_retrain_state()
    df    = load_feedback_df()
    if df.empty: return

    new_since = len(df) - state.get("last_count", 0)
    if new_since >= MIN_FEEDBACK_FOR_RETRAIN:
        print(f"🔄 {new_since} new feedback records → triggering retrain...")
        incremental_retrain(df)


# ─────────────────────────────────────────────────────────────────────────────
# INCREMENTAL RETRAINING
# ─────────────────────────────────────────────────────────────────────────────

def incremental_retrain(feedback_df: Optional[pd.DataFrame] = None,
                         models_to_retrain: List[str] = None):
    """
    Incremental retrain using real feedback data.
    Strategy: Fine-tune (continue training) LightGBM models on feedback data.
    
    models_to_retrain: ['pest', 'recommendation', 'cost'] or subset
    """
    import lightgbm as lgb
    from sklearn.preprocessing import LabelEncoder

    if feedback_df is None:
        feedback_df = load_feedback_df()
    if feedback_df.empty:
        print("No feedback data available."); return

    if models_to_retrain is None:
        models_to_retrain = ["pest", "recommendation", "cost"]

    log_entry = {
        "timestamp":        datetime.now().isoformat(),
        "feedback_records": len(feedback_df),
        "models":           {},
    }

    # ── RETRAIN COST MODEL (most directly impacted by real feedback) ─────────
    if "cost" in models_to_retrain and len(feedback_df) >= 50:
        print("Retraining Cost Model on feedback data...")
        try:
            cb = joblib.load(os.path.join(MODEL_DIR, "cost_model.pkl"))

            # Map feedback fields to cost model features
            fdf = feedback_df.copy()
            fdf["price_per_unit"] = fdf["cost_incurred"] / (
                fdf["quantity_used_l"].clip(lower=0.1))
            fdf["quantity_needed"] = fdf["quantity_used_l"]
            fdf["total_cost"]      = fdf["cost_incurred"]
            fdf["farmer_budget"]   = fdf["cost_incurred"] * 1.5   # approx
            fdf["yield_before"]    = fdf["yield_before"]
            fdf["yield_after"]     = fdf["yield_after"]
            fdf["yield_gain"]      = fdf["yield_after"] - fdf["yield_before"]
            fdf["yield_gain_pct"]  = fdf["yield_gain"] / (fdf["yield_before"].clip(lower=1))
            fdf["cost_per_acre"]   = fdf["total_cost"] / (fdf["land_size"].clip(lower=0.1))
            fdf["budget_util"]     = 0.9   # assume farmers spent within budget
            fdf["affordable"]      = 1.0
            fdf["price_per_eff"]   = fdf["price_per_unit"] / (fdf["effectiveness_score"]+0.01)
            fdf["value_score"]     = (fdf["effectiveness_score"] * fdf["yield_gain_pct"].clip(lower=0)
                                       * fdf["affordable"]) / (fdf["price_per_eff"]+0.01)
            fdf["budget_surplus"]  = 0.0
            fdf["roi_adj"]         = fdf["roi_actual"] * fdf["affordable"]
            fdf["cost_eff"]        = fdf["effectiveness_score"] / (fdf["cost_per_acre"]+1.0)

            valid_pests = cb["pesticide_names"]
            fdf = fdf[fdf["pesticide_used"].isin(valid_pests)].copy()
            if len(fdf) < 10:
                print("  Insufficient valid feedback for cost retrain."); 
            else:
                fdf["pest_enc"] = cb["pest_le"].transform(fdf["pesticide_used"])
                feats = cb["feature_cols"]
                # Map columns
                col_map = {"pest_enc": "pest_enc"}
                for c in feats[1:]:
                    col_map[c] = c

                avail = [c for c in feats if c in fdf.columns]
                if len(avail) >= len(feats) * 0.7:
                    X_fb = fdf[feats].values.astype(np.float32)
                    X_fb[:, cb["n_enc_cols"]:] = cb["scaler"].transform(
                        X_fb[:, cb["n_enc_cols"]:])
                    y_roi = fdf["roi_actual"].values.astype(np.float32)

                    # Incremental: add new trees on top of existing model
                    existing = cb["roi_model"]
                    new_trees = lgb.LGBMRegressor(
                        objective="regression", learning_rate=0.03,
                        n_estimators=100, num_leaves=31, max_depth=5,
                        n_jobs=-1, random_state=42, verbose=-1)
                    new_trees.fit(X_fb, y_roi)

                    # Save updated model (append new trees concept)
                    cb["roi_model_feedback"] = new_trees
                    cb["feedback_records"]   = len(fdf)
                    joblib.dump(cb, os.path.join(MODEL_DIR, "cost_model.pkl"), compress=3)
                    print(f"  Cost model fine-tuned on {len(fdf)} feedback records.")
                    log_entry["models"]["cost"] = {"records": len(fdf), "status": "ok"}

        except Exception as e:
            print(f"  Cost retrain error: {e}")
            log_entry["models"]["cost"] = {"status": "error", "msg": str(e)}

    # ── RETRAIN PEST MODEL (using corrected pest labels from farmers) ─────────
    if "pest" in models_to_retrain:
        corrected = feedback_df.dropna(subset=["actual_pest"]).copy()
        if len(corrected) >= 100:
            print(f"Retraining Pest Model on {len(corrected)} corrected labels...")
            try:
                pb = joblib.load(os.path.join(MODEL_DIR, "pest_model.pkl"))
                PESTS = pb["class_names"]
                valid = corrected[corrected["actual_pest"].isin(PESTS)]
                if len(valid) >= 100:
                    # Build minimal feature set from feedback
                    # (feedback doesn't have all features → use defaults)
                    les = pb["label_encoders"]
                    n_enc = pb["n_enc_cols"]
                    feats = pb["feature_cols"]

                    rows = []
                    for _, row in valid.iterrows():
                        enc = []
                        defaults = dict(
                            crop_name=row["crop_name"], crop_stage="vegetative",
                            disease_name="blast", disease_severity="medium",
                            soil_type="loamy", district=row["district"],
                            season=row["season"])
                        for col in pb["cat_cols"]:
                            le = les[col]; v = str(defaults.get(col, ""))
                            enc.append(le.transform([v])[0] if v in le.classes_ else 0)
                        nums = [25.0, 70.0, 50.0, 10.0, 1, 0,  # defaults
                                25*70/100, 50/10, 0.0, 2.0, 4.0, 25*50/1000]
                        rows.append(enc + nums[:len(feats)-n_enc])

                    X_fb = np.array(rows, dtype=np.float32)
                    X_fb[:, n_enc:] = pb["scaler"].transform(X_fb[:, n_enc:])
                    y_fb = np.array([PESTS.index(p) for p in valid["actual_pest"]])

                    new_trees = lgb.LGBMClassifier(
                        objective="multiclass", num_class=len(PESTS),
                        learning_rate=0.02, n_estimators=50,
                        num_leaves=31, max_depth=5,
                        n_jobs=-1, random_state=42, verbose=-1)
                    new_trees.fit(X_fb, y_fb)
                    pb["pest_model_feedback"] = new_trees
                    pb["feedback_records"]    = len(valid)
                    joblib.dump(pb, os.path.join(MODEL_DIR, "pest_model.pkl"), compress=3)
                    print(f"  Pest model fine-tuned on {len(valid)} corrected labels.")
                    log_entry["models"]["pest"] = {"records": len(valid), "status": "ok"}

            except Exception as e:
                print(f"  Pest retrain error: {e}")
                log_entry["models"]["pest"] = {"status": "error", "msg": str(e)}

    # ── SAVE RETRAIN LOG ──────────────────────────────────────────────────────
    state = _get_retrain_state()
    state["last_count"]    = len(load_feedback_df())
    state["last_retrain"]  = datetime.now().isoformat()
    state["total_retrains"] += 1
    _save_retrain_state(state)

    log_path = os.path.join(RETRAIN_DIR, f"retrain_{int(time.time())}.json")
    json.dump(log_entry, open(log_path, "w"), indent=2)
    print(f"Retrain complete. Log → {log_path}")
    return log_entry


# ─────────────────────────────────────────────────────────────────────────────
# SCHEDULED RETRAINING (cron-style runner)
# ─────────────────────────────────────────────────────────────────────────────

def schedule_retrain(interval_hours: int = 24):
    """
    Run in a background thread / cron job.
    Checks every `interval_hours` whether retraining is needed.
    Usage: from feedback_loop import schedule_retrain; schedule_retrain(24)
    """
    import threading

    def _loop():
        while True:
            print(f"[SCHEDULER] Checking retrain trigger at {datetime.now()}")
            df = load_feedback_df()
            state = _get_retrain_state()
            new_records = len(df) - state.get("last_count", 0)
            if new_records >= MIN_FEEDBACK_FOR_RETRAIN:
                print(f"[SCHEDULER] {new_records} new records → retraining...")
                incremental_retrain(df)
            else:
                print(f"[SCHEDULER] {new_records} new records (need {MIN_FEEDBACK_FOR_RETRAIN}). Waiting.")
            time.sleep(interval_hours * 3600)

    t = threading.Thread(target=_loop, daemon=True)
    t.start()
    return t


# ─────────────────────────────────────────────────────────────────────────────
# DEMO
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # Simulate 5 farmer feedback records
    samples = [
        dict(predicted_pest="bollworm", crop_name="cotton", district="madurai",
             land_size=2.5, season="kharif", pesticide_used="lambda_cyhalothrin",
             application_date="2024-09-10", quantity_used_l=2.0,
             effectiveness_score=0.88, yield_before=350, yield_after=480,
             cost_incurred=3000, farmer_rating=5, actual_pest="bollworm",
             comments="Very effective"),
        dict(predicted_pest="aphids", crop_name="tomato", district="trichy",
             land_size=1.0, season="rabi", pesticide_used="imidacloprid",
             application_date="2024-11-01", quantity_used_l=1.0,
             effectiveness_score=0.75, yield_before=600, yield_after=720,
             cost_incurred=1200, farmer_rating=4, actual_pest="whitefly",
             comments="Pest was actually whitefly"),
    ]
    for s in samples:
        fb = create_feedback(**s)
        fid = store_feedback(fb)
        print(f"Stored: {fid}")

    print("\nFeedback stats:")
    print(json.dumps(feedback_stats(), indent=2))
