"""The Flask app: the JSON API under /api and, when built, the React frontend.

Development:  .venv/bin/flask --app backend run --debug        (with `npm run dev` in frontend/)
Local use:    .venv/bin/python -m backend                       (serves frontend/dist on 127.0.0.1:8000)
"""
from __future__ import annotations

import logging
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from tools.llm import load_env_file

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "frontend" / "dist"
LOCAL_NAMES = {"127.0.0.1", "localhost", "::1"}
BODY_TYPES = {"application/json", "multipart/form-data"}
log = logging.getLogger(__name__)


def _hostname(netloc: str) -> str:
    return urlsplit(f"//{netloc}").hostname or ""


def create_app() -> Flask:
    load_env_file(ROOT / ".env")
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024  # screenshots
    app.json.sort_keys = False

    @app.before_request
    def local_only():
        """Personal data and no login: only this machine may talk to the app (also blocks DNS rebinding and
        cross-site form posts)."""
        if _hostname(request.host) not in LOCAL_NAMES:
            return jsonify(error="This app only answers on localhost."), 403
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            origin = request.headers.get("Origin")
            if origin and _hostname(urlsplit(origin).netloc) not in LOCAL_NAMES:
                return jsonify(error="Requests from other sites are not allowed."), 403
            if request.content_length and request.mimetype not in BODY_TYPES:
                return jsonify(error="Send JSON or a file upload."), 415

    @app.errorhandler(HTTPException)
    def http_error(e: HTTPException):
        if request.path.startswith("/api/"):
            return jsonify(error=e.description), e.code
        return e

    @app.errorhandler(Exception)
    def server_error(e: Exception):
        log.exception("unhandled error")
        return jsonify(error=f"Something went wrong: {e}"), 500

    from backend import cli
    from backend.api import bp
    app.register_blueprint(bp)
    cli.register(app)

    @app.get("/", defaults={"path": ""})
    @app.get("/<path:path>")
    def frontend(path: str):
        """The built React app; any path it does not have a file for is one of its own pages."""
        if path.startswith("api/"):
            return jsonify(error="Not found."), 404
        if not DIST.is_dir():
            return "The frontend is not built yet: run `npm run build` in frontend/ (or use `npm run dev`).", 404
        if path and (DIST / path).is_file():
            return send_from_directory(DIST, path)
        return send_from_directory(DIST, "index.html")

    return app
