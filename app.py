"""Start the University Student Assistant on this computer only."""
import argparse
import threading
import webbrowser

from src import config
from src.auth.authentication import setup_demo_credentials
from src.web.app import create_app


def main():
    parser = argparse.ArgumentParser(description="University Student Assistant")
    parser.add_argument("--port", type=int, default=8600)
    parser.add_argument("--reset-passwords", action="store_true",
                        help="create new demonstration passwords")
    parser.add_argument("--open", action="store_true", help="open the browser")
    args = parser.parse_args()
    app = create_app()
    services = app.extensions["assistant"]
    created = setup_demo_credentials(services.provider, services.db.students.registration_numbers(),
                                     config.INSTANCE_DIR, reset=args.reset_passwords)
    if created:
        print("Demonstration accounts are ready. Passwords: see instance/demo_credentials.txt "
              "(or the DEMO_PASSWORD environment variable if you set it).")
    address = f"http://127.0.0.1:{args.port}"
    print(f"Open {address}  (Ctrl+C to stop)")
    if args.open:
        threading.Timer(2, webbrowser.open, [address]).start()
    # The development server, bound to this computer. Use a production WSGI server and HTTPS to deploy.
    app.run(host="127.0.0.1", port=args.port, debug=False)


if __name__ == "__main__":
    main()
