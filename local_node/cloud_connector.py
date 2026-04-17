"""
Cloud Connector — Smart Frame Filtering + Base64 Packaging

Rules (configurable via env):
  - Only dispatch to cloud if severity > SEVERITY_THRESHOLD OR new_object detected
  - Compress frame to JPEG before Base64 encoding to minimize network payload
"""
import base64
import os

import cv2
import numpy as np

SEVERITY_THRESHOLD = float(os.environ.get("SEVERITY_THRESHOLD", "0.6"))


def should_send(local_result: dict) -> bool:
    """
    Smart filter: returns True only when the frame warrants expensive cloud GPU time.
    Prevents spamming the cloud with trivial / background frames.
    """
    severity = local_result.get("severity", 0.0)
    new_object = local_result.get("new_object", False)

    if severity > SEVERITY_THRESHOLD:
        return True
    if new_object and local_result.get("confidence", 0.0) > 0.75:
        return True
    return False


def package_for_cloud(frame: np.ndarray, local_result: dict) -> dict:
    """
    Encodes a CV2 frame to JPEG → Base64 string and bundles it with
    edge metadata so the Cloud GPU node has full context for deep reasoning.
    """
    # Compress to JPEG at 85% quality — reduces bandwidth by ~10x vs raw bytes
    success, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not success:
        raise ValueError("Frame encoding failed — cannot package for cloud.")

    frame_b64 = base64.b64encode(buffer).decode("utf-8")

    return {
        "frame_base64": frame_b64,
        "edge_metadata": {
            "severity": local_result.get("severity"),
            "confidence": local_result.get("confidence"),
            "bounding_boxes": local_result.get("bounding_boxes", []),
        },
    }
