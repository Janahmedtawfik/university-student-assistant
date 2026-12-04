"""Whole conversations through the HTTP interface."""
import pytest

from tests.conftest import JANA
from src.services.assistant_service import UNKNOWN


@pytest.mark.parametrize("question,action", [
    ("What is my current GPA?", "current_gpa"),
    ("what's my gpa", "current_gpa"),
    ("   WHAT IS MY CURRENT GPA   ", "current_gpa"),
    ("wat is my curent gpa", "current_gpa"),
    ("How many credit hours do I have left?", "credits_remaining"),
    ("Which subjects are hurting my GPA?", "weak_courses"),
    ("How can I improve my GPA?", "improve_gpa"),
    ("What assignments are due tomorrow?", "deadlines_tomorrow"),
    ("What are the prerequisites of Algorithms?", "course_prerequisites"),
])
def test_questions_reach_the_right_handler(chat, question, action):
    assert chat(question)["reply"]["action"] == action


def test_gpa_answer_uses_the_record_and_keeps_the_two_gpas_apart(chat, services):
    me = services.db.students.get(JANA)
    text = chat("What is my current GPA?")["reply"]["text"]
    assert f"cumulative GPA is {me.cumulative_gpa:.2f}" in text
    assert f"semester GPA was {me.current_gpa:.2f}" in text


def test_follow_up_conversation(chat):
    assert chat("What is my current GPA?")["reply"]["action"] == "current_gpa"
    assert chat("How much did it improve this semester?")["reply"]["action"] == "gpa_change"
    assert chat("What were my worst subjects?")["reply"]["action"] == "weak_courses"
    advice = chat("How can I improve them?")["reply"]
    assert advice["action"] == "improve_gpa" and "Mathematics II" in " ".join(advice["items"])


def test_hypothetical_grade_is_labelled_as_an_estimate(chat):
    reply = chat("What if I got a B+ in Mathematics II?")["reply"]
    assert reply["action"] == "what_if" and "about" in reply["text"] and reply["calculation"]


def test_time_window_and_type_are_combined(chat):
    reply = chat("What exams do I have this month?")["reply"]
    assert reply["table"] and "exam" in reply["text"]
    kinds = reply["table"]["columns"]
    assert kinds


def test_general_question_cites_a_source_or_says_unconfirmed(chat):
    reply = chat("How do I drop a course?")["reply"]
    assert reply["action"] == "general_faq" and (reply["links"] or reply["note"])


@pytest.mark.parametrize("question", ["What is the weather on Mars?", "Who won the football match?",
                                      "asdkjh qweoiu", "?"])
def test_unsupported_questions_are_declined(chat, question):
    reply = chat(question)["reply"]
    assert reply["table"] is None
    assert reply["text"] == UNKNOWN or reply["action"] in ("unsupported", "")


def test_very_long_message_is_handled(chat):
    assert chat("gpa " * 400)["reply"]["text"]


def test_empty_and_non_text_messages_are_rejected_or_answered(student):
    headers = {"X-CSRF-Token": student.token}
    assert student.post("/api/assistant", json={"message": 5}, headers=headers).status_code == 400
    assert student.post("/api/assistant", data="x", headers=headers).status_code == 400
    assert student.post("/api/assistant", json={"message": "   "}, headers=headers).status_code == 200


def test_replies_hide_similarity_scores_in_the_main_text(chat):
    reply = chat("How do I drop a course?")["reply"]
    assert "score" not in reply["text"].lower() and "similarity" not in reply["text"].lower()


def test_the_registration_question_gets_the_registration_steps(chat):
    for question in ("How do I register for courses?", "How do I register for courses at the start of a semester?"):
        assert chat(question)["reply"]["text"].startswith("Register electronically through your student portal")
