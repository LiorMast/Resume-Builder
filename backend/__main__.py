"""Serve the app for daily use. Each start also fetches the job feed from the boards, in the background.

  .venv/bin/python -m backend          →  http://127.0.0.1:8000, this machine only
  .venv/bin/python -m backend --lan    →  also other devices on the network, with an access key
"""
import argparse
import secrets
import socket
import sys
from pathlib import Path

from waitress import create_server

from backend import create_app
from backend.feed import data as feed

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


def run(app, host: str, port: int, lines: list[str]) -> None:
    """Bind first, then print where to open the app and start fetching the job feed, so a busy port (Resume Builder
    already running) fails before any link is shown or a second fetch starts."""
    try:
        server = create_server(app, host=host, port=port, threads=8)
    except OSError as e:
        sys.exit(f"Can't use port {port}: {e.strerror}. Is Resume Builder already running? "
                 f"Stop it, or pick another port with --port.")
    print("\n".join([*lines, "Fetching the job feed in the background (the Feed page shows how far it got)."]),
          flush=True)
    feed.start_refresh()
    try:
        server.run()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lan", action="store_true", help="also answer other devices on the local network")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    local = f"Resume Builder on http://127.0.0.1:{args.port}"
    if args.lan:
        key = access_key()
        run(create_app(lan_key=key), "0.0.0.0", args.port, [
            local, f"On other devices, open once:  http://{lan_ip()}:{args.port}/?key={key}",
            "Anyone with that link can see and change your data. Use it on a network you trust; Ctrl+C stops it."])
    else:
        run(create_app(), "127.0.0.1", args.port, [local])
