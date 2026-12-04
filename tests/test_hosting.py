"""The entry point used by the online host."""
import pytest

import wsgi
from tests.conftest import PASSWORD


def test_the_host_must_provide_a_password(monkeypatch):
    monkeypatch.delenv("DEMO_PASSWORD", raising=False)
    with pytest.raises(RuntimeError):
        wsgi.build()


def test_hosted_app_serves_login_and_reads_the_visitor_address(monkeypatch, tmp_path):
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    monkeypatch.setenv("CLIENT_IP_HEADER", "CF-Connecting-IP")
    monkeypatch.setattr(wsgi.config, "INSTANCE_DIR", tmp_path)
    app = wsgi.build(instance_dir=tmp_path, rounds=4)
    seen = []
    app.add_url_rule("/whoami", "whoami", lambda: seen.append(wsgi_request().remote_addr) or "")
    client = app.test_client()
    assert client.get("/login").status_code == 200
    client.get("/whoami", headers={"CF-Connecting-IP": "203.0.113.7"})
    assert seen == ["203.0.113.7"]
    services = app.extensions["assistant"]
    assert services.provider.authenticate("123456", PASSWORD)
    assert not (tmp_path / "demo_credentials.txt").exists()


def wsgi_request():
    from flask import request
    return request
