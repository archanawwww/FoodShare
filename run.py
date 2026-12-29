"""
Application entry point for local development and Gunicorn production server.

Local run:
    python run.py
Production run (Docker / Gunicorn):
    gunicorn --bind 0.0.0.0:5000 --workers 1 --threads 4 run:app
"""

import os
from app import create_app

app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5001"))
    debug = os.environ.get("FLASK_ENV") == "development"
    app.run(host="0.0.0.0", port=port, debug=debug)
