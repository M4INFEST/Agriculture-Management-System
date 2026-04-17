from celery import Celery
import redis
import cv2
import numpy as np
import base64
import json
import logging
import os

logger = logging.getLogger(__name__)

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")

# Initialize Celery app
celery_app = Celery(
    "cloud_worker",
    broker=REDIS_URL,
    backend=REDIS_URL
)

# Connect to Redis for Pub/Sub (Event-Driven Updates to Local Node)
redis_client = redis.Redis.from_url(REDIS_URL)

celery_app.conf.task_routes = {
    "cloud_node.worker.process_cloud_frame_task": {"queue": "gpu_heavy"},
}

def decode_frame(frame_base64):
    """Decompress the network payload back into a CV2 frame."""
    encoded_data = frame_base64.encode('utf-8')
    np_arr = np.frombuffer(base64.b64decode(encoded_data), np.uint8)
    return cv2.imdecode(np_arr, cv2.IMREAD_COLOR)

@celery_app.task(bind=True, name="cloud_node.worker.process_cloud_frame_task")
def process_cloud_frame_task(self, frame_base64: str):
    """Heavy AI Pipeline worker for single anomalous frames."""
    logger.info("GPU Worker received an anomalous frame. Starting pipeline.")
    
    try:
        from cloud_node.video_disease_analyzer import EliteCloudAnalyzer
        frame = decode_frame(frame_base64)
        
        analyzer = EliteCloudAnalyzer()
        result_json = analyzer.analyze_frame_pipeline(frame)
        
        # 🔥 EVENT-BASED RESPONSE: Push immediately to Local Node UI via Pub/Sub
        redis_client.publish("ai_results", json.dumps(result_json))
        
        logger.info(f"Published Result to Local Node. Disease: {result_json.get('disease')}")
        return result_json
        
    except Exception as e:
        logger.error(f"Cloud Worker failed: {e}")
        error_res = {"status": "failed", "error": str(e)}
        redis_client.publish("ai_results", json.dumps(error_res))
        return error_res
