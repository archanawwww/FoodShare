"""
Flask application factory for FoodShare.

Initializes configuration, SQLAlchemy database tables, Prometheus metrics,
blueprints, and clean JSON error handlers.
"""

import os
import time
from flask import Flask, jsonify, request
from sqlalchemy.exc import OperationalError
from werkzeug.exceptions import RequestEntityTooLarge

from app.config import Config
from app.metrics import register_metrics
from app.models import db
from app.routes import main_bp


def create_app(config_object=Config):
    """Create and configure the Flask application instance."""
    app = Flask(__name__)
    app.config.from_object(config_object)

    # Ensure upload directory exists before handling requests
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    # Initialize database extension
    db.init_app(app)

    # Register Prometheus request monitoring & /metrics endpoint
    register_metrics(app)

    # Register page and REST API routes
    app.register_blueprint(main_bp)

    # Friendly JSON error handler for oversized uploads (HTTP 413)
    @app.errorhandler(RequestEntityTooLarge)
    def handle_large_upload(_err):
        max_mb = app.config.get("MAX_UPLOAD_MB", 5)
        message = f"Uploaded file exceeds the {max_mb} MB size limit."
        if request.path.startswith("/api/"):
            return jsonify({"error": message}), 413
        return message, 413

    # Create database tables automatically on startup (with short retry for PostgreSQL boot)
    with app.app_context():
        is_postgres = str(app.config.get("SQLALCHEMY_DATABASE_URI", "")).startswith("postgresql")
        attempts = 5 if is_postgres and not app.config.get("TESTING") else 1
        for attempt in range(attempts):
            try:
                db.create_all()
                break
            except OperationalError:
                if attempt == attempts - 1:
                    raise
                time.sleep(1)

    return app
