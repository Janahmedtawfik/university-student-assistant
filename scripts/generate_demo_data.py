"""Generate the demonstration CSV files.

Everything here is synthetic: the students, their records, their deadlines and the
whole course catalogue (codes, names, prerequisites) are invented for the course
project and are not official university information.

Usage: python scripts/generate_demo_data.py [--today YYYY-MM-DD] [--out DIR]
"""
import argparse
import csv
import random
import sys
from dataclasses import astuple, fields
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config  # noqa: E402
from src.data.loaders import TABLES  # noqa: E402
from src.data.models import Course, CourseRecord, Deadline, Semester, Student  # noqa: E402
from src.services import gpa_service as gpa  # noqa: E402

SEED = 20261204
ANCHOR = date(2026, 12, 4)
CURRENT = "2026-3"
PROGRAM_HOURS = 132
MAJOR = "Computer Science"
TERMS = {"1": "Spring", "2": "Summer", "3": "Fall"}

# code | name | department | category | prerequisites
CATALOGUE = """
CS100|Introduction to Computing|Computer Science|Foundations|
CS101|Programming I|Computer Science|Programming|
MA101|Mathematics I|Mathematics|Mathematics|
PH101|Physics I|Physics|Science|
HU101|English Communication|Humanities|Humanities|
CS102|Programming II|Computer Science|Programming|CS101
MA102|Mathematics II|Mathematics|Mathematics|MA101
MA103|Discrete Mathematics|Mathematics|Mathematics|MA101
PH102|Physics II|Physics|Science|PH101
HU102|Technical Writing|Humanities|Humanities|HU101
HU103|Study and Research Skills|Humanities|Humanities|
CS201|Data Structures|Computer Science|Programming|CS102
CS202|Digital Logic Design|Computer Science|Systems|PH101
CS203|Object-Oriented Programming|Computer Science|Programming|CS102
CS204|Computer Organization|Computer Science|Systems|CS202
CS205|Database Systems|Computer Science|Data|CS102
MA201|Linear Algebra|Mathematics|Mathematics|MA101
MA202|Differential Equations|Mathematics|Mathematics|MA102
ST201|Statistics|Mathematics|Mathematics|MA102
HU201|Professional Ethics|Humanities|Humanities|
HU202|Introduction to Economics|Humanities|Humanities|
CS301|Algorithms|Computer Science|Theory|CS201;MA103
CS302|Software Engineering|Computer Science|Software|CS203
CS303|Operating Systems|Computer Science|Systems|CS201;CS204
CS304|Computer Networks|Computer Science|Systems|CS204
CS305|Theory of Computation|Computer Science|Theory|MA103
CS306|Web Development|Computer Science|Software|CS203;CS205
CS307|Human-Computer Interaction|Computer Science|Software|CS102
CS308|Artificial Intelligence|Computer Science|Intelligent Systems|CS201;ST201
CS309|Computer Architecture|Computer Science|Systems|CS204
MA301|Numerical Methods|Mathematics|Mathematics|MA201
MA302|Operations Research|Mathematics|Mathematics|MA201
HU301|Project Management|Humanities|Humanities|HU102
CS401|Machine Learning|Computer Science|Intelligent Systems|CS308;MA201
CS402|Natural Language Processing|Computer Science|Intelligent Systems|CS308
CS403|Compiler Design|Computer Science|Theory|CS301;CS305
CS404|Information Security|Computer Science|Systems|CS304
CS405|Distributed Systems|Computer Science|Systems|CS303;CS304
CS406|Cloud Computing|Computer Science|Systems|CS304
CS407|Mobile Application Development|Computer Science|Software|CS203
CS408|Computer Graphics|Computer Science|Software|CS201;MA201
CS409|Data Mining|Computer Science|Data|CS205;ST201
CS410|Software Testing|Computer Science|Software|CS302
CS411|Advanced Databases|Computer Science|Data|CS205;CS201
CS412|Computer Vision|Computer Science|Intelligent Systems|CS308;MA201
CS413|Parallel Programming|Computer Science|Programming|CS303
CS414|Embedded Systems|Computer Science|Systems|CS309
CS491|Graduation Project I|Computer Science|Project|CS302;CS301
CS492|Graduation Project II|Computer Science|Project|CS491
"""
SPECIAL_HOURS = {"HU103": 2, "CS492": 4}   # every other course has 3 credit hours


def build_courses():
    courses, categories = {}, {}
    for line in CATALOGUE.strip().splitlines():
        code, name, department, category, before = line.split("|")
        courses[code] = Course(code, name, SPECIAL_HOURS.get(code, 3), department,
                               tuple(before.split(";")) if before else (),
                               f"Synthetic demonstration course covering the main topics of {name}.")
        categories[code] = category
    return courses, categories


# Jana Ahmed's history is written out so that the example stays recognisable.
JANA_HISTORY = {
    "2023-3": "CS100:B CS101:B MA101:B- PH101:C+ HU101:B+",
    "2024-1": "CS102:B+ MA102:C- MA103:B+ PH102:B HU102:A-",
    "2024-3": "CS201:C ST201:C+ MA201:B+ CS202:A HU201:A",
    "2025-1": "CS203:A- CS204:B+ CS205:A- HU202:B CS305:A-",
    "2025-3": "CS301:B+ CS302:A- CS307:A CS304:A- HU301:A-",
    "2026-1": "CS308:A- CS303:B+ CS306:A CS407:A CS404:A-",
}
JANA_CURRENT = "CS401 CS409 CS410 CS405 CS491"

# name, enrolled in, ability (typical grade points), regular load, takes summers
PROFILES = [
    ("Omar Nabil", "2022-3", 3.25, 15, False),     # close to graduation
    ("Lina Farouk", "2026-1", 3.10, 15, False),    # first year, one completed semester
    ("Karim Adel", "2024-3", 1.40, 15, False),     # probation
    ("Salma Hisham", "2023-3", 1.45, 15, False),   # probation
    ("Youssef Tarek", "2024-3", 2.85, 15, False),  # fails Mathematics I, then repeats it
    ("Nour Samir", "2025-3", 3.65, 18, True),      # no deadlines
    ("Hana Mostafa", "2023-3", 3.45, 15, True),
    ("Adam Sherif", "2025-3", 2.40, 15, False),
    ("Farida Wael", "2024-3", 3.00, 15, True),
    ("Ziad Hany", "2023-3", 2.60, 15, False),
    ("Malak Ashraf", "2025-3", 3.30, 15, False),
    ("Seif Amr", "2024-3", 2.20, 12, True),
    ("Rana Magdy", "2023-3", 3.70, 18, False),
    ("Tamer Fathy", "2026-1", 2.50, 12, True),
    ("Dina Ramzy", "2024-3", 3.50, 15, False),
    ("Hassan Lotfy", "2025-3", 2.90, 15, True),
    ("Mariam Saad", "2023-3", 2.75, 15, False),
    ("Ali Refaat", "2025-3", 3.15, 15, False),
    ("Yara Emad", "2024-3", 2.55, 15, False),
]
NO_DEADLINES = "Nour Samir"
FORCED_FAILS = {"Youssef Tarek": ("2024-3", "MA101")}


def past_semesters(enrolled, summers):
    ids = [f"{year}-{term}" for year in range(2022, 2027) for term in (1, 2, 3)]
    return [s for s in ids if enrolled <= s < CURRENT and (summers or not s.endswith("2"))]


def choose(courses, records, limit, rng):
    """Courses for one semester: failed ones first, then eligible ones by level, within limit hours."""
    passed = {r.course_code for r in records if r.course_status == "completed"}
    failed = {r.course_code for r in records if r.course_status == "failed"}
    eligible = [c for c in courses.values()
                if c.course_code not in passed and all(p in passed for p in c.prerequisites)]
    order = {c.course_code: (c.course_code not in failed, int(c.course_code[2]) + rng.random() * 0.9)
             for c in eligible}
    chosen, hours = [], 0
    for course in sorted(eligible, key=lambda c: order[c.course_code]):
        if hours + course.credit_hours <= limit:
            chosen.append(course)
            hours += course.credit_hours
    return chosen


def record(reg, course, category, semester_id, grade):
    if grade == "":
        points, status = None, "in_progress"
    elif grade == "W":
        points, status = None, "withdrawn"
    else:
        points = gpa.points_for(grade)
        status = "failed" if grade == "F" else "completed"
    return CourseRecord(reg, course.course_code, course.course_name, semester_id,
                        course.credit_hours, grade, points, status, category)


def draw_grade(ability, repeating, rng):
    policy = gpa.load_policy()
    grades = policy["grade_points"]
    value = ability + rng.gauss(0, 0.45)
    if repeating:   # a repeat of a failed course is passed here and capped by the policy
        cap = grades[policy["failed_repeat_max_grade"]]
        value = min(max(value, 1.0), cap)
        grades = {g: p for g, p in grades.items() if p <= cap}
    if value < 0.75:
        return "F"
    return min(grades, key=lambda g: abs(grades[g] - value))


def load_limit(records, normal):
    policy = gpa.load_policy()
    cumulative = gpa.cumulative_gpa(records)
    if cumulative is not None and cumulative < policy["probation_below"]:
        return policy["probation_max_credit_hours"]
    return normal


def simulate(reg, profile, courses, categories, rng):
    name, enrolled, ability, normal, summers = profile
    records = []
    for semester_id in past_semesters(enrolled, summers):
        limit = 6 if semester_id.endswith("2") else load_limit(records, normal)
        failed = {r.course_code for r in records if r.course_status == "failed"}
        term = []
        for course in choose(courses, records, limit, rng):
            code = course.course_code
            if FORCED_FAILS.get(name) == (semester_id, code):
                grade = "F"
            elif rng.random() < 0.02 and code not in failed:
                grade = "W"
            else:
                grade = draw_grade(ability, code in failed, rng)
            term.append(record(reg, course, categories[code], semester_id, grade))
        records += term
    left = PROGRAM_HOURS - gpa.earned_credit_hours(records)
    limit = min(load_limit(records, normal), max(left, 9))
    return records + [record(reg, c, categories[c.course_code], CURRENT, "")
                      for c in choose(courses, records, limit, rng)]


def jana_records(reg, courses, categories):
    records = []
    for semester_id, entries in JANA_HISTORY.items():
        for entry in entries.split():
            code, grade = entry.split(":")
            records.append(record(reg, courses[code], categories[code], semester_id, grade))
    return records + [record(reg, courses[c], categories[c], CURRENT, "") for c in JANA_CURRENT.split()]


def summarise(reg, records):
    semesters = []
    for semester_id in sorted({r.semester_id for r in records if r.semester_id < CURRENT}):
        term = [r for r in records if r.semester_id == semester_id]
        upto = [r for r in records if r.semester_id <= semester_id]
        year, number = semester_id.split("-")
        start = int(year) if number == "3" else int(year) - 1
        semesters.append(Semester(
            reg, semester_id, f"{start}/{start + 1}", f"{TERMS[number]} {year}",
            gpa.semester_gpa(term), gpa.cumulative_gpa(upto),
            sum(r.credit_hours for r in term if gpa.is_graded(r)), gpa.earned_credit_hours(upto)))
    return semesters


def student_row(reg, name, enrolled, records, semesters):
    earned = gpa.earned_credit_hours(records)
    cumulative = gpa.cumulative_gpa(records)
    probation = cumulative < gpa.load_policy()["probation_below"]
    year = int(enrolled.split("-")[0])
    return Student(
        reg, name, name.lower().replace(" ", ".") + "@example.edu", MAJOR, MAJOR,
        min(2026 - year + 1, 4), year, PROGRAM_HOURS, earned, PROGRAM_HOURS - earned,
        semesters[-1].semester_gpa, cumulative,
        "Academic probation" if probation else "Good standing", "Registered for Fall 2026")


# days from the anchor date, type, title, status, priority
DEADLINE_PLAN = [
    (-10, "assignment", "{course} homework", "completed", "medium"),
    (-4, "assignment", "{course} problem set", "pending", "high"),
    (0, "administrative", "Submit student card renewal form", "pending", "medium"),
    (1, "assignment", "{course} lab report", "pending", "medium"),
    (3, "project", "{course} project milestone", "pending", "high"),
    (6, "exam", "{course} quiz", "pending", "high"),
    (18, "registration", "Spring 2027 course registration", "pending", "high"),
    (34, "exam", "{course} final exam", "pending", "high"),
    (45, "administrative", "Confirm contact details", "pending", "low"),
]
JANA_EXTRA = [(2, "assignment", "{course} written assignment", "pending", "high")]


def student_deadlines(reg, plan, current, today, rng, first_number):
    rows = []
    for number, (offset, kind, title, status, priority) in enumerate(sorted(plan), first_number):
        course = rng.choice(current) if "{course}" in title else None
        if course:
            title = title.format(course=course.course_name)
        rows.append(Deadline(f"D{number:04d}", reg, title, f"Demonstration {kind} task: {title}.",
                             course.course_code if course else "", kind,
                             today + timedelta(days=offset), status, priority))
    return rows


def generate(today=ANCHOR):
    rng = random.Random(SEED)
    courses, categories = build_courses()
    numbers = [str(n) for n in rng.sample(range(200000, 300000), len(PROFILES))]
    people = [("123456", ("Jana Ahmed", "2023-3", None, 15, False))] + list(zip(numbers, PROFILES))
    tables = {"students": [], "semesters": [], "records": [], "deadlines": [],
              "courses": list(courses.values())}
    for reg, profile in people:
        name, enrolled = profile[:2]
        if reg == "123456":
            records = jana_records(reg, courses, categories)
        else:
            records = simulate(reg, profile, courses, categories, rng)
        semesters = summarise(reg, records)
        tables["students"].append(student_row(reg, name, enrolled, records, semesters))
        tables["semesters"] += semesters
        tables["records"] += records
        if name == NO_DEADLINES:
            continue
        plan = DEADLINE_PLAN + JANA_EXTRA if reg == "123456" else rng.sample(DEADLINE_PLAN, rng.randint(4, 7))
        current = [courses[r.course_code] for r in records if r.semester_id == CURRENT]
        tables["deadlines"] += student_deadlines(reg, plan, current, today, rng, len(tables["deadlines"]) + 1)
    return tables


def write(tables, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for key, rows in tables.items():
        filename, model = TABLES[key]
        with open(directory / filename, "w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow([f.name for f in fields(model)])
            for row in rows:
                writer.writerow([";".join(v) if isinstance(v, tuple) else v for v in astuple(row)])


def main():
    parser = argparse.ArgumentParser(description="Generate synthetic demonstration data.")
    parser.add_argument("--today", type=date.fromisoformat, default=ANCHOR, help="anchor date for deadlines")
    parser.add_argument("--out", type=Path, default=config.DATA_DIR, help="output directory")
    args = parser.parse_args()
    tables = generate(args.today)
    write(tables, args.out)
    for key, rows in tables.items():
        print(f"{TABLES[key][0]}: {len(rows)} rows")


if __name__ == "__main__":
    main()
