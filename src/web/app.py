"""Flask application factory: wiring, security headers and error pages."""
import os
import secrets
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

from flask import Flask, render_template, request, session

from src import config
from src.auth.authentication import LoginGuard, PasswordProvider, Sessions
from src.auth.authorization import csrf_token
from src.data.repositories import Database
from src.nlp.intent_classifier import IntentClassifier
from src.nlp.retrieval import build_engine
from src.services.academic_service import AcademicService
from src.services.assistant_service import Assistant
from src.services.deadline_service import DeadlineService
from src.services.recommendation_service import RecommendationService
from src.store import Store
from src.web import routes

FRONTEND = config.ROOT / "frontend"
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; "
       "form-action 'self'; frame-ancestors 'self' http://localhost:* http://127.0.0.1:*")


def secret_key(instance_dir):
    """From the SECRET_KEY environment variable, else generated once into the instance folder."""
    if os.getenv("SECRET_KEY"):
        return os.getenv("SECRET_KEY")
    path = instance_dir / "secret_key"
    if not path.exists():
        path.write_text(secrets.token_hex(32), encoding="ascii")
    return path.read_text(encoding="ascii")


def build_services(data_dir, instance_dir, rounds=12, classifier=None, faq_engine=None):
    db = Database(data_dir)
    store = Store(instance_dir / "app.db")
    academic = AcademicService(db)
    deadlines = DeadlineService(db, store)
    recommendations = RecommendationService(academic)
    classifier = classifier or IntentClassifier.train()
    faq_engine = faq_engine or build_engine(db.faqs.all())
    return SimpleNamespace(
        db=db, store=store, academic=academic, deadlines=deadlines, recommendations=recommendations,
        provider=PasswordProvider(store, rounds), guard=LoginGuard(store),
        sessions=Sessions(store), faq_engine=faq_engine,
        assistant=Assistant(db, academic, deadlines, recommendations, classifier, faq_engine))


def create_app(data_dir=None, instance_dir=None, **options):
    data_dir = Path(data_dir or config.DATA_DIR)
    instance_dir = Path(instance_dir or config.INSTANCE_DIR)
    instance_dir.mkdir(parents=True, exist_ok=True)
    app = Flask(__name__, template_folder=str(FRONTEND / "templates"),
                static_folder=str(FRONTEND / "static"))
    app.config.update(
        SECRET_KEY=secret_key(instance_dir),
        SESSION_COOKIE_NAME="student_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("SECURE_COOKIES") == "1",  # set to 1 behind HTTPS
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        MAX_CONTENT_LENGTH=32 * 1024,
    )
    app.extensions["assistant"] = build_services(data_dir, instance_dir, **options)
    routes.register(app)

    @app.context_processor
    def template_values():
        return {"csrf_token": csrf_token, "today": config.today()}

    @app.after_request
    def security_headers(response):
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.endpoint not in ("static", "plotly_js"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def error_page(error):
        code = getattr(error, "code", 500)
        messages = {400: getattr(error, "description", "The request was not understood."),
                    404: "That page or record does not exist.",
                    413: "That request is too large."}
        return render_template("error.html", code=code,
                               message=messages.get(code, "Something went wrong. Please try again.")), code

    for code in (400, 404, 405, 413, 500):
        app.register_error_handler(code, error_page)
    return app
