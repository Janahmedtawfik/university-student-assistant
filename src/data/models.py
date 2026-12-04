"""Typed records returned by the repositories."""
from dataclasses import dataclass
from datetime import date

COURSE_STATUSES = ("completed", "failed", "in_progress", "withdrawn")
DEADLINE_TYPES = ("assignment", "project", "exam", "registration", "administrative")
PRIORITIES = ("low", "medium", "high")
FAQ_STATUSES = ("sourced", "placeholder", "verified")


@dataclass(frozen=True)
class Student:
    registration_number: str
    full_name: str
    email: str
    department: str
    major: str
    academic_year: int
    enrollment_year: int
    total_program_credit_hours: int
    completed_credit_hours: int
    remaining_credit_hours: int
    current_gpa: float       # GPA of the most recently completed semester
    cumulative_gpa: float
    academic_status: str     # "Good standing" or "Academic probation"
    registration_status: str  # for example "Registered for Fall 2026"


@dataclass(frozen=True)
class Semester:
    registration_number: str
    semester_id: str          # sortable: 2024-1 spring, 2024-3 fall
    academic_year: str        # "2024/2025"
    semester_name: str        # "Fall 2024"
    semester_gpa: float
    cumulative_gpa: float
    semester_credit_hours: int   # graded credit hours in this semester
    completed_credit_hours: int  # credit hours earned from enrolment to the end of it


@dataclass(frozen=True)
class CourseRecord:
    registration_number: str
    course_code: str
    course_name: str
    semester_id: str
    credit_hours: int
    grade: str                # "" while in progress, "W" if withdrawn
    grade_points: float | None  # None while in progress or withdrawn
    course_status: str
    category: str


@dataclass(frozen=True)
class Course:
    course_code: str
    course_name: str
    credit_hours: int
    department: str
    prerequisites: tuple      # course codes
    course_description: str


@dataclass(frozen=True)
class Deadline:
    deadline_id: str
    registration_number: str
    title: str
    description: str
    course_code: str          # may be ""
    deadline_type: str
    due_date: date
    status: str               # "pending" or "completed" as imported
    priority: str


@dataclass(frozen=True)
class FAQ:
    id: str
    category: str
    question: str
    answer: str
    keywords: tuple
    source: str               # " ; " separated links, "" for placeholders
    last_verified: str        # ISO date, "" for placeholders
    status: str
