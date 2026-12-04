"""Read the CSV files into typed records. Unreadable values are reported, not guessed."""
import csv
import math
from dataclasses import fields
from datetime import date
from pathlib import Path

from src.data.models import FAQ, Course, CourseRecord, Deadline, Semester, Student

TABLES = {
    "students": ("students.csv", Student),
    "semesters": ("student_semesters.csv", Semester),
    "records": ("student_courses.csv", CourseRecord),
    "deadlines": ("student_deadlines.csv", Deadline),
    "courses": ("courses.csv", Course),
    "faqs": ("faq_dataset.csv", FAQ),
}
# Fields that may be empty; every other field must have a value.
OPTIONAL = {
    CourseRecord: ("grade", "grade_points"),
    Course: ("prerequisites",),
    Deadline: ("course_code",),
    FAQ: ("keywords", "source", "last_verified"),
}


def convert(kind, text):
    """Turn the text of one cell into the type declared on the dataclass field."""
    if kind is tuple:      # separated by ";"
        return tuple(part.strip() for part in text.split(";") if part.strip())
    if kind is int:
        return int(text)
    if kind is date:
        return date.fromisoformat(text)
    if kind is str:
        return text
    if not text:           # float | None
        return None
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(text)
    return value


def read_table(path, model, errors):
    """Rows of one CSV file as records. Problems are appended to errors and the row is skipped."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            header = reader.fieldnames or []
            rows = [(reader.line_num, row) for row in reader]
    except FileNotFoundError:
        errors.append(f"{path.name}: file is missing")
        return []
    except (UnicodeDecodeError, csv.Error) as problem:
        errors.append(f"{path.name}: cannot be read ({problem})")
        return []
    kinds = {f.name: f.type for f in fields(model)}
    absent = [n for n in kinds if n not in header]
    if absent:
        errors.append(f"{path.name}: missing columns {', '.join(absent)}")
        return []
    records = []
    for line, row in rows:
        where, values, good = f"{path.name} line {line}", {}, True
        if None in row:
            errors.append(f"{where}: too many fields")
            continue
        for name, kind in kinds.items():
            text = (row[name] or "").strip()
            if not text and name not in OPTIONAL.get(model, ()):
                errors.append(f"{where}: missing value for {name}")
                good = False
                continue
            try:
                values[name] = convert(kind, text)
            except ValueError:
                errors.append(f"{where}: invalid {name} {text!r}")
                good = False
        if good:
            records.append(model(**values))
    return records


def load_tables(data_dir, errors):
    return {key: read_table(Path(data_dir) / filename, model, errors)
            for key, (filename, model) in TABLES.items()}
