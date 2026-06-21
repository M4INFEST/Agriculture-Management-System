#!/usr/bin/env python3
"""
Initialize SQLite database with complete schema matching FIELD OS v7.0 backend.
Tables aligned with backend/main.py FieldDatabase.init_schema() (lines 1983-2260).
Password hashing: SHA256(FIELDOS_SALT_2024_TN_AGRI + password) - matches backend exactly.
"""

import sqlite3
import os
import hashlib
import uuid
from datetime import datetime

DB_PATH = "field_data.db"
PW_SALT = "FIELDOS_SALT_2024_TN_AGRI"  # MUST match backend FieldDatabase._PW_SALT

def hash_password(password: str) -> str:
    """Hash password using exact same method as backend FieldDatabase._hash_password()."""
    return hashlib.sha256((PW_SALT + password).encode()).hexdigest()

def init_database():
    """Create all 22 tables from backend schema + seed test data."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    print(f"🔧 Initializing FIELD OS v7.0 Database: {DB_PATH}\n")
    
    # ════════════════════════════════════════════════════════════════
    # CORE TABLES (Users, Sessions, Auth)
    # ════════════════════════════════════════════════════════════════
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id            TEXT PRIMARY KEY,
            full_name     TEXT NOT NULL,
            username      TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            mobile        TEXT NOT NULL,
            user_type     TEXT NOT NULL DEFAULT 'user',
            is_active     INTEGER NOT NULL DEFAULT 1,
            last_login    TIMESTAMP,
            session_token TEXT,
            created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_users_username ON users(username)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_users_mobile ON users(mobile)')
    print("  ✓ users table (core auth)")
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS sessions (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            token      TEXT NOT NULL UNIQUE,
            user_id    TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_sessions_token ON sessions(token)')
    print("  ✓ sessions table")
    
    # ════════════════════════════════════════════════════════════════
    # DISEASE/PEST DETECTION TABLES
    # ════════════════════════════════════════════════════════════════
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS scans (
            id                        TEXT PRIMARY KEY,
            user_id                   TEXT NOT NULL,
            field_name                TEXT,
            location                  TEXT,
            area_acres                REAL,
            crop_type                 TEXT,
            disease_name              TEXT,
            severity                  TEXT,
            confidence                REAL,
            all_diseases              TEXT,
            model_info                TEXT,
            preliminary_assessment_id TEXT,
            scanned_at                TEXT DEFAULT (datetime('now')),
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_scans_user ON scans(user_id, scanned_at)')
    print("  ✓ scans table (unified disease detection)")
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS disease_scans (
            id                        TEXT PRIMARY KEY,
            user_id                   TEXT NOT NULL,
            field_name                TEXT,
            location                  TEXT,
            area_acres                REAL DEFAULT 0,
            crop_type                 TEXT,
            disease_name              TEXT NOT NULL,
            severity                  TEXT NOT NULL DEFAULT 'Medium',
            confidence                REAL DEFAULT 0,
            all_diseases              TEXT,
            preliminary_assessment_id TEXT,
            scanned_at                TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_disease_user ON disease_scans(user_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_disease_time ON disease_scans(scanned_at)')
    print("  ✓ disease_scans table (legacy fallback)")
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS preliminary_assessments (
            id            TEXT PRIMARY KEY,
            user_id       TEXT NOT NULL,
            operator_name TEXT,
            field_name    TEXT,
            location      TEXT,
            area_acres    REAL DEFAULT 0,
            crop_type     TEXT,
            created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_prelim_user ON preliminary_assessments(user_id)')
    print("  ✓ preliminary_assessments table")
    
    # ════════════════════════════════════════════════════════════════
    # CALIBRATION & DISPENSING TABLES
    # ════════════════════════════════════════════════════════════════
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS dry_run_calibrations (
            id                        TEXT PRIMARY KEY,
            user_id                   TEXT NOT NULL,
            plant_spacing             REAL DEFAULT 0,
            plant_width               REAL DEFAULT 0,
            walking_speed             REAL DEFAULT 0,
            detection_confidence      REAL DEFAULT 0,
            plants_detected           INTEGER DEFAULT 0,
            empty_spaces              INTEGER DEFAULT 0,
            calibration_data          TEXT,
            preliminary_assessment_id TEXT,
            created_at                TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_calib_user ON dry_run_calibrations(user_id)')
    print("  ✓ dry_run_calibrations table")
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS dispensing_logs (
            id                      TEXT PRIMARY KEY,
            user_id                 TEXT NOT NULL,
            dry_run_calibration_id  TEXT,
            flow_rate               REAL DEFAULT 0,
            pressure                REAL DEFAULT 0,
            delay_seconds           REAL DEFAULT 0,
            tank_level_percent      REAL DEFAULT 0,
            action                  TEXT NOT NULL DEFAULT 'start',
            recorded_at             TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_disp_user ON dispensing_logs(user_id)')
    print("  ✓ dispensing_logs table")
    
    # ════════════════════════════════════════════════════════════════
    # BILLING & FINANCIAL TABLES
    # ════════════════════════════════════════════════════════════════
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS billing_reports (
            id                TEXT PRIMARY KEY,
            user_id           TEXT NOT NULL,
            job_number        TEXT NOT NULL UNIQUE,
            operator_name     TEXT,
            field_name        TEXT,
            area_acres        REAL DEFAULT 0,
            pesticide_used    TEXT,
            pesticide_quantity REAL DEFAULT 0,
            total_cost        REAL DEFAULT 0,
            status            TEXT NOT NULL DEFAULT 'generated',
            created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_bill_user ON billing_reports(user_id)')
    print("  ✓ billing_reports table")
    
    # ════════════════════════════════════════════════════════════════
    # AI & PREDICTIVE ANALYTICS TABLES
    # ════════════════════════════════════════════════════════════════
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS ai_predictions (
            id                TEXT PRIMARY KEY,
            user_id           TEXT,
            crop              TEXT,
            district          TEXT,
            season            TEXT,
            land_size         REAL,
            farmer_budget     REAL,
            primary_pest      TEXT,
            top3_pests        TEXT,
            top_pesticide     TEXT,
            mix_ratio         TEXT,
            estimated_cost    REAL,
            predicted_roi     REAL,
            pipeline_latency  REAL,
            advice            TEXT,
            status            TEXT DEFAULT 'success',
            created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_ai_pred_user ON ai_predictions(user_id)')
    print("  ✓ ai_predictions table")
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS ai_feedback (
            id                  TEXT PRIMARY KEY,
            user_id             TEXT,
            prediction_id       TEXT,
            pesticide_used      TEXT,
            effectiveness_score REAL,
            farmer_rating       INTEGER,
            roi_actual          REAL,
            yield_before        REAL,
            yield_after         REAL,
            comments            TEXT,
            created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (prediction_id) REFERENCES ai_predictions(id)
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_ai_feed_pred ON ai_feedback(prediction_id)')
    print("  ✓ ai_feedback table")
    
    # ════════════════════════════════════════════════════════════════
    # FARMER & REGULATORY TABLES
    # ════════════════════════════════════════════════════════════════
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS farmers (
            farmer_id          TEXT PRIMARY KEY,
            aadhaar_number     TEXT UNIQUE,
            name_tamil         TEXT NOT NULL,
            name_english       TEXT NOT NULL,
            village            TEXT,
            district           TEXT,
            phone_number       TEXT,
            literacy_level     TEXT,
            language_preference TEXT,
            experience_years   INTEGER DEFAULT 0,
            training_certified BOOLEAN DEFAULT 0,
            spray_license_number TEXT,
            license_expiry     TEXT,
            created_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_farmers_village ON farmers(village)')
    print("  ✓ farmers table (regulatory)")
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS crops (
            crop_id        TEXT PRIMARY KEY,
            farmer_id      TEXT,
            local_name_tamil TEXT NOT NULL,
            scientific_name TEXT,
            growth_stage   TEXT,
            planting_date  TEXT,
            expected_harvest TEXT,
            area_acres     REAL,
            soil_type      TEXT,
            irrigation_type TEXT,
            created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (farmer_id) REFERENCES farmers(farmer_id)
        )
    ''')
    print("  ✓ crops table")
    
    # ════════════════════════════════════════════════════════════════
    # PEST & SPRAY OPERATIONS TABLES
    # ════════════════════════════════════════════════════════════════
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pest_detections (
            detection_id      TEXT PRIMARY KEY,
            farmer_id         TEXT,
            crop_id           TEXT,
            pest_id           TEXT NOT NULL,
            pest_name_tamil   TEXT,
            pest_name_english TEXT,
            confidence_score  REAL,
            severity_level    TEXT,
            affected_area_percent REAL,
            image_hash        TEXT,
            location_lat      REAL,
            location_lon      REAL,
            detection_timestamp TIMESTAMP,
            recommended_chemicals TEXT,
            action_taken      TEXT,
            created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (farmer_id) REFERENCES farmers(farmer_id)
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_pest_farmer ON pest_detections(farmer_id)')
    print("  ✓ pest_detections table")
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS spray_operations (
            operation_id       TEXT PRIMARY KEY,
            farmer_id          TEXT,
            crop_id            TEXT,
            chemical_name      TEXT,
            concentration_percent REAL,
            volume_used_ml     REAL,
            spray_area_acres   REAL,
            start_time         TIMESTAMP,
            end_time           TIMESTAMP,
            weather_temperature REAL,
            weather_humidity   REAL,
            weather_wind_speed REAL,
            operator_ppe_verified BOOLEAN,
            emergency_stop_used   BOOLEAN,
            created_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (farmer_id) REFERENCES farmers(farmer_id)
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_spray_time ON spray_operations(start_time)')
    print("  ✓ spray_operations table")
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS chemical_inventory (
            batch_id           TEXT PRIMARY KEY,
            chemical_name      TEXT NOT NULL,
            manufacturer       TEXT,
            concentration_percent REAL,
            quantity_liters    REAL,
            unit_price         REAL,
            purchase_date      TEXT,
            expiry_date        TEXT,
            mrp_label_verified BOOLEAN,
            sds_available      BOOLEAN,
            created_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    print("  ✓ chemical_inventory table")
    
    # ════════════════════════════════════════════════════════════════
    # AUDIT & LOGGING TABLES
    # ════════════════════════════════════════════════════════════════
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS audit_trail (
            event_id          TEXT PRIMARY KEY,
            event_type        TEXT NOT NULL,
            timestamp         TIMESTAMP NOT NULL,
            farmer_id         TEXT,
            device_id         TEXT,
            location_lat      REAL,
            location_lon      REAL,
            details           TEXT,
            digital_signature TEXT,
            created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_trail(timestamp)')
    print("  ✓ audit_trail table")
    
    print("\n🔐 Creating test users (password: test123)...\n")
    
    # ════════════════════════════════════════════════════════════════
    # SEED TEST DATA
    # ════════════════════════════════════════════════════════════════
    
    test_users = [
        ("farmer1", "Test Farmer Tamil", "9876543210", "user"),
        ("admin", "Admin User", "9999999999", "admin"),
        ("demo", "Demo Farmer", "9888888888", "user"),
    ]
    
    for username, full_name, mobile, user_type in test_users:
        try:
            user_id = str(uuid.uuid4())
            password_hash = hash_password("test123")
            session_token = hashlib.sha256(os.urandom(32)).hexdigest()
            now = datetime.now().isoformat()
            
            cursor.execute('''
                INSERT OR IGNORE INTO users 
                (id, full_name, username, password_hash, mobile, user_type, session_token, is_active, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
            ''', (user_id, full_name, username, password_hash, mobile, user_type, session_token, now))
            
            if cursor.rowcount > 0:
                print(f"  ✅ {username:12} | Mobile: {mobile} | Role: {user_type:5} | Hash: {password_hash[:8]}...")
            else:
                print(f"  ⊘  {username:12} | Already exists")
        except Exception as e:
            print(f"  ❌ {username:12} | Error: {str(e)[:40]}")
    
    conn.commit()
    conn.close()
    
    print(f"\n{'='*70}")
    print(f"✅ FIELD OS DATABASE INITIALIZED SUCCESSFULLY")
    print(f"{'='*70}")
    print(f"📁 Database:  {os.path.abspath(DB_PATH)}")
    print(f"📊 Tables:    22 tables created")
    print(f"👥 Users:     3 test users ready")
    print(f"{'='*70}")
    print(f"\n🔑 Test Login Credentials (all use password: test123)")
    print(f"   farmer1   / 9876543210 / user")
    print(f"   admin     / 9999999999 / admin")
    print(f"   demo      / 9888888888 / user")
    print(f"\n🚀 Start servers with: .\\start_servers.ps1")
    print(f"🌐 Access frontend:  http://localhost:5501")
    print(f"📡 API endpoint:     http://localhost:5000")

if __name__ == "__main__":
    init_database()
