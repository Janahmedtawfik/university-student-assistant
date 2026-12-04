"""Who is asking: protects private routes and checks the CSRF token.

The student is identified only by the server-side session. No route accepts a
registration number from the browser, so one student cannot ask for another's
records.
"""
import hmac
import secrets
from functools import wraps

from flask import abort, current_app, g, jsonify, redirect, request, session, url_for


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def check_csrf():
    sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
    if not hmac.compare_digest(str(sent).encode(), str(session.get("csrf", "")).encode()) or not sent:
        abort(400, "The form expired. Reload the page and try again.")


def current_student():
    """Load the logged-in student into g, or return None."""
    app = current_app.extensions["assistant"]
    resolved = app.sessions.resolve(session.get("token"))
    if not resolved:
        return None
    registration_number, state = resolved
    student = app.db.students.get(registration_number)
    if student:
        g.student, g.state = student, state
    return student


def login_required(view):
    @wraps(view)
    def guarded(*args, **kwargs):
        if not current_student():
            session.pop("token", None)
            if request.path.startswith("/api/"):
                return jsonify(error="Your session ended. Log in again."), 401
            return redirect(url_for("login"))
        if request.method == "POST":
            check_csrf()
        return view(*args, **kwargs)
    return guarded
