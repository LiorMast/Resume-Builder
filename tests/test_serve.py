"""backend/__main__.py: serving the app for daily use. Offline: the server and the feed fetch are stand-ins."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

import backend.__main__ as serve
from backend import tunnel


@pytest.fixture
def calls(monkeypatch):
    calls = []
    monkeypatch.setattr(serve.feed, "start_refresh", lambda: calls.append("fetch"))
    monkeypatch.setattr(serve.worker, "kick", lambda: calls.append("queue"))
    return calls


def test_starting_the_server_fetches_the_job_feed_and_starts_the_queue(monkeypatch, calls):
    class Server:
        def run(self):
            calls.append("serve")
    monkeypatch.setattr(serve, "create_server", lambda app, **kw: Server())
    serve.run(object(), "127.0.0.1", 8000, ["Resume Builder on http://127.0.0.1:8000"])
    assert calls == ["fetch", "queue", "serve"]


def test_a_busy_port_starts_no_fetch(monkeypatch, calls):
    def busy(app, **kw):
        raise OSError(98, "Address already in use")
    monkeypatch.setattr(serve, "create_server", busy)
    with pytest.raises(SystemExit):
        serve.run(object(), "127.0.0.1", 8000, [])
    assert calls == []


def test_the_tunnel_opens_after_the_port_and_closes_with_the_app(monkeypatch, calls, capsys):
    app = SimpleNamespace(config={})

    @contextmanager
    def opened():
        calls.append("open")
        yield "https://calm-blue-sky.trycloudflare.com"
        calls.append("close")

    class Server:
        def run(self):
            assert app.config["TUNNEL_HOST"] == "calm-blue-sky.trycloudflare.com"  # known before the first request
            calls.append("serve")
    monkeypatch.setattr(serve, "create_server", lambda app, **kw: calls.append("bind") or Server())
    serve.run(app, "127.0.0.1", 8000, ["Local"], opened(), "s3cret")
    assert calls == ["bind", "open", "fetch", "queue", "serve", "close"]
    assert "https://calm-blue-sky.trycloudflare.com/?key=s3cret" in capsys.readouterr().out


def test_a_tunnel_that_does_not_open_stops_the_start(monkeypatch, calls):
    @contextmanager
    def broken():
        raise tunnel.TunnelError("cloudflared is not installed.")
        yield
    monkeypatch.setattr(serve, "create_server", lambda app, **kw: None)
    with pytest.raises(SystemExit, match="not installed"):
        serve.run(SimpleNamespace(config={}), "127.0.0.1", 8000, [], broken(), "s3cret")
    assert calls == []


@pytest.fixture
def cloudflared(tmp_path, monkeypatch):
    """Puts a stand-in on the PATH that prints these lines and then runs this shell command."""
    monkeypatch.setattr(tunnel, "_published", lambda host: True)

    def install(*lines, then="exec sleep 60"):
        program = tmp_path / "cloudflared"
        program.write_text("#!/bin/sh\ncat >&2 <<'END'\n" + "\n".join(lines) + f"\nEND\n{then}\n")
        program.chmod(0o755)
        monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    return install


def test_the_free_tunnel_gives_its_address_and_ends_with_the_app(cloudflared, monkeypatch):
    started = []
    popen = tunnel.subprocess.Popen
    monkeypatch.setattr(tunnel.subprocess, "Popen", lambda *a, **kw: started.append(popen(*a, **kw)) or started[0])
    looked_up = []
    monkeypatch.setattr(tunnel, "_published", lambda host: looked_up.append(host) or len(looked_up) > 1)
    monkeypatch.setattr(tunnel.time, "sleep", lambda s: None)
    cloudflared("INF Requesting new quick Tunnel on trycloudflare.com...",
                "INF |  https://calm-blue-sky.trycloudflare.com   |")
    with tunnel.cloudflare(8000) as address:
        assert address == "https://calm-blue-sky.trycloudflare.com"
        assert looked_up == ["calm-blue-sky.trycloudflare.com"] * 2  # only given out once its name exists
        assert "http://127.0.0.1:8000" in started[0].args and started[0].poll() is None
    assert started[0].poll() is not None


def test_a_refused_tunnel_says_what_cloudflared_said(cloudflared):
    cloudflared('ERR failed to request quick Tunnel: Post "https://api.trycloudflare.com/tunnel": EOF', then="exit 1")
    with pytest.raises(tunnel.TunnelError, match="failed to request quick Tunnel"):
        with tunnel.cloudflare(8000):
            pass


def test_a_missing_cloudflared_says_how_to_get_it(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(tunnel.TunnelError, match="cloudflared"):
        with tunnel.cloudflare(8000):
            pass


@pytest.mark.parametrize("given, tunnelled", [([], None), (["--tunnel"], "cloudflare"),
                                              (["--tunnel", "https://jobs.example.com"], "https://jobs.example.com")])
def test_the_tunnel_option(given, tunnelled):
    assert serve.options(given).tunnel == tunnelled


@pytest.mark.parametrize("address", ["ngrok", "http://jobs.example.com", "https://"])
def test_the_tunnel_option_takes_only_an_https_address(address, capsys):
    with pytest.raises(SystemExit):
        serve.options(["--tunnel", address])
    assert "https://" in capsys.readouterr().err


@pytest.mark.parametrize("argv, host, local", [
    ([], "127.0.0.1", "http://127.0.0.1:8000"), (["--lan"], "0.0.0.0", "http://127.0.0.1:8000"),
    (["--tunnel", "https://jobs.example.com"], "127.0.0.1", "http://127.0.0.1:8000/?key=s3cret"),
])
def test_this_machine_gets_the_key_only_when_it_needs_it(monkeypatch, argv, host, local):
    started = []
    monkeypatch.setattr(serve.sys, "argv", ["backend", *argv])
    monkeypatch.setattr(serve, "access_key", lambda: "s3cret")
    monkeypatch.setattr(serve, "run", lambda *a: started.append(a))
    serve.main()
    assert started[0][1] == host and f"Resume Builder on {local}" in started[0][3]
