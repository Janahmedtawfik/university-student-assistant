"""Recommendations derived from a student's records, each with its evidence."""
from dataclasses import dataclass

from src.services import gpa_service as gpa
from src.services.academic_service import TARGET_GRADE, WEAK_BELOW


@dataclass(frozen=True)
class Recommendation:
    title: str
    reason: str


class RecommendationService:
    def __init__(self, academic):
        self.academic = academic

    def for_student(self, reg, limit=6):
        academic = self.academic
        policy = academic.policy
        records = academic.records(reg)
        advice = []

        cumulative = gpa.cumulative_gpa(records, policy)
        if cumulative is not None and cumulative < policy["probation_below"]:
            advice.append(Recommendation(
                "Plan your load with your academic advisor",
                f"Your cumulative GPA of {cumulative:.2f} is below {policy['probation_below']:.1f}, "
                f"so the probation limit of {policy['probation_max_credit_hours']} credit hours applies."))

        for course in academic.weak_courses(reg, limit=3):
            action = "Repeat" if course.failed else "Strengthen"
            advice.append(Recommendation(
                f"{action} {course.course_name}",
                f"Recorded grade {course.grade} in {course.credit_hours} credit hours ({course.semester}). "
                f"A {TARGET_GRADE} would change your cumulative GPA by about {course.gain:+.2f}. "
                f"{course.repeat_note}"))

        weak_points = gpa.points_for(WEAK_BELOW, policy)
        counted = {r.course_code: r for r in gpa.counted_attempts(records, policy)}
        for current in academic.current_courses(reg):
            course = academic.db.courses.get(current.course_code)
            for code in course.prerequisites if course else ():
                before = counted.get(code)
                if before and before.grade_points < weak_points:
                    advice.append(Recommendation(
                        f"Review {before.course_name} early",
                        f"It is a prerequisite of {current.course_name}, which you are taking now, "
                        f"and your recorded grade is {before.grade}."))

        trend = academic.trend(reg)
        if trend["direction"] == "declining":
            advice.append(Recommendation(
                "Find out what changed recently",
                "Your semester GPA fell in each of the last two comparisons: "
                + ", ".join(f"{name} {change:+.2f}" for name, change in trend["changes"][-2:]) + "."))
        elif trend["direction"] == "improving":
            advice.append(Recommendation(
                "Keep the routine that is working",
                "Your semester GPA rose in each of the last two comparisons: "
                + ", ".join(f"{name} {change:+.2f}" for name, change in trend["changes"][-2:]) + "."))

        progress = academic.progress(reg)
        if 0 < progress["remaining"] <= 36:
            advice.append(Recommendation(
                "Check your remaining graduation requirements",
                f"{progress['remaining']} of {progress['total']} credit hours remain. These records do not "
                "list every graduation requirement, so confirm them with your advisor."))
        return advice[:limit]
