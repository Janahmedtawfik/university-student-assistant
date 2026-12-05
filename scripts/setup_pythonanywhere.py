"""Set the application up on a free PythonAnywhere account.

Run it in a PythonAnywhere Bash console after adding a web app (manual configuration)
on the Web tab:

    python3.13 scripts/setup_pythonanywhere.py

It uses the packages PythonAnywhere already has installed, downloads the NLTK data,
asks for the demonstration password (only its bcrypt hash is stored) and writes the
web app's WSGI file.
"""
import getpass
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import setup_offline
from src import config
from src.auth.authentication import password_problem, setup_demo_credentials
from src.web.app import create_app

WSGI_DIR = Path("/var/www")


def weak(password):
    """Why this password should not protect a public site, or None."""
    if password.isdigit():
        return "Do not use only digits."
    return password_problem(password)


def ask_password(ask=getpass.getpass):
    while True:
        password = ask("Password for the demonstration accounts (typing stays hidden): ")
        problem = weak(password)
        if problem:
            print(problem)
        elif ask("Type it again: ") != password:
            print("The two entries differ.")
        else:
            return password


def store_password(password, **options):
    services = create_app(**options).extensions["assistant"]
    before = os.environ.get("DEMO_PASSWORD")
    os.environ["DEMO_PASSWORD"] = password
    try:
        setup_demo_credentials(services.provider, services.db.students.registration_numbers(),
                               config.INSTANCE_DIR, reset=True)
    finally:
        if before is None:
            del os.environ["DEMO_PASSWORD"]
        else:
            os.environ["DEMO_PASSWORD"] = before


def wsgi_file(root):
    return f'''import os
import sys

sys.path.insert(0, {str(root)!r})
os.environ["SECURE_COOKIES"] = "1"
os.environ["APP_TODAY"] = "2026-12-04"  # the date the synthetic records are written for
os.environ["CLIENT_IP_HEADER"] = "X-Real-IP"

from wsgi import build_stored

application = build_stored()
'''


def write_wsgi_file(root, directory=WSGI_DIR):
    """Replace the web app's WSGI file if there is exactly one. Returns its path or None."""
    found = sorted(Path(directory).glob("*_wsgi.py"))
    if len(found) != 1:
        return None
    found[0].write_text(wsgi_file(root), encoding="utf-8")
    return found[0]


def prepare_packages():
    absent = setup_offline.missing_modules()
    if absent:
        sys.exit("This Python lacks: " + ", ".join(absent) + ". Use python3.13.")
    setup_offline.install()
    left = setup_offline.missing()
    if left:
        sys.exit("Could not download: " + ", ".join(left))


def main():
    prepare_packages()
    store_password(ask_password())
    path = write_wsgi_file(ROOT)
    if path:
        print(f"Wrote {path}. Now press Reload on the Web tab.")
    else:
        print("No single WSGI file found. Add the web app on the Web tab, open its WSGI file, "
              "replace everything in it with the following, save, then press Reload:\n")
        print(wsgi_file(ROOT))


if __name__ == "__main__":
    main()
