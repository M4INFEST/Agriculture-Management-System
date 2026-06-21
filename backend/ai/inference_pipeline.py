"""
FIELD OS ∞ — AI Inference Pipeline
Integrates: pest_model, recommendation_model, cost_model
All models are joblib dicts with LightGBM estimators.
Load format: joblib.load() — files are zlib-compressed joblib bundles.
"""

import os, time, logging, numpy as np
import joblib

from input_validator import validate_and_clean, is_valid_for_inference
from model_monitor   import log_prediction
from prediction_cache import get_cached, store_result

log = logging.getLogger("fieldos.ai")
_BUNDLES = {}   # singleton cache — load once, reuse forever

MODEL_DIR = os.path.join(os.path.dirname(__file__), '..', 'models')

# ── Cost stats lookup (derived from cost_bundle['cost_stats']) ──────────
_COST_STATS = {
    'chlorpyrifos':       {'avg_price': 898.37, 'avg_eff': 0.750, 'avg_roi': 0.758, 'avg_yield_gain': 124.65},
    'imidacloprid':       {'avg_price': 899.73, 'avg_eff': 0.751, 'avg_roi': 0.753, 'avg_yield_gain': 123.94},
    'lambda_cyhalothrin': {'avg_price': 899.84, 'avg_eff': 0.750, 'avg_roi': 0.755, 'avg_yield_gain': 124.75},
    'neem_oil':           {'avg_price': 899.94, 'avg_eff': 0.750, 'avg_roi': 0.756, 'avg_yield_gain': 125.59},
    'thiamethoxam':       {'avg_price': 900.29, 'avg_eff': 0.750, 'avg_roi': 0.755, 'avg_yield_gain': 126.07},
}

# ── Input validation maps ─────────────────────────────────────────────
_VALID = {
    'crop_name':         ['cotton', 'maize', 'rice', 'sugarcane', 'tomato'],
    'crop_stage':        ['flowering', 'fruiting', 'seedling', 'vegetative'],
    'disease_name':      ['blast', 'blight', 'leaf_spot', 'mildew', 'rust'],
    'disease_severity':  ['high', 'low', 'medium'],
    'soil_type':         ['clay', 'loamy', 'sandy'],
    'district':          ['madurai', 'salem', 'thanjavur', 'tirunelveli', 'trichy'],
    'season':            ['kharif', 'rabi'],
    'weather_condition': ['cloudy', 'rainy', 'sunny'],
}

# ── WEATHER CONDITION INFERENCE (from temperature/rainfall/humidity) ──
def _infer_weather(data: dict) -> str:
    rain = float(data.get('rainfall', 0))
    hum  = float(data.get('humidity', 60))
    if rain > 5 or hum > 80: return 'rainy'
    if hum > 60: return 'cloudy'
    return 'sunny'

# ── SEASON INFERENCE (from month or explicit) ─────────────────────────
def _infer_season(data: dict) -> str:
    s = str(data.get('season', '')).lower()
    if s in ['kharif', 'rabi']: return s
    m = data.get('month', time.localtime().tm_mon)
    return 'kharif' if int(m) in [6,7,8,9,10,11] else 'rabi'

# ── SAFE VALUE GETTER ─────────────────────────────────────────────────
def _safe(data: dict, key: str, valid: list, default: str) -> str:
    v = str(data.get(key, default)).lower().strip()
    return v if v in valid else default

class ModelRegistry:
    @classmethod
    def load(cls):
        global _BUNDLES
        models = {
            'pest':  'pest_model_final.pkl',
            'rec':   'recommendation_model_final.pkl',
            'cost':  'cost_model_final.pkl',
        }
        for key, fname in models.items():
            path = os.path.join(MODEL_DIR, fname)
            if not os.path.exists(path):
                log.warning(f"Model not found: {path}")
                continue
            _BUNDLES[key] = joblib.load(path)
            log.info(f"Loaded {key} model from {path}")
        return _BUNDLES

def _get(key):
    if key not in _BUNDLES:
        ModelRegistry.load()
    return _BUNDLES.get(key)

# ── MODEL 1: PEST PREDICTION ─────────────────────────────────────────
def _predict_pest(data: dict) -> dict:
    bundle = _get('pest')
    if not bundle: raise RuntimeError("pest_model not loaded")
    
    les, cat_cols = bundle['label_encoders'], bundle['cat_cols']
    cat_enc = []
    for col in cat_cols:
        le  = les[col]
        val = _safe(data, col, list(le.classes_), le.classes_[0])
        cat_enc.append(int(le.transform([val])[0]))

    temp  = float(data.get('temperature', 30.0))
    hum   = float(data.get('humidity', 65.0))
    rain  = float(data.get('rainfall', 10.0))
    wind  = float(data.get('wind_speed', 5.0))
    prev  = float(data.get('previous_pest_attack', 0))
    neigh = float(data.get('neighboring_alert', 0))
    sev_n = {'low':1,'medium':2,'high':3}.get(
        str(data.get('disease_severity','')).lower(), 2)

    num_raw = [temp, hum, rain, wind, prev, neigh,
               temp*hum, rain*wind, max(0,temp-30), sev_n, prev+neigh]
    num_sc  = bundle['scaler'].transform([num_raw])[0].tolist()
    X       = np.array(cat_enc + num_sc, dtype=np.float64).reshape(1,-1)

    model_to_use = bundle.get("pest_model_feedback") or bundle.get("model") or bundle.get("pest_model")
    if bundle.get("pest_model_feedback"):
        log.info("[INFERENCE] Using retrained pest_model_feedback")
    else:
        log.info("[INFERENCE] Using base pest_model (no feedback model yet)")
    
    proba   = model_to_use.predict_proba(X)[0]
    classes = bundle['target_le'].classes_
    pairs   = sorted(zip(classes, proba), key=lambda x: -x[1])

    return {
        'primary_pest': str(pairs[0][0]),
        'top3': [{'pest': str(c), 'probability': round(float(p),4), 'rank':i+1}
                 for i,(c,p) in enumerate(pairs[:3])],
        'all_probabilities': {str(c):round(float(p),4) for c,p in zip(classes,proba)}
    }

# ── MODEL 2: PESTICIDE RECOMMENDATION ───────────────────────────────
def _predict_recommendations(data: dict, pest: str) -> dict:
    bundle = _get('rec')
    if not bundle: raise RuntimeError("recommendation_model not loaded")
    
    les, cat_cols = bundle['label_encoders'], bundle['cat_cols']
    cat_enc = []
    for col in cat_cols:
        le  = les[col]
        val = pest if col == 'predicted_pest' else _safe(
            data, col, list(le.classes_), le.classes_[0])
        cat_enc.append(int(le.transform([val])[0]) if val in le.classes_ else 0)

    land_size = float(data.get('land_size', 1.0))
    budget    = float(data.get('farmer_budget', 5000.0))
    bpa       = float(data.get('previous_pest_attack', 0))
    large     = 1.0 if land_size > 5 else 0.0
    tight     = 1.0 if budget < 2000 else 0.0
    wc        = _infer_weather(data) if not data.get('weather_condition') else \
                _safe(data,'weather_condition',_VALID['weather_condition'],'sunny')
    rainy     = 1.0 if wc == 'rainy' else 0.0

    num_raw = [land_size, budget, bpa, large, tight, rainy]
    num_sc  = bundle['scaler'].transform([num_raw])[0].tolist()
    X       = np.array(cat_enc + num_sc, dtype=np.float64).reshape(1,-1)

    pnames = bundle['pesticide_names']
    crop   = _safe(data,'crop_name',_VALID['crop_name'],'cotton')
    seen, ranked = set(), []
    
    for rkey in ['rank_1','rank_2','rank_3']:
        proba    = bundle['models'][rkey].predict_proba(X)[0]
        best_idx = int(np.argmax(proba))
        pest_name= pnames[best_idx]
        if pest_name in seen: continue
        seen.add(pest_name)
        lk = bundle['pest_crop_lookup'].get((pest_name, crop), {})
        try:
            eff = float(bundle['eff_model'].predict(X)[0])
        except:
            eff = _COST_STATS.get(pest_name, {}).get('avg_eff', 0.75)
        
        ranked.append({
            'rank':               len(ranked)+1,
            'pesticide':          pest_name,
            'probability':        round(float(max(proba)), 4),
            'mix_ratio':          lk.get('mix_ratio', bundle['mix_ratios'].get(pest_name,'N/A')),
            'application_method': lk.get('application_method', bundle['app_methods'].get(pest_name,'spray')),
            'waiting_period':     lk.get('waiting_period_days', 14),
            'safety_level':       ('organic' if pest_name in bundle['organic_safe']
                                   else 'restricted' if pest_name in bundle['tn_restricted']
                                   else 'safe'),
            'estimated_cost':     round(_COST_STATS.get(pest_name,{}).get('avg_price',900)*
                                        float(data.get('land_size',1))*2.5, 2),
        })
    return {'top3': ranked}

# ── MODEL 3: COST / ROI ANALYSIS ─────────────────────────────────────
def _predict_cost_analysis(data: dict, recommendations: list) -> dict:
    bundle = _get('cost')
    if not bundle:
        return {'analyses': [], 'best_roi': 0}
    
    land_size  = float(data.get('land_size', 1.0))
    budget     = float(data.get('farmer_budget', 5000.0))
    pest_le    = bundle['pest_le']
    analyses   = []

    for rec in recommendations:
        pesticide = rec['pesticide']
        stats     = _COST_STATS.get(pesticide, _COST_STATS['neem_oil'])

        price_per_unit  = stats['avg_price']
        quantity_needed = land_size * 2.5
        total_cost      = price_per_unit * quantity_needed
        effectiveness   = stats['avg_eff']
        yield_before    = 200.0 * land_size
        yield_after     = yield_before + stats['avg_yield_gain'] * land_size

        # Encode pest
        p_val = pesticide if pesticide in pest_le.classes_ else 'neem_oil'
        pest_enc = int(pest_le.transform([p_val])[0])

        # Compute engineered features (EXACT ORDER from bundle['eng_feats'])
        yield_gain     = yield_after - yield_before
        yield_gain_pct = (yield_gain / max(yield_before, 1)) * 100
        budget_util    = total_cost / max(budget, 1)
        affordable     = 1.0 if total_cost <= budget else 0.0
        eng = [
            total_cost / max(land_size, 0.01),              # cost_per_acre
            yield_gain,                                       # yield_gain
            yield_gain_pct,                                   # yield_gain_pct
            budget_util,                                      # budget_util
            affordable,                                       # affordable
            price_per_unit / max(effectiveness, 0.01),       # price_per_eff
            (yield_gain * effectiveness) / max(total_cost, 1), # value_score
            budget - total_cost,                              # budget_surplus
            stats['avg_roi'] * effectiveness,                 # roi_adj
            yield_gain / max(total_cost, 1),                  # cost_eff
        ]

        # CRITICAL FIX: scaler was fitted on ALL 18 features (num_cols + eng_feats)
        # num_cols = [price_per_unit, land_size, quantity_needed, total_cost,
        #             farmer_budget, effectiveness_score, yield_before, yield_after]  (8)
        # + eng_feats (10) = 18 total features scaled together
        all_18 = [price_per_unit, land_size, quantity_needed, total_cost,
                  budget, effectiveness, yield_before, yield_after] + eng
        all_18_sc = bundle['scaler'].transform([all_18])[0].tolist()

        # Final feature vector: [pest_enc(1)] + [scaled_18] = 19
        X = np.array([pest_enc] + all_18_sc, dtype=np.float64).reshape(1,-1)

        try:
            model_to_use = bundle.get("roi_model_feedback") or bundle.get("roi_model")
            if bundle.get("roi_model_feedback"):
                log.info("[INFERENCE] Using retrained roi_model_feedback")
            else:
                log.info("[INFERENCE] Using base roi_model (no feedback model yet)")
            roi       = float(model_to_use.predict(X)[0])
            best_p    = float(bundle['best_model'].predict_proba(X)[0][1])
            is_best   = bool(best_p > 0.5)
        except Exception as e:
            log.warning(f"cost model predict error: {e}")
            roi, best_p, is_best = stats['avg_roi'], 0.5, False

        analyses.append({
            'pesticide':      pesticide,
            'predicted_roi':  round(roi, 3),
            'is_best_choice': is_best,
            'is_affordable':  affordable == 1.0,
            'estimated_cost': round(total_cost, 2),
            'yield_gain_est': round(yield_gain, 1),
            'budget_surplus': round(budget - total_cost, 2),
            'cost_per_acre':  round(total_cost / max(land_size, 0.01), 2),
        })

    best_roi = max((a['predicted_roi'] for a in analyses), default=0)
    return {'analyses': analyses, 'best_roi': round(best_roi, 3)}

# ── ADVICE GENERATOR ─────────────────────────────────────────────────
def _generate_advice(data, pest_result, rec_result, cost_result) -> dict:
    pest    = pest_result['primary_pest']
    top_rec = rec_result['top3'][0] if rec_result['top3'] else {}
    best    = next((a for a in cost_result['analyses'] if a.get('is_best_choice')), 
                   cost_result['analyses'][0] if cost_result['analyses'] else {})
    
    warnings = []
    if float(data.get('wind_speed', 0)) > 15:
        warnings.append("High wind speed — avoid spraying above 15 km/h")
    if float(data.get('temperature', 25)) > 35:
        warnings.append("High temperature — spray in early morning or evening")
    if float(data.get('neighboring_alert', 0)):
        warnings.append("Neighboring field alert — preventive treatment recommended")
    if top_rec.get('safety_level') == 'restricted':
        warnings.append(f"{top_rec['pesticide']} is TN-restricted — use with licensed operator")

    advice = (
        f"Based on your {data.get('crop_name','crop')} in {data.get('district','your district')}, "
        f"the primary threat is {pest.replace('_',' ')}. "
        f"Apply {top_rec.get('pesticide','').replace('_',' ')} at {top_rec.get('mix_ratio','N/A')} "
        f"using {top_rec.get('application_method','spray')} method. "
        f"Expected yield gain: {best.get('yield_gain_est', 0):.0f} kg. "
        f"Estimated ROI: {best.get('predicted_roi', 0)*100:.0f}%."
    )
    return {'text': advice, 'warnings': warnings}

# ── MASTER PIPELINE ───────────────────────────────────────────────────
def predict_api(data: dict) -> dict:
    t0 = time.time()

    # STEP 1 — Validate and clean inputs
    data, warnings = validate_and_clean(data)
    ok, issues     = is_valid_for_inference(data)
    if not ok:
        raise ValueError(f"Input validation failed: {issues}")

    # STEP 2 — Check cache before running models
    cached = get_cached(data)
    if cached:
        cached["served_from_cache"] = True
        return cached

    # STEP 3 — Normalize (existing code stays here)
    if not data.get("weather_condition"):
        data["weather_condition"] = _infer_weather(data)
    if not data.get("season") or data["season"] not in _VALID["season"]:
        data["season"] = _infer_season(data)

    # STEP 4 — Run models (existing calls stay here unchanged)
    pest_result = _predict_pest(data)
    rec_result  = _predict_recommendations(data, pest_result["primary_pest"])
    cost_result = _predict_cost_analysis(data, rec_result["top3"])
    advice      = _generate_advice(data, pest_result, rec_result, cost_result)

    result = {
        "pest_prediction":          pest_result,
        "pesticide_recommendation": rec_result,
        "cost_optimization":        cost_result,
        "advice":                   advice["text"],
        "warnings":                 advice["warnings"],
        "validation_warnings":      warnings,
        "served_from_cache":        False,
        "pipeline_latency_ms":      round((time.time() - t0) * 1000, 2),
        "model_versions":           {
            "pest":  "LGBMClassifier-600est",
            "rec":   "3xLGBMClassifier-600est",
            "cost":  "LGBMRegressor+LGBMClassifier-700est",
        },
    }

    # STEP 5 — Store in cache
    store_result(data, result)

    # STEP 6 — Log monitoring record (no probabilities here — 
    #           pass them from _predict_pest if available)
    log_prediction(
        prediction_id = data.get("prediction_id", "unknown"),
        input_data    = data,
        result        = result,
        latency_ms    = result["pipeline_latency_ms"],
    )

    return result
