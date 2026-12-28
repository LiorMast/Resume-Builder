"""A free Cloudflare tunnel (a "quick tunnel"): an https address on the internet that leads to a port of this machine.
It needs the cloudflared program, but no account or domain. The address is a new one each time."""
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from collections import deque
from contextlib import contextmanager

import httpx

ADDRESS = re.compile(r"https://(?!api\.)[\w-]+\.trycloudflare\.com")  # its log also names the api. address it asks
NAMES = "https://1.1.1.1/dns-query"  # Cloudflare's name server
WAIT = 30  # seconds
DOWNLOADS = "https://developers.cloudflare.com/tunnel/downloads/"


class TunnelError(RuntimeError):
    """The tunnel can't be opened; the message says why."""


def _published(host: str) -> bool:
    """Whether the new name can be looked up already. This network's own name server isn't asked: it would remember a
    "no", and the link would stay dead here for minutes."""
    try:
        answer = httpx.get(NAMES, params={"name": host}, headers={"Accept": "application/dns-json"}, timeout=5)
        return bool(answer.json().get("Answer"))
    except (httpx.HTTPError, ValueError):
        return False


@contextmanager
def cloudflare(port: int):
    """The address that leads to `port`, for as long as the block runs."""
    program = shutil.which("cloudflared")
    if not program:
        raise TunnelError(f"The tunnel needs Cloudflare's cloudflared program, which is not installed: {DOWNLOADS}")
    print("Opening a Cloudflare tunnel (about 15 seconds)…", flush=True)
    # An own config file would take the place of the free tunnel.
    process = subprocess.Popen(
        [program, "tunnel", "--no-autoupdate", "--config", os.devnull, "--url", f"http://127.0.0.1:{port}"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    said, found = deque(maxlen=5), queue.Queue()

    def read():  # to the end: a full pipe would block it
        for line in process.stdout:
            said.append(line.strip())
            if match := ADDRESS.search(line):
                found.put(match[0])
        found.put("")  # it stopped

    threading.Thread(target=read, daemon=True).start()
    try:
        try:
            address = found.get(timeout=WAIT)
        except queue.Empty:
            address = ""
        if not address:
            raise TunnelError("Cloudflare gave no tunnel. The last lines of cloudflared:\n" + "\n".join(said))
        until = time.monotonic() + WAIT
        while not _published(address.removeprefix("https://")) and time.monotonic() < until:
            time.sleep(1)
        yield address
    finally:
        process.terminate()
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:  # it waits for open requests
            process.kill()
            process.wait()
