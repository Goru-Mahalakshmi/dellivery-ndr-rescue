"""Flask application factory for Dellivery NDR Rescue."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

# Allow running directly as `python backend/app.py`
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from flask import Flask, jsonify
from flask_cors import CORS

from backend import db
from backend.auth import seed_default_user
from backend.config import Config
from backend.pii import redact_for_log
from backend.routes import chat, eval_hooks, ops, webhooks
from backend.tms_client import TMSClient


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_for_log(record.msg)
        return True


def create_app(overrides: dict | None = None, tms_client: TMSClient | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if overrides:
        app.config.update(overrides)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for handler in logging.getLogger().handlers:
        handler.addFilter(RedactingFilter())

    CORS(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}})

    db.init_db(app.config["DATABASE_URL"])
    with app.app_context():
        seed_default_user(
            app.config["OPS_ADMIN_EMAIL"],
            app.config["OPS_ADMIN_PASSWORD"],
            app.config["OPS_ADMIN_NAME"],
        )

    app.extensions["tms_client"] = tms_client or TMSClient(base_url=app.config["TMS_BASE_URL"])

    @app.teardown_appcontext
    def remove_session(_exc=None):
        if db.SessionLocal is not None:
            db.SessionLocal.remove()

    app.register_blueprint(eval_hooks.bp)
    app.register_blueprint(webhooks.bp)
    app.register_blueprint(chat.bp)
    app.register_blueprint(ops.bp)

    @app.get("/")
    def index():
        return jsonify({
            "service": "Dellivery NDR Rescue API",
            "status": "ok",
            "health": "/api/health",
            "eval_hooks": bool(app.config["ENABLE_EVAL_HOOKS"]),
        })

    @app.get("/api/health")
    def health():
        return jsonify({"status": "ok", "eval_hooks": bool(app.config["ENABLE_EVAL_HOOKS"])})

    return app


if __name__ == "__main__":
    import os

    port = int(os.getenv("PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "false").lower() in ("1", "true", "yes")
    create_app().run(host="0.0.0.0", port=port, debug=debug, threaded=True, use_reloader=False)
