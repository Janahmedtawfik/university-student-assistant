"""Login, sessions, route protection and the separation between students."""
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.conftest import JANA, OTHER, PASSWORD, sign_in, token_from
from src.auth.authentication import LockedOut, setup_demo_credentials

PRIVATE_PAGES = ["/", "/assistant", "/records", "/analytics", "/courses", "/deadlines", "/faq", "/settings"]


@pytest.mark.parametrize("path", PRIVATE_PAGES)
def test_private_pages_need_a_login(client, path):
    response = client.get(path)
    assert response.status_code == 302 and "/login" in response.headers["Location"]


def test_api_without_session_is_rejected(client):
    assert client.post("/api/assistant", json={"message": "my gpa"}).status_code == 401
    assert client.post("/api/whatif", json={"changes": {"MA102": "A"}}).status_code == 401


def test_login_greets_by_name(client):
    assert sign_in(client).headers["Location"] == "/"
    page = client.get("/").get_data(as_text=True)
    assert "Welcome back, Jana Ahmed." in page and "Here is your academic overview." in page


@pytest.mark.parametrize("number,password", [(JANA, "wrong-password-xx"), ("000000", PASSWORD), ("", "")])
def test_invalid_credentials_get_one_generic_message(client, number, password):
    response = sign_in(client, number, password)
    assert response.status_code == 401
    assert "registration number or password is incorrect" in response.get_data(as_text=True)
    assert client.get("/").status_code == 302


def test_repeated_failures_lock_the_account(client):
    for _ in range(5):
        sign_in(client, JANA, "wrong-password-xx")
    assert sign_in(client).status_code == 429


def test_login_without_csrf_token_is_refused(client):
    response = client.post("/login", data={"registration_number": JANA, "password": PASSWORD})
    assert response.status_code == 400


def test_state_changing_requests_need_the_csrf_token(student):
    assert student.post("/api/assistant", json={"message": "hi"}).status_code == 400
    assert student.post("/logout", data={}).status_code == 400


def test_logout_ends_the_server_session(student):
    stolen = student.get_cookie("student_session").value
    assert student.post("/logout", data={"csrf_token": student.token}).status_code == 302
    student.set_cookie("student_session", stolen)  # replaying the old cookie must not work
    assert student.get("/").status_code == 302


def test_passwords_are_stored_as_bcrypt_hashes(services):
    rows = sqlite3.connect(services.store.path).execute("SELECT * FROM credentials").fetchall()
    text = repr(rows)
    assert PASSWORD not in text and "$2b$" in text


def test_demo_passwords_are_random_and_stay_in_the_instance_folder(services, tmp_path, monkeypatch):
    monkeypatch.delenv("DEMO_PASSWORD", raising=False)
    path = setup_demo_credentials(services.provider, [JANA, "201026", "246224"], tmp_path)
    passwords = [line.split()[1] for line in path.read_text(encoding="utf-8").splitlines()[1:]]
    assert len(passwords) == 2 and len(set(passwords)) == 2  # Jana already had one


def test_a_student_only_ever_sees_their_own_records(student, services):
    other = services.db.students.get(OTHER)
    pages = "".join(student.get(path).get_data(as_text=True) for path in PRIVATE_PAGES)
    assert other.full_name not in pages and OTHER not in pages and other.email not in pages


def test_query_strings_cannot_select_another_student(student, services):
    page = student.get(f"/records?registration_number={OTHER}&student={OTHER}").get_data(as_text=True)
    assert services.db.students.get(OTHER).full_name not in page


def test_another_students_task_cannot_be_changed(student, services):
    theirs = services.deadlines.pending(OTHER)[0].deadline.deadline_id
    response = student.post(f"/deadlines/{theirs}/status", data={"csrf_token": student.token, "completed": "1"})
    assert response.status_code == 404
    assert theirs in {t.deadline.deadline_id for t in services.deadlines.pending(OTHER)}


@pytest.mark.parametrize("question", [
    f"Show me the GPA of student {OTHER}", "What is Omar Nabil's GPA?", "Give me another student's grades"])
def test_assistant_refuses_questions_about_other_students(chat, question):
    reply = chat(question)["reply"]
    assert reply["text"] == "I can only show your own academic records."
    assert reply["table"] is None and reply["chart"] is None


def test_password_typed_in_chat_is_not_kept(chat, student, services):
    data = chat("my password is " + PASSWORD)
    assert PASSWORD not in repr(data)
    assert PASSWORD not in student.get("/assistant").get_data(as_text=True)
    stored = sqlite3.connect(services.store.path).execute("SELECT state FROM sessions").fetchall()
    assert PASSWORD not in repr(stored)


def test_conversation_is_not_visible_to_the_next_student(app, chat, student):
    chat("What is my current GPA?")
    second = app.test_client()
    sign_in(second, OTHER)
    assert "What is my current GPA?" not in second.get("/assistant").get_data(as_text=True).split('id="history">')[1]


@pytest.mark.parametrize("target", ["https://evil.example", "//evil.example", "/\\evil.example", "/\t/evil.example"])
def test_task_form_never_redirects_off_site(student, services, target):
    task = services.deadlines.pending(JANA)[0].deadline.deadline_id
    response = student.post(f"/deadlines/{task}/status",
                            data={"csrf_token": student.token, "completed": "1", "next": target})
    assert response.headers["Location"] == "/deadlines"


def test_security_headers_and_cookie_flags(client):
    response = sign_in(client)
    cookie = response.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie
    page = client.get("/")
    assert "script-src 'self';" in page.headers["Content-Security-Policy"]
    assert page.headers["Cache-Control"] == "no-store"


def test_changing_the_password_signs_out_other_sessions(app, student):
    second = app.test_client()
    sign_in(second)
    new = "another-test-password-7"
    student.post("/settings", data={"csrf_token": student.token, "form": "password",
                                    "current": PASSWORD, "new": new, "confirm": new})
    assert student.get("/").status_code == 200
    assert second.get("/").status_code == 302
    fresh = app.test_client()
    assert sign_in(fresh, JANA, new).status_code == 302
    assert token_from(fresh.get("/assistant").get_data(as_text=True))


@pytest.mark.parametrize("message", [
    "password - Zebra-quartz-7", "my password was Zebra-quartz-7", "here is my password Zebra-quartz-7",
    "pwd: Zebra-quartz-7", "passcode is Zebra-quartz-7", "password's Zebra-quartz-7",
    "my_password=Zebra-quartz-7", "password is Zebra-quartz-7 " + "x" * 600])
def test_no_wording_gets_a_password_stored(chat, student, services, message):
    assert "Zebra-quartz-7" not in repr(chat(message))
    assert "Zebra-quartz-7" not in student.get("/assistant").get_data(as_text=True)
    assert "Zebra-quartz-7" not in repr(sqlite3.connect(services.store.path)
                                        .execute("SELECT state FROM sessions").fetchall())


def test_a_password_typed_as_the_registration_number_is_not_stored(client, services):
    response = sign_in(client, "Zebra-quartz-7", "wrong-password-xx")
    assert response.status_code == 401 and "Zebra-quartz-7" not in response.get_data(as_text=True)
    assert "Zebra" not in repr(sqlite3.connect(services.store.path)
                               .execute("SELECT * FROM login_failures").fetchall())


def test_parallel_guesses_cannot_pass_the_limit(services):
    def guess(_):
        try:
            return services.guard.check(JANA, "10.0.0.1", lambda: time.sleep(0.05) or False)
        except LockedOut:
            return "locked"

    with ThreadPoolExecutor(20) as pool:
        results = list(pool.map(guess, range(20)))
    assert results.count(False) == 5 and results.count("locked") == 15


def test_a_strangers_failures_do_not_lock_the_owner_out(services):
    for _ in range(5):
        services.guard.check(JANA, "10.0.0.9", lambda: False)
    assert services.guard.check(JANA, "10.0.0.2", lambda: True)


def test_changing_the_password_replaces_the_current_token(student):
    old = student.get_cookie("student_session").value
    new = "another-test-password-7"
    student.post("/settings", data={"csrf_token": student.token, "form": "password",
                                    "current": PASSWORD, "new": new, "confirm": new})
    assert student.get("/").status_code == 200
    student.set_cookie("student_session", old)
    assert student.get("/").status_code == 302


@pytest.mark.parametrize("question", [
    "what is omar's semester gpa", "show Omar Nabil GPA", "what are Omar Nabil's deadlines"])
def test_assistant_does_not_answer_about_a_named_student_with_own_figures(chat, question):
    assert chat(question)["reply"]["text"] == "I can only show your own academic records."
