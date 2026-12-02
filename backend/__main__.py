"""Serve the app for daily use.

  .venv/bin/python -m backend          →  http://127.0.0.1:8000, this machine only
  .venv/bin/python -m backend --lan    →  also other devices on the network, with an access key
"""
import argparse
import secrets
import socket
from pathlib import Path

from waitress import serve

from backend import create_app

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
KEY_VAR = "LAN_ACCESS_KEY"


def lan_ip() -> str:
    """This machine's address on the local network (no packet is sent)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def access_key() -> str:
    """The LAN access key from .env, created there the first time so links and phone bookmarks keep working."""
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    for line in lines:
        if line.startswith(f"{KEY_VAR}=") and line.split("=", 1)[1].strip():
            return line.split("=", 1)[1].strip()
    key = secrets.token_urlsafe(18)
    with open(ENV_FILE, "a", encoding="utf-8") as f:
        f.write(f"\n# Devices on the LAN open the app with ?key=<this> once (scripts/serve-lan.sh)\n{KEY_VAR}={key}\n")
    ENV_FILE.chmod(0o600)
    return key


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lan", action="store_true", help="also answer other devices on the local network")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    if args.lan:
        key = access_key()
        print(f"Resume Builder on http://127.0.0.1:{args.port}")
        print(f"On other devices, open once:  http://{lan_ip()}:{args.port}/?key={key}")
        print("Anyone with that link can see and change your data. Use it on a network you trust; Ctrl+C stops it.")
        serve(create_app(lan_key=key), host="0.0.0.0", port=args.port, threads=8)
    else:
        print(f"Resume Builder on http://127.0.0.1:{args.port}")
        serve(create_app(), host="127.0.0.1", port=args.port, threads=8)
