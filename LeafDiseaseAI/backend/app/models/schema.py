from pydantic import BaseModel
from typing import List, Optional

class KnowledgeEntry(BaseModel):
    name: str
    pests: List[str]
    recommendation: str

class StreamFrameRequest(BaseModel):
    device_id: str
    session_id: str
    # Note: image will be sent as multipart form data usually, so this might not be strictly JSON
    
class FrameAnalysisResult(BaseModel):
    disease: str
    confidence: float
    severity: str
    severity_percent: float
    pests: List[str]
    recommendation: str
    timestamp: str
