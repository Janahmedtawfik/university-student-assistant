"""Read-only access to the validated records. Student data is always looked up by registration number."""
from collections import defaultdict

from src import config
from src.data.loaders import load_tables
from src.data.validators import validate


def _by_student(rows, key):
    grouped = defaultdict(list)
    for row in sorted(rows, key=key):
        grouped[row.registration_number].append(row)
    return dict(grouped)


class StudentRepository:
    def __init__(self, students):
        self._students = {s.registration_number: s for s in students}

    def get(self, reg):
        return self._students.get(reg)

    def registration_numbers(self):
        return list(self._students)


class CourseRepository:
    def __init__(self, courses):
        self._courses = {c.course_code: c for c in courses}

    def get(self, code):
        return self._courses.get(code)

    def all(self):
        return list(self._courses.values())


class AcademicRecordRepository:
    def __init__(self, semesters, records):
        self._semesters = _by_student(semesters, lambda s: s.semester_id)
        self._courses = _by_student(records, lambda r: (r.semester_id, r.course_code))

    def semesters(self, reg):
        return list(self._semesters.get(reg, ()))

    def courses(self, reg):
        return list(self._courses.get(reg, ()))


class DeadlineRepository:
    def __init__(self, deadlines):
        self._deadlines = _by_student(deadlines, lambda d: (d.due_date, d.deadline_id))

    def for_student(self, reg):
        return list(self._deadlines.get(reg, ()))

    def get(self, reg, deadline_id):
        return next((d for d in self._deadlines.get(reg, ()) if d.deadline_id == deadline_id), None)


class FAQRepository:
    def __init__(self, faqs):
        self._faqs = {f.id: f for f in faqs}

    def all(self):
        return list(self._faqs.values())

    def get(self, faq_id):
        return self._faqs.get(str(faq_id))

    def categories(self):
        return sorted({f.category for f in self._faqs.values()})


class Database:
    """Loads and validates all CSV files once; raises ValueError listing every problem."""

    def __init__(self, data_dir=config.DATA_DIR):
        errors = []
        tables = load_tables(data_dir, errors)
        validate(tables, errors)
        if errors:
            raise ValueError("Invalid data:\n" + "\n".join(errors))
        self.students = StudentRepository(tables["students"])
        self.courses = CourseRepository(tables["courses"])
        self.records = AcademicRecordRepository(tables["semesters"], tables["records"])
        self.deadlines = DeadlineRepository(tables["deadlines"])
        self.faqs = FAQRepository(tables["faqs"])
