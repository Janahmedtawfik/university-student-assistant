"""Loading, validation, consistency and isolation of the CSV data layer."""
import csv
import shutil
from datetime import date, timedelta

import pytest

from scripts.generate_demo_data import ANCHOR, CURRENT, generate, write
from src import config
from src.data.models import DEADLINE_TYPES
from src.data.repositories import Database
from src.services import gpa_service as gpa

DATA = config.ROOT / "data"
FILES = ("students.csv", "student_semesters.csv", "student_courses.csv", "student_deadlines.csv", "courses.csv")
FAQ_ROWS = [
    ["id", "category", "question", "answer", "keywords", "source", "last_verified", "status"],
    ["1", "Registration", "How do I register?", "Use the portal.", "register;portal",
     "https://example.edu/a", "2026-01-01", "sourced"],
    ["2", "Library", "When is the library open?", "[PLACEHOLDER - VERIFY] Opening hours.", "", "", "",
     "placeholder"],
]


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.reader(handle))


def save(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        csv.writer(handle).writerows(rows)


@pytest.fixture
def folder(tmp_path):
    for name in FILES:
        shutil.copy(DATA / name, tmp_path / name)
    save(tmp_path / "faq_dataset.csv", FAQ_ROWS)
    return tmp_path


@pytest.fixture
def db(folder):
    return Database(folder)


def edit(folder, name, column, value, match=None):
    """Change one cell of the first row whose columns equal match."""
    rows = read(folder / name)
    header = rows[0]
    row = next(r for r in rows[1:] if all(r[header.index(k)] == v for k, v in (match or {}).items()))
    row[header.index(column)] = value
    save(folder / name, rows)


def problems(folder):
    with pytest.raises(ValueError) as caught:
        Database(folder)
    return str(caught.value)


def test_loading(db):
    assert len(db.students.registration_numbers()) == 20
    jana = db.students.get("123456")
    assert (jana.full_name, jana.major, jana.total_program_credit_hours) == ("Jana Ahmed", "Computer Science", 132)
    assert 45 <= len(db.courses.all()) <= 55
    assert db.courses.get("CS301").prerequisites == ("CS201", "MA103")
    assert db.courses.get("XX999") is None
    assert db.faqs.get("1").keywords == ("register", "portal")
    assert db.faqs.categories() == ["Library", "Registration"]
    assert db.faqs.get("99") is None and len(db.faqs.all()) == 2
    for student in map(db.students.get, db.students.registration_numbers()):
        assert student.email.endswith("@example.edu") and len(student.registration_number) == 6


def test_jana_example(db):
    semesters = db.records.semesters("123456")
    gpas = [s.semester_gpa for s in semesters]
    assert len(gpas) >= 5 and gpas == sorted(gpas)
    assert 3.2 <= db.students.get("123456").cumulative_gpa <= 3.4
    grades = {r.course_name: r.grade for r in db.records.courses("123456")}
    assert (grades["Mathematics II"], grades["Data Structures"], grades["Statistics"]) == ("C-", "C", "C+")
    deadlines = db.deadlines.for_student("123456")
    assert {d.deadline_type for d in deadlines} == set(DEADLINE_TYPES)
    offsets = {(d.due_date - ANCHOR).days for d in deadlines if d.status == "pending"}
    assert {-4, 0, 1} <= offsets and offsets & {2, 3} and max(offsets) > 7


def test_population(db):
    students = [db.students.get(r) for r in db.students.registration_numbers()]
    assert sum(s.academic_status == "Academic probation" for s in students) >= 2
    assert any(len(db.records.semesters(s.registration_number)) == 1 for s in students)
    assert any(not db.deadlines.for_student(s.registration_number) for s in students)
    assert any(0 < s.remaining_credit_hours <= 18 for s in students)
    assert len({s.academic_year for s in students}) == 4

    def repeated_after_fail(reg):
        records = db.records.courses(reg)
        return any(a.course_status == "failed" and b.course_code == a.course_code
                   and b.semester_id > a.semester_id and b.course_status == "completed"
                   for a in records for b in records)

    assert any(repeated_after_fail(s.registration_number) for s in students)


def test_records_follow_the_rules(db):
    policy = gpa.load_policy()
    for reg in db.students.registration_numbers():
        records = db.records.courses(reg)
        semesters = db.records.semesters(reg)
        assert [s.semester_id for s in semesters] == sorted({r.semester_id for r in records} - {CURRENT})
        for record in records:
            assert (record.semester_id == CURRENT) == (record.course_status == "in_progress")
            passed = {r.course_code for r in records
                      if r.semester_id < record.semester_id and r.course_status == "completed"}
            assert set(db.courses.get(record.course_code).prerequisites) <= passed
        for semester_id in sorted({r.semester_id for r in records}):
            hours = sum(r.credit_hours for r in records if r.semester_id == semester_id)
            before = gpa.cumulative_gpa([r for r in records if r.semester_id < semester_id])
            on_probation = before is not None and before < policy["probation_below"]
            limit = policy["probation_max_credit_hours" if on_probation else "normal_max_credit_hours"]
            assert hours <= limit, (reg, semester_id)
            if not semester_id.endswith("2"):
                assert hours >= 9, (reg, semester_id)
        current = {r.course_code for r in records if r.semester_id == CURRENT}
        assert current
        assert all(d.course_code in current | {""} for d in db.deadlines.for_student(reg))


def test_students_are_isolated(db):
    numbers = db.students.registration_numbers()
    for reg in numbers:
        for rows in (db.records.semesters(reg), db.records.courses(reg), db.deadlines.for_student(reg)):
            assert all(row.registration_number == reg for row in rows)
        dates = [d.due_date for d in db.deadlines.for_student(reg)]
        assert dates == sorted(dates)
    mine = db.deadlines.for_student("123456")[0]
    assert db.deadlines.get("123456", mine.deadline_id) == mine
    assert db.deadlines.get(numbers[1], mine.deadline_id) is None
    db.deadlines.for_student("123456").clear()   # callers get copies
    assert db.deadlines.for_student("123456")


def test_missing_student(db):
    assert db.students.get("000000") is None
    assert db.records.semesters("000000") == [] and db.records.courses("000000") == []
    assert db.deadlines.for_student("000000") == []
    assert db.deadlines.get("000000", "D0001") is None


def test_generator_is_deterministic_and_matches_the_files(tmp_path):
    write(generate(), tmp_path)
    for name in FILES:
        assert (tmp_path / name).read_text(encoding="utf-8") == (DATA / name).read_text(encoding="utf-8"), name


def test_deadlines_follow_the_anchor_date():
    other = date(2027, 3, 1)
    pairs = zip(generate()["deadlines"], generate(other)["deadlines"])
    assert all(b.due_date - a.due_date == other - ANCHOR for a, b in pairs)
    assert any(d.due_date == other + timedelta(days=1) for d in generate(other)["deadlines"])


JANA = {"registration_number": "123456"}
CORRUPTIONS = [
    ("students.csv", "full_name", "", JANA, "missing value for full_name"),
    ("students.csv", "academic_year", "four", JANA, "invalid academic_year"),
    ("students.csv", "cumulative_gpa", "4.7", JANA, "cumulative_gpa out of range"),
    ("students.csv", "current_gpa", "nan", JANA, "invalid current_gpa"),
    ("students.csv", "completed_credit_hours", "93", JANA, "completed_credit_hours is 93"),
    ("students.csv", "remaining_credit_hours", "1", JANA, "remaining_credit_hours is 1"),
    ("students.csv", "academic_status", "Academic probation", JANA, "does not match cumulative GPA"),
    ("students.csv", "academic_status", "Fine", JANA, "invalid academic status"),
    ("student_semesters.csv", "semester_gpa", "3.99", JANA, "semester_gpa is 3.99"),
    ("student_semesters.csv", "cumulative_gpa", "-1", JANA, "cumulative_gpa out of range"),
    ("student_semesters.csv", "registration_number", "999999", JANA, "unknown student 999999"),
    ("student_courses.csv", "grade", "Z", JANA, "invalid grade 'Z'"),
    ("student_courses.csv", "grade_points", "1.0", JANA, "invalid grade points"),
    ("student_courses.csv", "course_status", "done", JANA, "invalid status 'done'"),
    ("student_courses.csv", "course_code", "XX999", JANA, "unknown course code"),
    ("student_courses.csv", "registration_number", "999999", JANA, "unknown student 999999"),
    ("student_deadlines.csv", "due_date", "2026-13-40", JANA, "invalid due_date"),
    ("student_deadlines.csv", "deadline_type", "party", JANA, "invalid type 'party'"),
    ("student_deadlines.csv", "status", "late", JANA, "invalid status 'late'"),
    ("student_deadlines.csv", "priority", "urgent", JANA, "invalid priority 'urgent'"),
    ("student_deadlines.csv", "course_code", "XX999", JANA, "unknown course code XX999"),
    ("student_deadlines.csv", "registration_number", "999999", JANA, "unknown student 999999"),
    ("courses.csv", "prerequisites", "XX999", {"course_code": "CS102"}, "unknown prerequisite XX999"),
    ("courses.csv", "prerequisites", "CS301", {"course_code": "CS101"}, "prerequisite cycle"),
    ("faq_dataset.csv", "status", "maybe", {"id": "1"}, "invalid status 'maybe'"),
    ("faq_dataset.csv", "last_verified", "yesterday", {"id": "1"}, "invalid last_verified"),
    ("faq_dataset.csv", "source", "https://example.edu", {"id": "2"}, "a placeholder needs"),
]


@pytest.mark.parametrize("name,column,value,match,message", CORRUPTIONS)
def test_validator_rejects(folder, name, column, value, match, message):
    edit(folder, name, column, value, match)
    assert message in problems(folder)


@pytest.mark.parametrize("name", FILES + ("faq_dataset.csv",))
def test_duplicate_rows(folder, name):
    rows = read(folder / name)
    save(folder / name, rows + [rows[1]])
    assert "duplicate" in problems(folder)


def test_missing_file_and_column(folder):
    (folder / "faq_dataset.csv").unlink()
    save(folder / "courses.csv", [row[:-1] for row in read(folder / "courses.csv")])
    message = problems(folder)
    assert "faq_dataset.csv: file is missing" in message
    assert "missing columns course_description" in message


def test_all_problems_are_listed_together(folder):
    edit(folder, "students.csv", "cumulative_gpa", "9", JANA)
    edit(folder, "student_deadlines.csv", "priority", "urgent")
    edit(folder, "courses.csv", "prerequisites", "XX999", {"course_code": "CS102"})
    message = problems(folder)
    for expected in ("out of range", "invalid priority", "unknown prerequisite"):
        assert expected in message
