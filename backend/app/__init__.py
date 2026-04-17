# -*- coding: utf-8 -*-
"""
FIELDOS — App Factory (v2.0)
==============================
Registers all new v2 blueprints onto the existing Flask app
from FieldOSFlaskServer. This injects new routes WITHOUT
modifying the existing main.py or breaking any existing routes.

Call register_v2_blueprints(app) from within main.py.
"""

import logging
from flask import Flask

log = logging.getLogger("fieldos.app")


def register_v2_blueprints(app: Flask):
    """
    Attach all v2 modular blueprints to an existing Flask app.
    This function is purely additive — existing routes untouched.
    """
    from app.auth.routes    import bp as auth_bp
    from app.session.routes import bp as session_bp
    from app.logging.routes import bp as logging_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(session_bp)
    app.register_blueprint(logging_bp)

    log.info("✅ v2 blueprints registered: /api/auth, /api/session, /api/logging")


def apply_v2_middleware(app: Flask, db):
    """
    Patch CORS headers to include new JWT + session headers.
    Called once after app creation.
    """
    @app.after_request
    def _v2_cors(response):
        response.headers["Access-Control-Allow-Origin"]  = "*"
        response.headers["Access-Control-Allow-Methods"] = \
            "GET, POST, PUT, DELETE, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = \
            ("Content-Type, Authorization, X-Session-Token, "
             "X-Session-ID, X-Device-ID, x-session-token")
        return response

    log.info("✅ v2 CORS middleware applied")


def init_v2(app: Flask, db_path: str = "field_data.db"):
    """
    Full v2 initialisation:
      1. Init FieldOSDatabase (creates new tables, runs migrations)
      2. Register blueprints
      3. Apply middleware patches
    Returns the FieldOSDatabase instance.
    """
    # This also runs the schema upgrade + migration on existing tables
    from core.database import get_db
    db = get_db(db_path)

    log.info("FieldOSDatabase v2 initialised: %s", db_path)
    log.info("Running legacy data migration …")
    counts = db.run_data_migration()
    for table, cnt in counts.items():
        if cnt > 0:
            log.info("  Migrated %d rows in %s", cnt, table)

    register_v2_blueprints(app)
    apply_v2_middleware(app, db)

    return db
