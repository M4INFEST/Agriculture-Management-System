"""
=============================================================================
AGRICULTURAL AI INFERENCE PIPELINE
Production-Grade | Tamil Nadu Agricultural Intelligence System
=============================================================================
Pipeline: Disease Input → Pest Model → Recommendation Model → Cost Model
=============================================================================
"""

import os, json, time, warnings
import numpy as np
import pandas as pd
import joblib
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Optional, Tuple

warnings.filterwarnings("ignore")

MODEL_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "cloud_node", "models")

# ─────────────────────────────────────────────────────────────────────────────
# DATA CLASSES
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class FarmContext:
    """Input context from a farmer / IoT sensor."""
    crop_name:            str        # e.g. "cotton"
    crop_stage:           str        # e.g. "flowering"
    disease_name:         str        # e.g. "blast"
    disease_severity:     str        # "low" | "medium" | "high"
    temperature:          float      # °C
    humidity:             float      # %
    rainfall:             float      # mm
    wind_speed:           float      # km/h
    soil_type:            str        # e.g. "loamy"
    district:             str        # e.g. "madurai"
    season:               str        # "kharif" | "rabi" | "summer"
    previous_pest_attack: int        # 0 or 1
    neighboring_alert:    int        # 0 or 1
    land_size:            float      # acres
    farmer_budget:        float      # INR


@dataclass
class PestPrediction:
    pest:        str
    probability: float
    uncertainty: float
    rank:        int


@dataclass
class PesticideRecommendation:
    pesticide:          str
    rank:               int
    mix_ratio:          str
    application_method: str
    waiting_period:     int
    predicted_effectiveness: float
    safety_level:       str   # "safe" | "restricted" | "banned" | "organic"
    estimated_cost:     float


@dataclass
class CostAnalysis:
    pesticide:        str
    total_cost:       float
    cost_per_acre:    float
    predicted_roi:    float
    best_choice_prob: float
    is_best_choice:   bool
    is_affordable:    bool
    budget_surplus:   float
    yield_gain_est:   float


@dataclass
class AgriAIResponse:
    timestamp:          str
    farm_context:       dict
    top3_pests:         List[PestPrediction]
    primary_pest:       str
    top3_recommendations: List[PesticideRecommendation]
    cost_analyses:      List[CostAnalysis]
    best_pesticide:     str
    best_roi:           float
    pipeline_latency_ms: float
    warnings:           List[str]
    advice:             str


class AgriValidator:
    """Strict validation for agricultural inputs."""
    ALLOWED_CROPS = ["cotton", "rice", "wheat", "maize", "sugarcane"]
    ALLOWED_STAGES = ["vegetative", "flowering", "fruiting", "harvest"]
    
    @staticmethod
    def validate(data: dict):
        required = ["crop_name", "crop_stage", "disease_name", "land_size", "farmer_budget"]
        for field in required:
            if field not in data or data[field] is None:
                raise ValueError(f"Missing required field: {field}")
        
        if data["land_size"] <= 0:
            raise ValueError("Land size must be greater than 0")
        if data["farmer_budget"] < 0:
            raise ValueError("Farmer budget cannot be negative")
        
        # Normalize types
        data["temperature"] = float(data.get("temperature", 30))
        data["humidity"] = float(data.get("humidity", 60))
        data["land_size"] = float(data["land_size"])
        data["farmer_budget"] = float(data["farmer_budget"])
        
        return data


# ─────────────────────────────────────────────────────────────────────────────
# MODEL LOADER (singleton)
# ─────────────────────────────────────────────────────────────────────────────

class ModelRegistry:
    _instance = None
    _pest_bundle = None
    _rec_bundle  = None
    _cost_bundle = None

    @classmethod
    def load(cls):
        if cls._instance is None:
            cls._instance = cls()
            t = time.time()
            log = logging.getLogger("fieldos.ai.registry")
            log.info(f"Loading Ultra Instinct Models from {MODEL_DIR}...")
            
            try:
                pest_path = os.path.join(MODEL_DIR, "pest_model_final.pkl")
                rec_path  = os.path.join(MODEL_DIR, "recommendation_model_final.pkl")
                cost_path = os.path.join(MODEL_DIR, "cost_model_final.pkl")
                
                cls._pest_bundle = joblib.load(pest_path)
                cls._rec_bundle  = joblib.load(rec_path)
                cls._cost_bundle = joblib.load(cost_path)
                
                # Check for required bundle components
                for name, bundle in [("Pest", cls._pest_bundle), ("Rec", cls._rec_bundle), ("Cost", cls._cost_bundle)]:
                    if not isinstance(bundle, dict):
                        raise TypeError(f"{name} model bundle is corrupted (not a dict)")
                
                log.info(f"✅ All 3 models loaded successfully in {(time.time()-t)*1000:.0f}ms")
            except Exception as e:
                log.error(f"❌ CRITICAL: Model loading failed: {e}")
                raise RuntimeError(f"Could not initialize AI Decision Pipeline: {e}")
                
        return cls._instance

    def pest(self): return self.__class__._pest_bundle
    def rec(self):  return self.__class__._rec_bundle
    def cost(self): return self.__class__._cost_bundle


# ─────────────────────────────────────────────────────────────────────────────
# FEATURE BUILDERS
# ─────────────────────────────────────────────────────────────────────────────

def _build_pest_features(ctx: FarmContext, bundle: dict) -> np.ndarray:
    """Construct feature vector for the pest model."""
    les    = bundle["label_encoders"]
    scaler = bundle["scaler"]
    n_enc  = bundle["n_enc_cols"]
    feat_c = bundle["feature_cols"]

    row = {
        "crop_name":            ctx.crop_name,
        "crop_stage":           ctx.crop_stage,
        "disease_name":         ctx.disease_name,
        "disease_severity":     ctx.disease_severity,
        "soil_type":            ctx.soil_type,
        "district":             ctx.district,
        "season":               ctx.season,
        "temperature":          ctx.temperature,
        "humidity":             ctx.humidity,
        "rainfall":             ctx.rainfall,
        "wind_speed":           ctx.wind_speed,
        "previous_pest_attack": ctx.previous_pest_attack,
        "neighboring_alert":    ctx.neighboring_alert,
    }

    # Engineered features
    row["temp_hum"]    = ctx.temperature * ctx.humidity / 100.0
    row["rain_wind"]   = ctx.rainfall / (ctx.wind_speed + 1e-3)
    row["heat"]        = max(0, ctx.temperature - 28) * ctx.humidity / 100
    row["sev_n"]       = {"low":1,"medium":2,"high":3}.get(ctx.disease_severity, 2)
    row["risk"]        = ctx.previous_pest_attack*2 + ctx.neighboring_alert + row["sev_n"]
    row["temp_rain"]   = ctx.temperature * ctx.rainfall / 1000.0

    # Encode
    enc_vals = []
    for col in bundle["cat_cols"]:
        le = les[col]
        val = str(row[col])
        if val in le.classes_:
            enc_vals.append(le.transform([val])[0])
        else:
            enc_vals.append(0)   # unknown → default class 0

    num_vals = [float(row.get(c, 0.0)) for c in bundle["num_cols"]]
    X = np.array(enc_vals + num_vals, dtype=np.float32).reshape(1, -1)
    X[:, n_enc:] = scaler.transform(X[:, n_enc:])
    return X


def _build_rec_features(pest: str, ctx: FarmContext, bundle: dict) -> np.ndarray:
    """Construct feature vector for the recommendation model."""
    les    = bundle["label_encoders"]
    scaler = bundle["scaler"]
    n_enc  = bundle["n_enc_cols"]

    row = {
        "predicted_pest":   pest,
        "crop_name":        ctx.crop_name,
        "crop_stage":       ctx.crop_stage,
        "soil_type":        ctx.soil_type,
        "weather_condition": _map_weather(ctx.humidity, ctx.rainfall),
        "land_size":        ctx.land_size,
        "farmer_budget":    ctx.farmer_budget,
    }
    row["bpa"]   = ctx.farmer_budget / (ctx.land_size + 1e-3)
    row["large"] = float(ctx.land_size > 5)
    row["tight"] = float(ctx.farmer_budget < 2000)
    row["rainy"] = float(row["weather_condition"] == "rainy")

    enc_vals = []
    for col in bundle["cat_cols"]:
        le  = les[col]
        val = str(row[col])
        enc_vals.append(le.transform([val])[0] if val in le.classes_ else 0)

    num_vals = [float(row.get(c, 0.0)) for c in bundle["num_cols"]]
    eng_vals = [row["bpa"], row["large"], row["tight"], row["rainy"]]
    X = np.array(enc_vals + num_vals + eng_vals, dtype=np.float32).reshape(1, -1)
    X[:, n_enc:] = scaler.transform(X[:, n_enc:])
    return X


def _build_cost_features(pesticide: str, ctx: FarmContext,
                          price: float, qty_needed: float,
                          eff_score: float, yield_before: float,
                          bundle: dict) -> np.ndarray:
    """Construct feature vector for the cost model."""
    ple    = bundle["pest_le"]
    scaler = bundle["scaler"]
    n_enc  = bundle["n_enc_cols"]

    total_cost     = price * qty_needed
    cost_per_acre  = total_cost / (ctx.land_size + 1e-3)
    budget_util    = total_cost / (ctx.farmer_budget + 1.0)
    affordable     = float(budget_util <= 1.0)
    yield_gain     = yield_before * eff_score * 0.35   # estimate
    yield_gain_pct = yield_gain / (yield_before + 1e-3)
    price_per_eff  = price / (eff_score + 0.01)
    value_score    = (eff_score * yield_gain_pct * affordable) / (price_per_eff + 0.01)
    roi_adj        = ((yield_gain * 50) / (total_cost + 1)) * affordable
    cost_eff       = eff_score / (cost_per_acre + 1.0)
    budget_surplus = ctx.farmer_budget - total_cost
    yield_after    = yield_before + yield_gain

    pest_enc = ple.transform([pesticide])[0] if pesticide in ple.classes_ else 0

    row_num = [price, ctx.land_size, qty_needed, total_cost, ctx.farmer_budget,
               eff_score, yield_before, yield_after]
    row_eng = [cost_per_acre, yield_gain, yield_gain_pct, budget_util, affordable,
               price_per_eff, value_score, budget_surplus, roi_adj, cost_eff]

    X = np.array([[pest_enc] + row_num + row_eng], dtype=np.float32)
    X[:, n_enc:] = scaler.transform(X[:, n_enc:])
    return X, total_cost, cost_per_acre, yield_gain, affordable, budget_surplus


def _map_weather(humidity: float, rainfall: float) -> str:
    if rainfall > 80:   return "rainy"
    if humidity > 80:   return "cloudy"
    if humidity < 50:   return "sunny"
    return "cloudy"


# ─────────────────────────────────────────────────────────────────────────────
# PRICE LOOKUP (typical Tamil Nadu market prices, INR per unit)
# ─────────────────────────────────────────────────────────────────────────────
PRICE_DB = {
    "neem_oil":           800,
    "imidacloprid":       1200,
    "lambda_cyhalothrin": 1500,
    "chlorpyrifos":       900,
    "thiamethoxam":       1400,
}
QTY_PER_ACRE = {     # litres of spray solution per acre
    "neem_oil":           1.5,
    "imidacloprid":       1.0,
    "lambda_cyhalothrin": 0.8,
    "chlorpyrifos":       1.2,
    "thiamethoxam":       1.0,
}
SAFETY_MAP = {
    "neem_oil":           "organic",
    "imidacloprid":       "safe",
    "lambda_cyhalothrin": "safe",
    "chlorpyrifos":       "restricted",
    "thiamethoxam":       "safe",
}

# ─────────────────────────────────────────────────────────────────────────────
# MAIN PIPELINE
# ─────────────────────────────────────────────────────────────────────────────

def run_pipeline(ctx: FarmContext, avg_yield_kg_acre: float = 400.0) -> AgriAIResponse:
    """
    Full end-to-end pipeline.
    ctx                 : FarmContext with all input features
    avg_yield_kg_acre   : Expected base yield (kg/acre) — used for ROI calc
    Returns             : AgriAIResponse with full ranked predictions
    """
    registry = ModelRegistry.load()
    t_start  = time.time()
    warns    = []

    # ── STAGE 1: PEST PREDICTION ─────────────────────────────────────────────
    pb      = registry.pest()
    X_pest  = _build_pest_features(ctx, pb)
    y_prob  = pb["model"].predict_proba(X_pest)[0]
    y_pred  = int(np.argmax(y_prob))
    entropy = -np.sum(y_prob * np.log(y_prob + 1e-9)) / np.log(pb["n_classes"])

    top3_idx   = np.argsort(y_prob)[::-1][:3]
    top3_pests = [
        PestPrediction(
            pest        = pb["class_names"][i],
            probability = float(y_prob[i]),
            uncertainty = float(entropy),
            rank        = rank + 1,
        )
        for rank, i in enumerate(top3_idx)
    ]
    primary_pest = pb["class_names"][y_pred]

    if entropy > 0.85:
        warns.append(f"High prediction uncertainty ({entropy:.2f}). "
                     "Consider field verification before spraying.")

    # ── STAGE 2: PESTICIDE RECOMMENDATION ────────────────────────────────────
    rb       = registry.rec()
    X_rec    = _build_rec_features(primary_pest, ctx, rb)
    top3_rec = []

    for rank_key in ["rank_1", "rank_2", "rank_3"]:
        m      = rb["models"][rank_key]
        probs  = m.predict_proba(X_rec)[0]
        pidx   = int(np.argmax(probs))
        pname  = rb["pesticide_names"][pidx]

        if pname in rb.get("tn_banned", []):
            warns.append(f"{pname} is BANNED in Tamil Nadu — substituted.")
            pidx  = 0; pname = rb["pesticide_names"][0]
            safety = "banned"
        elif pname in rb.get("tn_restricted", []):
            safety = "restricted"
        elif pname in rb.get("organic_safe", []):
            safety = "organic"
        else:
            safety = "safe"

        lookup_key = (pname, ctx.crop_name)
        lookup     = rb.get("pest_crop_lookup", {}).get(lookup_key, {})
        mix        = lookup.get("mix_ratio", rb["mix_ratios"].get(pname, "3ml/L"))
        app_m      = lookup.get("application_method", rb["app_methods"].get(pname, "spray"))
        wait       = lookup.get("waiting_period_days", 14)

        # Predicted effectiveness
        eff_pred   = float(rb["eff_model"].predict(X_rec)[0])
        eff_pred   = float(np.clip(eff_pred, 0, 1))

        # Estimated cost
        price      = PRICE_DB.get(pname, 1000)
        qty        = QTY_PER_ACRE.get(pname, 1.0) * ctx.land_size
        est_cost   = price * qty

        top3_rec.append(PesticideRecommendation(
            pesticide=pname, rank=len(top3_rec)+1,
            mix_ratio=mix, application_method=app_m,
            waiting_period=wait, predicted_effectiveness=eff_pred,
            safety_level=safety, estimated_cost=round(est_cost, 2),
        ))

    # Deduplicate (if two ranks predicted same pesticide, take next best)
    seen = set()
    deduped = []
    for r in top3_rec:
        if r.pesticide not in seen:
            seen.add(r.pesticide)
            deduped.append(r)
    # Fill with fallback if needed
    fallbacks = [p for p in rb["pesticide_names"] if p not in seen]
    while len(deduped) < 3 and fallbacks:
        p = fallbacks.pop(0)
        deduped.append(PesticideRecommendation(
            pesticide=p, rank=len(deduped)+1,
            mix_ratio=rb["mix_ratios"].get(p,"3ml/L"),
            application_method=rb["app_methods"].get(p,"spray"),
            waiting_period=14, predicted_effectiveness=0.65,
            safety_level=SAFETY_MAP.get(p,"safe"),
            estimated_cost=round(PRICE_DB.get(p,1000)*QTY_PER_ACRE.get(p,1.0)*ctx.land_size,2),
        ))
    top3_rec = deduped[:3]
    for i, r in enumerate(top3_rec): r.rank = i + 1

    # ── STAGE 3: COST OPTIMISATION ───────────────────────────────────────────
    cb           = registry.cost()
    cost_analyses = []
    yield_before = avg_yield_kg_acre * ctx.land_size

    for rec in top3_rec:
        price    = PRICE_DB.get(rec.pesticide, 1000)
        qty      = QTY_PER_ACRE.get(rec.pesticide, 1.0) * ctx.land_size

        X_cost, total_cost, cpa, yield_gain, affordable, bsurplus = \
            _build_cost_features(rec.pesticide, ctx, price, qty,
                                  rec.predicted_effectiveness,
                                  yield_before, cb)

        roi_pred     = float(cb["roi_model"].predict(X_cost)[0])
        best_prob    = float(cb["best_model"].predict_proba(X_cost)[0, 1])
        is_best      = bool(cb["best_model"].predict(X_cost)[0])

        cost_analyses.append(CostAnalysis(
            pesticide     = rec.pesticide,
            total_cost    = round(total_cost, 2),
            cost_per_acre = round(cpa, 2),
            predicted_roi = round(roi_pred, 4),
            best_choice_prob = round(best_prob, 4),
            is_best_choice   = is_best,
            is_affordable    = bool(affordable),
            budget_surplus   = round(bsurplus, 2),
            yield_gain_est   = round(yield_gain, 2),
        ))

    # Rank cost analyses by (is_best_choice, roi, affordability)
    cost_analyses.sort(
        key=lambda c: (c.is_best_choice, c.predicted_roi * (1 if c.is_affordable else 0.3)),
        reverse=True
    )

    best_ca = cost_analyses[0]

    # ── BUILD ADVICE STRING ───────────────────────────────────────────────────
    advice = _generate_advice(ctx, primary_pest, top3_rec[0], best_ca, warns)

    latency = (time.time() - t_start) * 1000

    return AgriAIResponse(
        timestamp            = time.strftime("%Y-%m-%dT%H:%M:%S"),
        farm_context         = {
            "crop": ctx.crop_name, "district": ctx.district,
            "land_size_acres": ctx.land_size,
            "budget_inr": ctx.farmer_budget,
        },
        top3_pests           = top3_pests,
        primary_pest         = primary_pest,
        top3_recommendations = top3_rec,
        cost_analyses        = cost_analyses,
        best_pesticide       = best_ca.pesticide,
        best_roi             = best_ca.predicted_roi,
        pipeline_latency_ms  = round(latency, 2),
        warnings             = warns,
        advice               = advice,
    )


def _generate_advice(ctx, pest, top_rec, best_cost, warns) -> str:
    lines = [
        f"Detected '{pest}' threat on {ctx.crop_name} ({ctx.crop_stage} stage) "
        f"in {ctx.district.title()}.",
        f"Recommended: {top_rec.pesticide.replace('_',' ').title()} at "
        f"{top_rec.mix_ratio} — {top_rec.application_method} method.",
    ]
    if best_cost.is_affordable:
        lines.append(f"Total estimated cost: ₹{best_cost.total_cost:,.0f} "
                     f"(budget surplus ₹{best_cost.budget_surplus:,.0f}).")
    else:
        lines.append(f"⚠ Estimated cost ₹{best_cost.total_cost:,.0f} exceeds budget. "
                     f"Consider splitting application or contacting TN Agri Dept for subsidy.")
    lines.append(f"Wait {top_rec.waiting_period} days before harvest after application.")
    if top_rec.safety_level == "restricted":
        lines.append("Use protective gear — this is a restricted-use pesticide.")
    elif top_rec.safety_level == "organic":
        lines.append("✓ Organic/bio-pesticide — safe for poly-house and GAP farming.")
    lines.append(f"Predicted ROI: {best_cost.predicted_roi:.2f}x | "
                 f"Yield gain: ~{best_cost.yield_gain_est:.0f} kg.")
    return " ".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# API-READY FUNCTIONS
# ─────────────────────────────────────────────────────────────────────────────

def predict_api(payload: dict) -> dict:
    """
    JSON-in / JSON-out API wrapper with Ultra Instinct validation.
    """
    try:
        # 1. Validate and Clean Input
        clean_data = AgriValidator.validate(payload)
        
        # 2. Extract context
        avg_yield = clean_data.pop("avg_yield_kg_acre", 400.0)
        ctx = FarmContext(**clean_data)
        
        # 3. Run Pipeline
        resp = run_pipeline(ctx, avg_yield_kg_acre=avg_yield)
        
        return _to_dict(resp)
    except Exception as e:
        # Re-raise to be caught by main.py's global handler
        raise e


def _to_dict(resp: AgriAIResponse) -> dict:
    return {
        "timestamp": resp.timestamp,
        "farm_context": resp.farm_context,
        "pipeline_latency_ms": resp.pipeline_latency_ms,
        "pest_prediction": {
            "primary_pest": resp.primary_pest,
            "top3": [asdict(p) for p in resp.top3_pests],
        },
        "pesticide_recommendation": {
            "top3": [asdict(r) for r in resp.top3_recommendations],
        },
        "cost_optimization": {
            "best_pesticide": resp.best_pesticide,
            "best_roi": resp.best_roi,
            "analyses": [asdict(c) for c in resp.cost_analyses],
        },
        "advice": resp.advice,
        "warnings": resp.warnings,
    }


def batch_predict(payloads: list) -> list:
    """Run multiple farm predictions in a loop (for batch API calls)."""
    return [predict_api(p) for p in payloads]


# ─────────────────────────────────────────────────────────────────────────────
# INTERPRETABILITY HELPER
# ─────────────────────────────────────────────────────────────────────────────

def explain_prediction(ctx: FarmContext, model_name: str = "pest") -> dict:
    """
    Return top feature contributions (SHAP-style using LightGBM leaf values).
    model_name: 'pest' | 'cost_roi' | 'cost_best'
    """
    registry = ModelRegistry.load()
    if model_name == "pest":
        bundle = registry.pest()
        X      = _build_pest_features(ctx, bundle)
        model  = bundle["model"]
        feats  = bundle["feature_cols"]
        fi     = model.feature_importances_
    elif model_name == "cost_roi":
        bundle = registry.cost()
        pests  = bundle["pesticide_names"]
        X, *_  = _build_cost_features(
            pests[0], ctx, 1000, ctx.land_size,
            0.7, 400*ctx.land_size, bundle)
        model  = bundle["roi_model"]
        feats  = bundle["feature_cols"]
        fi     = model.feature_importances_
    else:
        return {"error": "Unknown model_name"}

    # Normalise importance
    fi_norm = fi / (fi.sum() + 1e-9)
    contrib = sorted(zip(feats, fi_norm.tolist()),
                     key=lambda x: -x[1])[:10]
    return {
        "model":          model_name,
        "top_features":   [{"feature": f, "importance": round(v, 4)}
                           for f, v in contrib],
        "note": "Feature importances from LightGBM gain metric."
    }


# ─────────────────────────────────────────────────────────────────────────────
# QUICK TEST
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    sample = FarmContext(
        crop_name="cotton", crop_stage="flowering",
        disease_name="blight", disease_severity="high",
        temperature=33.5, humidity=78.0, rainfall=45.0, wind_speed=12.0,
        soil_type="loamy", district="madurai", season="kharif",
        previous_pest_attack=1, neighboring_alert=1,
        land_size=3.5, farmer_budget=8000,
    )
    resp = run_pipeline(sample)
    print(json.dumps(_to_dict(resp), indent=2))
