"""Serve the app for daily use. Each start also fetches the job feed from the boards and goes on with the applications
still waiting to be sent, both in the background.

  .venv/bin/python -m backend          →  http://127.0.0.1:8000, this machine only
  .venv/bin/python -m backend --lan    →  also other devices on the network, with an access key
  .venv/bin/python -m backend --tunnel →  also from anywhere, through a free Cloudflare tunnel, with an access key
"""
import argparse
import secrets
import signal
import socket
import sys
from contextlib import nullcontext
from pathlib import Path
from urllib.parse import urlsplit

from waitress import create_server

from backend import create_app
from backend.apply import worker
from backend.feed import data as feed
from backend.tunnel import TunnelError, cloudflare

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
KEY_VAR = "LAN_ACCESS_KEY"
FREE_TUNNEL = "cloudflare"


def lan_ip() -> str:
    """This machine's address on the local network (no packet is sent)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def access_key() -> str:
    """The access key from .env, created there the first time so links and phone bookmarks keep working."""
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    for line in lines:
        if line.startswith(f"{KEY_VAR}=") and line.split("=", 1)[1].strip():
            return line.split("=", 1)[1].strip()
    key = secrets.token_urlsafe(18)
    with open(ENV_FILE, "a", encoding="utf-8") as f:
        f.write(f"\n# Other devices open the app with ?key=<this> once (python -m backend --help)\n{KEY_VAR}={key}\n")
    ENV_FILE.chmod(0o600)
    return key


def run(app, host: str, port: int, lines: list[str], tunnel=nullcontext(), key: str = "") -> None:
    """Bind first, then open the tunnel (a block that gives its address), print where to open the app, start fetching
    the job feed and start the send queue, so a busy port (Resume Builder already running) fails before any link is
    shown or a second fetch or queue starts."""
    try:
        server = create_server(app, host=host, port=port, threads=8)
    except OSError as e:
        sys.exit(f"Can't use port {port}: {e.strerror}. Is Resume Builder already running? "
                 f"Stop it, or pick another port with --port.")
    try:
        with tunnel as address:
            if address:
                app.config["TUNNEL_HOST"] = urlsplit(address).hostname
                lines = [*lines, f"From anywhere, open once:  {address}/?key={key}"]
            print("\n".join([*lines, "Fetching the job feed in the background (the Feed page shows how far it got)."]),
                  flush=True)
            feed.start_refresh()
            worker.kick()
            server.run()
    except TunnelError as e:
        sys.exit(str(e))
    except KeyboardInterrupt:
        pass


def options(argv: list[str] | None = None) -> argparse.Namespace:
    def tunnel(text: str) -> str:
        if text == FREE_TUNNEL:
            return text
        parts = urlsplit(text)
        if parts.scheme != "https" or not parts.hostname:
            raise argparse.ArgumentTypeError(f"'{text}' is not an https:// address")
        return f"https://{parts.netloc}"

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lan", action="store_true", help="also answer other devices on the local network")
    ap.add_argument("--tunnel", nargs="?", const=FREE_TUNNEL, type=tunnel, metavar="ADDRESS",
                    help="also answer from the internet, through a free Cloudflare tunnel, or through a tunnel you run "
                         "yourself (Tailscale, ngrok, your own domain) when given its https:// address")
    ap.add_argument("--port", type=int, default=8000)
    return ap.parse_args(argv)


def main() -> None:
    args = options()
    local = f"http://127.0.0.1:{args.port}"
    if not args.lan and not args.tunnel:
        return run(create_app(), "127.0.0.1", args.port, [f"Resume Builder on {local}"])
    key = access_key()
    lines = ["Anyone with a link below can see and change your data, so keep it to yourself. Ctrl+C stops the app.",
             # With a tunnel this machine needs the key too: what comes through it looks like it came from here.
             f"Resume Builder on {local}" + (f"/?key={key}" if args.tunnel else "")]
    if args.lan:
        lines.append(f"On a network you trust, open once:  http://{lan_ip()}:{args.port}/?key={key}")
    tunnel = cloudflare(args.port) if args.tunnel == FREE_TUNNEL else nullcontext(args.tunnel)
    run(create_app(lan_key=key), "0.0.0.0" if args.lan else "127.0.0.1", args.port, lines, tunnel, key)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())  # so that being stopped closes the tunnel too
    main()
