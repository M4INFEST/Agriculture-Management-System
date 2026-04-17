import cv2
import numpy as np
import logging

# We will lazily load YOLO to avoid startup crashes if ultralytics isn't installed natively yet
try:
    from ultralytics import YOLO
    local_model = YOLO("yolov8n.pt") # Extremely fast edge model
except ImportError:
    local_model = None

logger = logging.getLogger(__name__)

def filter_blur(frame, threshold=80.0):
    """Reject instantly if camera moved too fast."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return cv2.Laplacian(gray, cv2.CV_64F).var() > threshold

def process_local_frame(frame_bytes):
    """Runs lightweight local YOLOv8 Nano processing."""
    np_arr = np.frombuffer(frame_bytes, np.uint8)
    frame = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
    
    if not filter_blur(frame):
        return {"status": "skipped", "reason": "blurry"}, frame
        
    local_result = {
        "source": "local_inference",
        "bounding_boxes": [],
        "confidence": 0.0,
        "new_object": False,
        "severity": 0.0
    }
    
    # REAL AI INFERENCE LOOP (YOLOv8n)
    if local_model is not None:
        results = local_model.predict(frame, conf=0.5, verbose=False)
        boxes = results[0].boxes
        
        if len(boxes) > 0:
            best_box = boxes[0] # Highest confidence box
            local_result["confidence"] = float(best_box.conf[0])
            local_result["bounding_boxes"] = best_box.xyxy.tolist()
            local_result["new_object"] = True
            
            # Simulated severity based on class index (for demo logic)
            cls_id = int(best_box.cls[0])
            if cls_id != 0: # Assuming 0 is 'healthy_leaf' in a custom weights file
                local_result["severity"] = 0.5 + (local_result["confidence"] * 0.4)
    else:
        # Fallback to simulate local inference if PyTorch environment isn't prepped
        logger.warning("Ultralytics not found. Simulating edge detection.")
        local_result["confidence"] = 0.85 
        local_result["new_object"] = True
        local_result["severity"] = 0.70 
    
    return local_result, frame
