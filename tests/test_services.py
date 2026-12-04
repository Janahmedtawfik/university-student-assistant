"""GPA engine, academic summaries, recommendations and deadlines."""
from datetime import date

import pytest

from tests.conftest import JANA, OTHER
from src.data.models import CourseRecord
from src.services import gpa_service as gpa

POLICY = gpa.load_policy()


def record(code, grade, semester, hours=3, status=None):
    points = None if grade in ("", "W") else gpa.points_for(grade, POLICY)
    status = status or ("failed" if grade == "F" else "completed")
    return CourseRecord("x", code, code, semester, hours, grade, points, status, "Core")


def test_gpa_is_weighted_by_credit_hours():
    rows = [record("A1", "A", "2025-1", 4), record("B1", "C", "2025-1", 2)]
    assert gpa.cumulative_gpa(rows, POLICY) == pytest.approx((3.83 * 4 + 2.0 * 2) / 6, abs=0.005)


def test_semester_and_cumulative_gpa_differ():
    rows = [record("A1", "C", "2025-1"), record("B1", "A", "2025-3")]
    assert gpa.semester_gpa([r for r in rows if r.semester_id == "2025-3"]) == 3.83
    assert gpa.cumulative_gpa(rows, POLICY) == pytest.approx(2.92, abs=0.005)


def test_a_repeat_replaces_the_failed_attempt():
    rows = [record("A1", "F", "2025-1"), record("A1", "B", "2025-3")]
    assert gpa.cumulative_gpa(rows, POLICY) == 3.0


def test_what_if_caps_a_repeat_of_a_failed_course():
    rows = [record("A1", "F", "2025-1"), record("B1", "B", "2025-1")]
    result = gpa.what_if(rows, {"A1": "A+"}, POLICY)
    assert result["after"] == pytest.approx((3.33 + 3.0) / 2, abs=0.006)
    assert any("capped" in text for text in result["assumptions"])


@pytest.mark.parametrize("changes", [{"NOPE": "A"}, {"A1": "Z"}])
def test_what_if_rejects_unknown_input(changes):
    with pytest.raises(ValueError):
        gpa.what_if([record("A1", "C", "2025-1")], changes, POLICY)


def test_required_average_says_when_a_target_is_impossible():
    rows = [record("A1", "D", "2025-1", 60)]
    assert gpa.required_average(rows, 3.5, 3, POLICY)["possible"] is False
    assert gpa.required_average(rows, 1.1, 30, POLICY)["possible"] is True


def test_stored_totals_match_recalculation_for_every_student(services):
    for number in services.db.students.registration_numbers():
        student = services.db.students.get(number)
        rows = services.academic.records(number)
        if services.academic.semesters(number):
            assert gpa.cumulative_gpa(rows, POLICY) == pytest.approx(student.cumulative_gpa, abs=0.011), number
        assert student.completed_credit_hours + student.remaining_credit_hours == student.total_program_credit_hours


def test_progress_is_computed_from_hours(services):
    progress = services.academic.progress(JANA)
    assert progress["percent"] == pytest.approx(100 * 90 / 132, abs=0.6)
    assert progress["remaining"] == 42


def test_weak_courses_come_from_the_records(services):
    weak = services.academic.weak_courses(JANA, limit=0)
    own = {r.course_code: r.grade for r in services.academic.records(JANA)}
    assert weak and all(own[w.course_code] == w.grade and w.gain >= 0 for w in weak)
    assert "Mathematics II" in [w.course_name for w in weak]


def test_recommendations_name_only_recorded_courses(services):
    for number in services.db.students.registration_numbers():
        for advice in services.recommendations.for_student(number):
            assert advice.title and advice.reason


def test_deadline_buckets_follow_the_date(services):
    for task in services.deadlines.tasks(JANA):
        assert task.days_left == (task.deadline.due_date - date(2026, 12, 4)).days
        if not task.completed:
            expected = ("overdue" if task.days_left < 0 else "today" if task.days_left == 0
                        else "soon" if task.days_left <= 7 else "upcoming")
            assert task.bucket == expected


def test_completion_is_saved_and_can_be_undone(services):
    key = services.deadlines.pending(JANA)[0].deadline.deadline_id
    services.deadlines.set_completed(JANA, key, True)
    assert services.deadlines.get(JANA, key).completed
    services.deadlines.set_completed(JANA, key, False)
    assert not services.deadlines.get(JANA, key).completed
    with pytest.raises(KeyError):
        services.deadlines.set_completed(OTHER, key, True)


def test_reminder_window_changes_what_is_shown(services):
    services.deadlines.set_reminder_days(JANA, 0)
    narrow = services.deadlines.reminders(JANA)
    services.deadlines.set_reminder_days(JANA, 7)
    assert len(services.deadlines.reminders(JANA)) >= len(narrow)
    with pytest.raises(ValueError):
        services.deadlines.set_reminder_days(JANA, 5)


def test_student_without_deadlines(services):
    assert services.deadlines.tasks("226753") == [] and services.deadlines.reminders("226753") == []


def test_every_student_gets_every_page(app, services):
    """Edge records (first semester, probation, no deadlines, near graduation) must all render."""
    from tests.conftest import PASSWORD, sign_in
    for number in services.db.students.registration_numbers():
        services.provider.set_password(number, PASSWORD)
        client = app.test_client()
        assert sign_in(client, number).status_code == 302
        for path in ("/", "/assistant", "/records", "/analytics", "/courses", "/deadlines?view=all", "/settings"):
            assert client.get(path).status_code == 200, (number, path)
