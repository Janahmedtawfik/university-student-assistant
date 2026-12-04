"""Shared fixtures: the application on the synthetic data, with a throwaway instance folder."""
import re

import pytest

from src.web.app import create_app

JANA = "123456"
OTHER = "295761"
PASSWORD = "test-only-password-91"


@pytest.fixture(scope="session")
def models():
    """Train the classifier and FAQ index once for the whole run."""
    from src import config
    from src.data.repositories import Database
    from src.nlp.intent_classifier import IntentClassifier
    from src.nlp.retrieval import build_engine

    return {"classifier": IntentClassifier.train(),
            "faq_engine": build_engine(Database(config.DATA_DIR).faqs.all())}


@pytest.fixture(autouse=True)
def fixed_day(monkeypatch):
    monkeypatch.setenv("APP_TODAY", "2026-12-04")
    monkeypatch.delenv("SECRET_KEY", raising=False)


@pytest.fixture
def app(tmp_path, models):
    application = create_app(instance_dir=tmp_path, rounds=4, **models)
    application.config["TESTING"] = True
    provider = application.extensions["assistant"].provider
    for number in (JANA, OTHER):
        provider.set_password(number, PASSWORD)
    return application


@pytest.fixture
def services(app):
    return app.extensions["assistant"]


def token_from(page):
    return re.search(r'(?:name="csrf_token" value|data-token)="([^"]+)"', page).group(1)


def sign_in(client, number=JANA, password=PASSWORD):
    token = token_from(client.get("/login").get_data(as_text=True))
    return client.post("/login", data={"csrf_token": token, "registration_number": number,
                                       "password": password})


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def student(client):
    """A logged-in client with the CSRF token of its session."""
    assert sign_in(client).status_code == 302
    client.token = token_from(client.get("/assistant").get_data(as_text=True))
    return client


@pytest.fixture
def chat(student):
    def ask(message):
        response = student.post("/api/assistant", json={"message": message},
                                headers={"X-CSRF-Token": student.token})
        assert response.status_code == 200, response.get_data(as_text=True)
        return response.get_json()
    return ask
