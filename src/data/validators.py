"""Checks on the loaded records. Every problem is collected so they can be fixed in one pass."""
import re
from collections import Counter, defaultdict
from datetime import date

from src.data.models import COURSE_STATUSES, DEADLINE_TYPES, FAQ_STATUSES, PRIORITIES
from src.services import gpa_service as gpa

ACADEMIC_STATUSES = ("Good standing", "Academic probation")
DEADLINE_STATUSES = ("pending", "completed")
PLACEHOLDER = "[PLACEHOLDER - VERIFY]"
REGISTRATION = re.compile(r"\d{6}")
SEMESTER_ID = re.compile(r"\d{4}-[123]")
KEYS = {
    "students": lambda r: r.registration_number,
    "semesters": lambda r: (r.registration_number, r.semester_id),
    "records": lambda r: (r.registration_number, r.course_code, r.semester_id),
    "deadlines": lambda r: r.deadline_id,
    "courses": lambda r: r.course_code,
    "faqs": lambda r: r.id,
}


def check_duplicates(tables, errors):
    for table, key in KEYS.items():
        for value, count in Counter(map(key, tables[table])).items():
            if count > 1:
                errors.append(f"{table}: duplicate {value}")


def check_courses(courses, errors):
    graph = {c.course_code: c.prerequisites for c in courses}
    for course in courses:
        if course.credit_hours <= 0:
            errors.append(f"course {course.course_code}: credit hours must be positive")
        for code in course.prerequisites:
            if code not in graph:
                errors.append(f"course {course.course_code}: unknown prerequisite {code}")
    done, path = set(), []

    def visit(code):
        if code in path:
            errors.append(f"prerequisite cycle: {' -> '.join(path[path.index(code):] + [code])}")
            return
        if code in done:
            return
        path.append(code)
        for before in graph.get(code, ()):
            visit(before)
        path.pop()
        done.add(code)

    for code in graph:
        visit(code)


def check_record(record, catalogue, policy, errors):
    """Check one course record. Returns False if its grade data cannot be used in totals."""
    where = f"course record {record.registration_number} {record.course_code} {record.semester_id}"
    course = catalogue.get(record.course_code)
    if course is None:
        errors.append(f"{where}: unknown course code")
    elif (record.course_name, record.credit_hours) != (course.course_name, course.credit_hours):
        errors.append(f"{where}: name or credit hours differ from the catalogue")
    if not SEMESTER_ID.fullmatch(record.semester_id):
        errors.append(f"{where}: invalid semester id")
    if record.credit_hours <= 0:
        errors.append(f"{where}: credit hours must be positive")
    status, grade, points = record.course_status, record.grade, record.grade_points
    grades = policy["grade_points"]
    if status not in COURSE_STATUSES:
        errors.append(f"{where}: invalid status {status!r}")
    elif status in ("in_progress", "withdrawn"):
        if grade != ("W" if status == "withdrawn" else "") or points is not None:
            errors.append(f"{where}: invalid grade or grade points for status {status}")
    elif grade not in grades:
        errors.append(f"{where}: invalid grade {grade!r}")
    elif (grades[grade] >= grades[policy["lowest_passing_grade"]]) != (status == "completed"):
        errors.append(f"{where}: grade {grade} does not match status {status}")
    elif points is None or abs(points - grades[grade]) > 0.005:
        errors.append(f"{where}: invalid grade points {points} for grade {grade}")
    return points is None or 0 <= points <= policy["scale_max"]


def differs(stored, expected):
    return expected is None or abs(stored - expected) > 0.005


def check_totals(student, semesters, records, policy, errors):
    """Compare the stored GPA and credit totals of one student with a recalculation."""
    reg = student.registration_number
    records = sorted(records, key=lambda r: r.semester_id)
    graded_ids = {r.semester_id for r in records if gpa.is_graded(r)}
    stored_ids = {s.semester_id for s in semesters}
    for missing in sorted(graded_ids - stored_ids):
        errors.append(f"student {reg}: no semester row for graded semester {missing}")
    for record in records:
        if record.course_status == "in_progress" and record.semester_id in stored_ids:
            errors.append(f"student {reg}: {record.course_code} is in progress in completed semester "
                          f"{record.semester_id}")
    for row in semesters:
        term = [r for r in records if r.semester_id == row.semester_id]
        upto = [r for r in records if r.semester_id <= row.semester_id]
        checks = (
            ("semester_gpa", row.semester_gpa, gpa.semester_gpa(term)),
            ("cumulative_gpa", row.cumulative_gpa, gpa.cumulative_gpa(upto, policy)),
            ("semester_credit_hours", row.semester_credit_hours,
             sum(r.credit_hours for r in term if gpa.is_graded(r))),
            ("completed_credit_hours", row.completed_credit_hours, gpa.earned_credit_hours(upto)),
        )
        for name, stored, expected in checks:
            if differs(stored, expected):
                errors.append(f"semester {reg} {row.semester_id}: {name} is {stored} "
                              f"but the courses give {expected}")
    where = f"student {reg}"
    earned = gpa.earned_credit_hours(records)
    cumulative = gpa.cumulative_gpa(records, policy) or 0.0
    latest = max(semesters, key=lambda s: s.semester_id, default=None)
    checks = (
        ("completed_credit_hours", student.completed_credit_hours, earned),
        ("remaining_credit_hours", student.remaining_credit_hours, student.total_program_credit_hours - earned),
        ("cumulative_gpa", student.cumulative_gpa, cumulative),
        ("current_gpa", student.current_gpa, latest.semester_gpa if latest else 0.0),
    )
    for name, stored, expected in checks:
        if differs(stored, expected):
            errors.append(f"{where}: {name} is {stored} but the records give {expected}")
    if student.remaining_credit_hours < 0 or student.total_program_credit_hours <= 0:
        errors.append(f"{where}: invalid credit hour totals")
    probation = bool(graded_ids) and cumulative < policy["probation_below"]
    if student.academic_status not in ACADEMIC_STATUSES:
        errors.append(f"{where}: invalid academic status {student.academic_status!r}")
    elif (student.academic_status == "Academic probation") != probation:
        errors.append(f"{where}: academic status does not match cumulative GPA {cumulative:.2f}")


def check_deadline(item, catalogue, errors):
    where = f"deadline {item.deadline_id}"
    if item.deadline_type not in DEADLINE_TYPES:
        errors.append(f"{where}: invalid type {item.deadline_type!r}")
    if item.status not in DEADLINE_STATUSES:
        errors.append(f"{where}: invalid status {item.status!r}")
    if item.priority not in PRIORITIES:
        errors.append(f"{where}: invalid priority {item.priority!r}")
    if item.course_code and item.course_code not in catalogue:
        errors.append(f"{where}: unknown course code {item.course_code}")


def check_faq(faq, errors):
    where = f"faq {faq.id}"
    if faq.status not in FAQ_STATUSES:
        errors.append(f"{where}: invalid status {faq.status!r}")
    if faq.last_verified:
        try:
            date.fromisoformat(faq.last_verified)
        except ValueError:
            errors.append(f"{where}: invalid last_verified date {faq.last_verified!r}")
    if faq.status == "placeholder" and (
            not faq.answer.startswith(PLACEHOLDER) or faq.source or faq.last_verified):
        errors.append(f"{where}: a placeholder needs the {PLACEHOLDER} prefix and no source or date")


def validate(tables, errors, policy=None):
    """Append every problem found in the loaded tables to errors."""
    policy = policy or gpa.load_policy()
    check_duplicates(tables, errors)
    check_courses(tables["courses"], errors)
    catalogue = {c.course_code: c for c in tables["courses"]}
    students = {s.registration_number for s in tables["students"]}

    for table in ("semesters", "records", "deadlines"):
        for row in tables[table]:
            if row.registration_number not in students:
                errors.append(f"{table}: unknown student {row.registration_number}")

    semesters, records = defaultdict(list), defaultdict(list)
    for row in tables["semesters"]:
        semesters[row.registration_number].append(row)
        where = f"semester {row.registration_number} {row.semester_id}"
        if not SEMESTER_ID.fullmatch(row.semester_id):
            errors.append(f"{where}: invalid semester id")
        for name in ("semester_gpa", "cumulative_gpa"):
            if not 0 <= getattr(row, name) <= policy["scale_max"]:
                errors.append(f"{where}: {name} out of range")
    for record in tables["records"]:
        if check_record(record, catalogue, policy, errors):
            records[record.registration_number].append(record)

    for student in tables["students"]:
        reg = student.registration_number
        if not REGISTRATION.fullmatch(reg):
            errors.append(f"student {reg}: registration number must have 6 digits")
        for name in ("current_gpa", "cumulative_gpa"):
            if not 0 <= getattr(student, name) <= policy["scale_max"]:
                errors.append(f"student {reg}: {name} out of range")
        check_totals(student, semesters[reg], records[reg], policy, errors)

    for item in tables["deadlines"]:
        check_deadline(item, catalogue, errors)
    for faq in tables["faqs"]:
        check_faq(faq, errors)
