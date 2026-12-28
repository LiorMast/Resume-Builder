"""The Flask app: the JSON API under /api and, when built, the React frontend.

Development:  .venv/bin/flask --app backend run --debug        (with `npm run dev` in frontend/)
Local use:    .venv/bin/python -m backend                       (serves frontend/dist on 127.0.0.1:8000)
On the LAN:   scripts/serve-lan.sh                              (other devices need the access key it prints)
Anywhere:     .venv/bin/python -m backend --tunnel              (through a tunnel; every device needs the key)
"""
from __future__ import annotations

import hmac
import ipaddress
import logging
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, jsonify, redirect, request, send_from_directory
from werkzeug.exceptions import HTTPException

from tools.llm import load_env_file

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "frontend" / "dist"
LOCAL_NAMES = {"127.0.0.1", "localhost", "::1"}
BODY_TYPES = {"application/json", "multipart/form-data"}
KEY_COOKIE = "rb_key"
log = logging.getLogger(__name__)


def _hostname(netloc: str) -> str:
    return urlsplit(f"//{netloc}").hostname or ""


def _is_ip(name: str) -> bool:
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return False


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def _from_this_machine() -> bool:
    return (request.remote_addr or "") in ("127.0.0.1", "::1")


def create_app(lan_key: str | None = None) -> Flask:
    """With `lan_key`, other devices may use the app once they show that key (?key=… once, then a cookie). Without it,
    only this machine may. `app.config["TUNNEL_HOST"]` names the tunnel's address while one leads here."""
    load_env_file(ROOT / ".env")
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024  # screenshots
    app.config["TUNNEL_HOST"] = None
    app.json.sort_keys = False

    def allowed_host(name: str) -> bool:
        # Names other than localhost and the tunnel's are refused even on the LAN: that is what blocks DNS rebinding.
        return name in LOCAL_NAMES or (lan_key is not None and (_is_ip(name) or name == app.config["TUNNEL_HOST"]))

    @app.before_request
    def guard():
        """Personal data and no login: only this machine, or devices holding the key, may use the app (also blocks DNS
        rebinding and cross-site form posts). A tunnel's requests come from this machine as well, so while there is one
        everybody needs the key."""
        host, tunnel = _hostname(request.host), app.config["TUNNEL_HOST"]
        if not allowed_host(host):
            return jsonify(error="Open the app by its address (localhost or an IP)."), 403
        if lan_key is not None and (tunnel or not _from_this_machine()):
            given = request.args.get("key")
            if given is not None and _same(given, lan_key):
                resp = redirect(request.path)  # drop the key from the address bar and history
                resp.set_cookie(KEY_COOKIE, lan_key, max_age=365 * 24 * 3600, httponly=True, samesite="Strict",
                                secure=host == tunnel)
                return resp
            if not _same(request.cookies.get(KEY_COOKIE, ""), lan_key):
                return jsonify(error="Open the link with the access key that the server printed."), 401
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            origin = request.headers.get("Origin")
            if origin and urlsplit(origin).netloc != request.host and \
                    _hostname(urlsplit(origin).netloc) not in LOCAL_NAMES:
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
