"""Entry point for an online host (gunicorn wsgi:app). To run on your own computer use app.py.

Needs DEMO_PASSWORD (10 to 72 characters): a host has no safe way to show generated
passwords. Set SECRET_KEY and SECURE_COOKIES=1 as well; render.yaml does this.
"""
import os

from werkzeug.middleware.proxy_fix import ProxyFix

from src import config
from src.auth.authentication import setup_demo_credentials
from src.web.app import create_app


def client_address(wsgi_app, header):
    """Take the visitor's address from a header that the host's proxy sets itself,
    so that the login limits count visitors and not the proxy."""
    key = "HTTP_" + header.upper().replace("-", "_")

    def wrapped(environ, start_response):
        if environ.get(key):
            environ["REMOTE_ADDR"] = environ[key].strip()
        return wsgi_app(environ, start_response)

    return wrapped


def build(**options):
    if not os.getenv("DEMO_PASSWORD"):
        raise RuntimeError("Set the DEMO_PASSWORD environment variable (10 to 72 characters).")
    app = create_app(**options)
    services = app.extensions["assistant"]
    setup_demo_credentials(services.provider, services.db.students.registration_numbers(),
                           config.INSTANCE_DIR, reset=True)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=0, x_proto=1)
    if os.getenv("CLIENT_IP_HEADER"):
        app.wsgi_app = client_address(app.wsgi_app, os.getenv("CLIENT_IP_HEADER"))
    return app


def __getattr__(name):  # builds the application only when the server asks for `wsgi:app`
    if name == "app":
        globals()["app"] = build()
        return globals()["app"]
    raise AttributeError(name)
