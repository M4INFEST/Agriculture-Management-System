"""
FieldOS — AI Inference Server (Port 5001)
Receives images from main.py and returns disease detection results.
Run: python backend/server.py
"""

import os
import io
import json
import logging
from flask import Flask, jsonify, request
from flask_cors import CORS
from PIL import Image
from ultralytics import YOLO
import numpy as np

app    = Flask(__name__)
CORS(app)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = app.logger

# ── Load your model here ──────────────────────────────────────────────────────
# Example: model = torch.load('model.pth') or tf.keras.models.load_model(...)
MODEL = None

def load_model():
    global MODEL
    try:
        model_path = os.path.join(os.path.dirname(__file__), "..", "yolov8n.pt")
        if not os.path.exists(model_path):
            log.warning(f"[MODEL] yolov8n.pt not found at {model_path}. Using fallback path.")
            model_path = "yolov8n.pt"
            
        MODEL = YOLO(model_path)
        log.info(f"[MODEL] Real YOLOv8 model loaded from {model_path}")
    except Exception as e:
        log.error(f"[MODEL] Could not load real model: {e}. Using mock responses.")
        MODEL = None

def run_inference(image_bytes):
    """
    Run YOLOv8 inference on image bytes.
    """
    if MODEL is None:
        return {
            "top_class": "Mock Blight",
            "confidence": 0.50,
            "all_classes": [{"class": "Mock Blight", "confidence": 0.50}],
            "model": {"name": "Mock", "version": "fallback"}
        }

    try:
        # Convert bytes to PIL Image then to NumPy
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        
        # Run YOLO inference
        results = MODEL.predict(img, verbose=False)
        
        if not results or len(results) == 0:
            return {"top_class": "No Detection", "confidence": 0.0, "all_classes": []}

        # For detection models, we'll take the highest confidence box's class
        # If it's a classification model, results[0].probs will exist.
        res = results[0]
        
        if hasattr(res, 'probs') and res.probs is not None:
            # Classification logic
            top_idx = res.probs.top1
            top_conf = float(res.probs.top1conf)
            class_name = res.names[top_idx]
            all_classes = [{"class": res.names[i], "confidence": float(c)} 
                           for i, c in enumerate(res.probs.data)]
        else:
            # Detection logic fallback
            if len(res.boxes) > 0:
                # Take the first box as primary detection
                box = res.boxes[0]
                class_name = res.names[int(box.cls[0])]
                top_conf = float(box.conf[0])
                all_classes = [{"class": res.names[int(b.cls[0])], "confidence": float(b.conf[0])} 
                               for b in res.boxes]
            else:
                class_name = "Healthy/No Issue"
                top_conf = 0.95
                all_classes = [{"class": class_name, "confidence": top_conf}]

        return {
            "top_class": class_name,
            "confidence": top_conf,
            "all_classes": all_classes[:5], # Limit to top 5
            "model": {"name": "YOLOv8", "version": "8.0"}
        }
    except Exception as e:
        log.error(f"Inference processing error: {e}")
        raise e


# ─── Routes ───────────────────────────────────────────────────────────────────

@app.route('/health', methods=['GET'])
def health():
    """Health check — called by frontend and main.py to verify server is up."""
    return jsonify({
        "status":       "ok",
        "server":       "inference",
        "port":         5001,
        "model_loaded": MODEL is not None
    }), 200


@app.route('/predict', methods=['POST'])
def predict():
    """
    Accepts: multipart/form-data with field 'image' (jpg/png bytes)
    Returns: JSON with top_class, confidence, all_classes
    """
    if 'image' not in request.files:
        return jsonify({"error": "No image field in request"}), 400

    image_bytes = request.files['image'].read()
    if not image_bytes:
        return jsonify({"error": "Image file is empty"}), 400

    log.info(f"[PREDICT] Received image: {len(image_bytes)} bytes")

    try:
        result = run_inference(image_bytes)
        log.info(f"[PREDICT] Result: {result['top_class']} ({result['confidence']:.2%})")
        return jsonify(result), 200
    except Exception as e:
        log.error(f"[PREDICT] Inference failed: {e}")
        return jsonify({"error": f"Inference error: {str(e)}"}), 500


if __name__ == '__main__':
    load_model()
    app.run(host='0.0.0.0', port=5001, debug=False)
    # NOTE: Must be port 5001. main.py calls http://localhost:5001/predict
