from fastapi import APIRouter, File, UploadFile, Form
from typing import Optional
import os
import shutil

from app.services.ai_pipeline import ai_pipeline
from app.services.aggregation import aggregator

router = APIRouter()

TEMP_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "temp_frames")
os.makedirs(TEMP_DIR, exist_ok=True)

@router.post("/frames/submit")
async def submit_frame(
    device_id: str = Form(...),
    session_id: str = Form(...),
    frame_index: Optional[int] = Form(None),
    file: UploadFile = File(...)
):
    """
    ESP32 posts a captured frame here. We analyze it immediately and append it
    to the aggregator's session buffer. If it's the Nth frame, we return the
    aggregated consensus output. Otherwise we return a pending status.
    """
    
    file_path = os.path.join(TEMP_DIR, f"{session_id}_{frame_index}_{file.filename}")
    
    # Save the file temporarily
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
        
    try:
        # Run the backend AI inference step (Object Detection + Classification + Severity)
        frame_res = ai_pipeline.process_frame(file_path)
        
        # Push to multi-frame aggregator
        finalized_result = aggregator.add_frame_result(session_id, frame_res)
        
        status = {"status": "pending", "message": "Frame received, buffering."}
        
        # If aggregator finishes (it got required number of valid frames)
        if finalized_result:
            status = {"status": "complete", "result": finalized_result}
            
        return status

    finally:
        # Clean up temp frame
        if os.path.exists(file_path):
            os.remove(file_path)
