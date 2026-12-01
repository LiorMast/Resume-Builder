"""The Flask app: the JSON API under /api and, when built, the React frontend.

Development:  .venv/bin/flask --app backend run --debug        (with `npm run dev` in frontend/)
Local use:    .venv/bin/python -m backend                       (serves frontend/dist on 127.0.0.1:8000)
"""
from __future__ import annotations

from pathlib import Path

from flask import Flask

from tools.llm import load_env_file

ROOT = Path(__file__).resolve().parent.parent


def create_app() -> Flask:
    load_env_file(ROOT / ".env")
    app = Flask(__name__)

    from backend import cli
    cli.register(app)
    return app
