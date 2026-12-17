"""backend/__main__.py: serving the app for daily use. Offline: the server and the feed fetch are stand-ins."""
import pytest

import backend.__main__ as serve


@pytest.fixture
def calls(monkeypatch):
    calls = []
    monkeypatch.setattr(serve.feed, "start_refresh", lambda: calls.append("fetch"))
    return calls


def test_starting_the_server_fetches_the_job_feed(monkeypatch, calls):
    class Server:
        def run(self):
            calls.append("serve")
    monkeypatch.setattr(serve, "create_server", lambda app, **kw: Server())
    serve.run(object(), "127.0.0.1", 8000, ["Resume Builder on http://127.0.0.1:8000"])
    assert calls == ["fetch", "serve"]


def test_a_busy_port_starts_no_fetch(monkeypatch, calls):
    def busy(app, **kw):
        raise OSError(98, "Address already in use")
    monkeypatch.setattr(serve, "create_server", busy)
    with pytest.raises(SystemExit):
        serve.run(object(), "127.0.0.1", 8000, [])
    assert calls == []
