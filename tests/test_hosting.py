"""The entry points used by online hosts."""
import os

import pytest

import wsgi
from scripts import setup_pythonanywhere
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


def test_a_host_that_keeps_files_needs_the_setup_script_first(monkeypatch, tmp_path):
    monkeypatch.delenv("DEMO_PASSWORD", raising=False)
    monkeypatch.setattr(wsgi.config, "INSTANCE_DIR", tmp_path)
    with pytest.raises(RuntimeError):
        wsgi.build_stored(instance_dir=tmp_path, rounds=4)
    setup_pythonanywhere.store_password(PASSWORD, instance_dir=tmp_path, rounds=4)
    assert "DEMO_PASSWORD" not in os.environ
    app = wsgi.build_stored(instance_dir=tmp_path, rounds=4)
    assert app.extensions["assistant"].provider.authenticate("123456", PASSWORD)
    assert app.test_client().get("/login").status_code == 200
    assert not (tmp_path / "demo_credentials.txt").exists()
    assert all(PASSWORD.encode() not in path.read_bytes()
               for path in tmp_path.rglob("*") if path.is_file())


def test_the_setup_script_refuses_weak_or_mistyped_passwords():
    answers = iter(["short", "1234567890", PASSWORD, "something else", PASSWORD, PASSWORD])
    assert setup_pythonanywhere.ask_password(lambda prompt: next(answers)) == PASSWORD


def test_the_setup_script_writes_the_only_wsgi_file(tmp_path):
    assert setup_pythonanywhere.write_wsgi_file("/home/someone/app", tmp_path) is None
    target = tmp_path / "someone_pythonanywhere_com_wsgi.py"
    target.write_text("template", encoding="utf-8")
    assert setup_pythonanywhere.write_wsgi_file("/home/someone/app", tmp_path) == target
    text = target.read_text(encoding="utf-8")
    compile(text, str(target), "exec")
    assert "build_stored()" in text and "'/home/someone/app'" in text
    assert "PASSWORD" not in text
