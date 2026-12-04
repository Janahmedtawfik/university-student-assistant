"""Pick course names, grades, semesters and numbers out of a question."""
import re
from difflib import SequenceMatcher

_ALIASES = {"i": "1", "ii": "2", "iii": "3", "iv": "4", "math": "mathematics", "maths": "mathematics",
            "stats": "statistics", "db": "database", "ml": "machine learning", "os": "operating systems"}
_GENERIC = {"introduction", "to", "of", "and", "the", "systems", "system", "advanced", "principles",
            "1", "2", "3", "4", "fundamentals", "for", "in"}
GRADE = re.compile(r"(?<![\w+\-])([A-Da-d][+\-]|[ABCDF])(?![\w+\-])")
_FROM_GRADE = re.compile(r"\bfrom\s+(?:an?\s+)?(?:[A-Da-d][+\-]|[ABCDF])(?![\w+\-])", re.IGNORECASE)
SEMESTER = re.compile(r"\b(fall|spring|summer)\s*(20\d\d)\b", re.IGNORECASE)


def normalise(text, in_course_name=False):
    words = re.findall(r"[a-z0-9]+", text.lower())
    # A lone "i" in a question is the pronoun; in a course name it is a numeral.
    return " ".join(_ALIASES.get(w, w) if (w != "i" or in_course_name) else w for w in words)


def find_courses(text, courses):
    """Courses named in the text (by code or full name), in order of appearance."""
    clean = f" {normalise(text)} "
    compact = re.sub(r"[^a-z0-9]", "", text.lower())
    found = {}
    # Longest names first, so "Mathematics II" is not also read as "Mathematics I".
    for course in sorted(courses, key=lambda c: -len(c.course_name)):
        name = normalise(course.course_name, in_course_name=True)
        position = clean.find(f" {name} ")
        if position >= 0:
            found[course.course_code] = (position, course)
            clean = clean.replace(f" {name} ", " " + "_" * len(name) + " ")
        elif course.course_code.lower() in compact:
            found[course.course_code] = (len(clean), course)
    if not found:
        close = _closest(clean.split(), courses)
        if close:
            return [close]
    return [course for _, course in sorted(found.values(), key=lambda item: item[0])]


def _closest(words, courses):
    """One misspelt or shortened course name, if exactly one fits clearly."""
    scores = []
    for course in courses:
        name = normalise(course.course_name, in_course_name=True).split()
        windows = (" ".join(words[i:i + len(name)]) for i in range(len(words) - len(name) + 1))
        score = max((SequenceMatcher(None, " ".join(name), w).ratio() for w in windows), default=0)
        key = [w for w in name if w not in _GENERIC]
        numbers = [w for w in name if w.isdigit()]
        if score < 0.88 and key and all(w in words for w in key) and all(n in words for n in numbers):
            score = 0.9
        if numbers and not all(n in words for n in numbers):
            score = 0
        scores.append((score, course))
    scores.sort(key=lambda item: -item[0])
    if scores and scores[0][0] >= 0.88 and (len(scores) == 1 or scores[0][0] > scores[1][0]):
        return scores[0][1]
    return None


def target_grades(text, valid):
    """Grades the student wants to reach; the grade after "from" is the old one."""
    wanted = [g.upper() for g in GRADE.findall(_FROM_GRADE.sub(" ", text))]
    return [g for g in wanted if g in valid]


def target_number(text, maximum):
    for value in re.findall(r"(?<![\w.])(\d\.\d{1,2}|[0-4])(?![\w.])", text):
        if 0 < float(value) <= maximum:
            return float(value)
    return None


def semester_mentioned(text):
    match = SEMESTER.search(text)
    return f"{match.group(1).title()} {match.group(2)}" if match else None
