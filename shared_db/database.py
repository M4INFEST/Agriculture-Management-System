import os
import logging
from supabase import create_client, Client
from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime
from sqlalchemy.orm import declarative_base, sessionmaker
import datetime

logger = logging.getLogger(__name__)

# ---------------------------------------------------------
# 1. SUPABASE (UI Metadata, Auth, Edge Lightweight State)
# ---------------------------------------------------------
SUPABASE_URL = os.environ.get("SUPABASE_URL", "https://your-project.supabase.co")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "your-anon-key")

try:
    supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
    logger.info("Supabase client initialized natively.")
except Exception as e:
    logger.warning(f"Supabase init failed (Keys missing?): {e}")

# ---------------------------------------------------------
# 2. POSTGRESQL (Heavy AI Time-Series Logs / Heatmap Data)
# ---------------------------------------------------------
# Using SQLite fallback for immediate Edge Node demonstration purposes
POSTGRES_URL = os.environ.get("POSTGRES_URL", "sqlite:///./local_edge_logs.db")

engine = create_engine(POSTGRES_URL, connect_args={"check_same_thread": False} if "sqlite" in POSTGRES_URL else {})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

class AI_Detection_Log(Base):
    """
    Core PostgreSQL schema tracking all anomalies across the fields.
    Crucial for TimeSformer / Temporal tracking of disease spread.
    """
    __tablename__ = "ai_detections"
    
    id = Column(Integer, primary_key=True, index=True)
    plant_id = Column(Integer, index=True)
    disease = Column(String, index=True)
    confidence = Column(Float)
    severity = Column(Float)
    affected_area = Column(String)
    
    # CRITICAL: Indexed timestamp for ultra-fast time-series queries (e.g., Live Dashboard)
    timestamp = Column(DateTime, default=datetime.datetime.utcnow, index=True) 

# Auto-generate schema (In strict production, use Alembic migrations instead)
Base.metadata.create_all(bind=engine)

def push_to_supabase(table: str, data: dict):
    """Utility to sync critical alerts directly to User UI across Supabase."""
    try:
        res = supabase.table(table).insert(data).execute()
        return res.data
    except Exception as e:
        logger.error(f"Supabase push failed: {e}")
        return None
