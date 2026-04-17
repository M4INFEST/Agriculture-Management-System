import json
import os
from typing import Dict, List
import datetime

KNOWLEDGE_BASE_PATH = os.path.join(os.path.dirname(__file__), '..', 'models', 'knowledge_base.json')

class KnowledgeBase:
    def __init__(self):
        self._db = {}
        self.load()
        
    def load(self):
        try:
            with open(KNOWLEDGE_BASE_PATH, 'r') as f:
                self._db = json.load(f)
        except Exception as e:
            print(f"Failed to load knowledge base: {e}")
            self._db = {}
            
    def get_info(self, disease_key: str):
        return self._db.get(disease_key, {
            "name": "Unknown",
            "pests": [],
            "recommendation": "Consult a local agronomist."
        })

class SessionAggregator:
    def __init__(self, required_frames: int = 5):
        self.sessions: Dict[str, List[dict]] = {}
        self.required_frames = required_frames
        self.kb = KnowledgeBase()
        
    def add_frame_result(self, session_id: str, result: dict) -> Dict:
        """
        Adds a frame analysis result. Returns the final aggregated result if we 
        hit `required_frames`, else returns None.
        """
        if session_id not in self.sessions:
            self.sessions[session_id] = []
            
        # Only add frames where leaf object was actually present
        if result.get("has_leaf", False):
            self.sessions[session_id].append(result)
            
        # Optional timeout or fixed frame count trigger
        if len(self.sessions[session_id]) >= self.required_frames:
            final_res = self._aggregate_and_finalize(session_id)
            # Memory cleanup
            del self.sessions[session_id]
            return final_res
        
        return None
        
    def _aggregate_and_finalize(self, session_id: str) -> Dict:
        frames = self.sessions[session_id]
        if not frames:
            return {"status": "error", "message": "No valid leaves detected in burst."}
            
        disease_counts = {}
        severity_accum = {}
        
        # Tally weighted votes
        for frm in frames:
            d = frm['disease']
            conf = frm['confidence']
            sev_pct = frm['severity_percent']
            
            if d not in disease_counts:
                disease_counts[d] = 0.0
                severity_accum[d] = []
            
            # Use confidence as a weight for the vote
            disease_counts[d] += conf
            severity_accum[d].append(sev_pct)
            
        # Find winner
        winning_disease = max(disease_counts, key=disease_counts.get)
        
        # Average severity of the winner
        avg_sev_pct = sum(severity_accum[winning_disease]) / len(severity_accum[winning_disease])
        
        # Decide narrative severity
        severity_label = "none"
        if winning_disease != "healthy":
            if avg_sev_pct < 25:
                severity_label = "mild"
            elif avg_sev_pct < 50:
                severity_label = "moderate"
            else:
                severity_label = "severe"
                
        # Resolve Knowledge base
        kb_info = self.kb.get_info(winning_disease)
        
        return {
            "session_id": session_id,
            "disease_code": winning_disease,
            "disease_name": kb_info["name"],
            "aggregated_confidence": round(disease_counts[winning_disease] / len(frames), 2),
            "severity": severity_label,
            "severity_percent": round(avg_sev_pct, 2),
            "pests": kb_info["pests"],
            "recommendation": kb_info["recommendation"],
            "timestamp": datetime.datetime.utcnow().isoformat() + "Z",
            "frames_analyzed": len(frames)
        }

# Global singleton component
aggregator = SessionAggregator(required_frames=5)
