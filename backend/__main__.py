"""Serve the app for daily use: .venv/bin/python -m backend  →  http://127.0.0.1:8000"""
from waitress import serve

from backend import create_app

if __name__ == "__main__":
    print("Resume Builder on http://127.0.0.1:8000")
    serve(create_app(), host="127.0.0.1", port=8000, threads=8)
