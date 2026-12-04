"""Configurable GPA calculation: weighting by credit hours, repeats and what-if scenarios."""
import json
from functools import lru_cache

from src import config

PASSED, FAILED = "completed", "failed"


@lru_cache(maxsize=None)
def load_policy(path=None):
    policy = json.loads((path or config.GPA_POLICY_PATH).read_text(encoding="utf-8"))
    if policy["repeat_mode"] not in ("replace", "average"):
        raise ValueError("repeat_mode must be 'replace' or 'average'")
    return policy


def points_for(grade, policy=None):
    policy = policy or load_policy()
    if grade not in policy["grade_points"]:
        raise ValueError(f"Unknown grade: {grade!r}")
    return policy["grade_points"][grade]


def is_graded(record):
    return record.course_status in (PASSED, FAILED) and record.grade_points is not None


def counted_attempts(records, policy=None):
    """Graded attempts that count toward the cumulative GPA, in the given order.

    With repeat_mode "replace" only the latest attempt of each course counts.
    Records must be ordered from oldest to newest.
    """
    policy = policy or load_policy()
    graded = [r for r in records if is_graded(r)]
    if policy["repeat_mode"] == "average":
        return graded
    latest = {r.course_code: r for r in graded}
    return [r for r in graded if latest[r.course_code] is r]


def weighted_gpa(pairs):
    """pairs of (credit_hours, grade_points) -> GPA rounded to 2 decimals, or None."""
    pairs = list(pairs)
    hours = sum(h for h, _ in pairs)
    if not hours:
        return None
    return round(sum(h * p for h, p in pairs) / hours + 1e-9, 2)


def semester_gpa(records):
    """GPA of the graded courses of one semester."""
    return weighted_gpa((r.credit_hours, r.grade_points) for r in records if is_graded(r))


def cumulative_gpa(records, policy=None):
    return weighted_gpa((r.credit_hours, r.grade_points) for r in counted_attempts(records, policy))


def earned_credit_hours(records):
    """Credit hours of courses passed at least once (each course counted once)."""
    passed = {r.course_code: r.credit_hours for r in records if r.course_status == PASSED}
    return sum(passed.values())


def what_if(records, changes, policy=None):
    """Cumulative GPA if the latest graded attempt of some courses had another grade.

    changes maps course_code -> new letter grade. Courses currently in progress
    may be included too: they are added with the assumed grade.
    Returns a dict with before, after, difference and the list of assumptions.
    """
    policy = policy or load_policy()
    counted = counted_attempts(records, policy)
    pairs = {r.course_code: [r.credit_hours, r.grade_points] for r in counted}
    extra, assumptions = [], []
    for code, grade in changes.items():
        points = points_for(grade, policy)
        if code in pairs:
            old = next(r for r in reversed(counted) if r.course_code == code)
            cap = policy["failed_repeat_max_grade"]
            if old.course_status == FAILED and points > points_for(cap, policy):
                points = points_for(cap, policy)
                assumptions.append(f"{old.course_name} was failed, so a repeat is capped at {cap}.")
            pairs[code][1] = points
        else:
            current = [r for r in records if r.course_code == code and r.course_status == "in_progress"]
            if not current:
                raise ValueError(f"{code} has no graded or current attempt")
            extra.append((current[-1].credit_hours, points))
            assumptions.append(f"{current[-1].course_name} is in progress and is added with grade {grade}.")
    if policy["repeat_mode"] == "replace":
        assumptions.append("The new grade replaces the old one in the cumulative GPA.")
    if not policy["verified"]:
        assumptions.append("The grading rules have not been confirmed by the registrar: this is an estimate.")
    before = weighted_gpa((r.credit_hours, r.grade_points) for r in counted)
    after = weighted_gpa([tuple(v) for v in pairs.values()] + extra)
    difference = None if before is None or after is None else round(after - before, 2)
    return {"before": before, "after": after, "difference": difference, "assumptions": assumptions}


def required_average(records, target, future_hours, policy=None):
    """Average grade points needed over future_hours new credit hours to reach target."""
    policy = policy or load_policy()
    if future_hours <= 0:
        raise ValueError("future_hours must be positive")
    counted = counted_attempts(records, policy)
    hours = sum(r.credit_hours for r in counted)
    total = sum(r.credit_hours * r.grade_points for r in counted)
    needed = (target * (hours + future_hours) - total) / future_hours
    return {"needed": round(needed, 2), "possible": needed <= policy["scale_max"],
            "future_hours": future_hours, "target": target}
