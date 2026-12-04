"""Analysis of one student's academic records. Every number is computed from records."""
from collections import defaultdict
from dataclasses import dataclass

from src.services import gpa_service as gpa

TARGET_GRADE = "B+"     # improvement scenarios are measured against this grade
WEAK_BELOW = "B-"       # grades under this are listed as weak


@dataclass(frozen=True)
class WeakCourse:
    course_code: str
    course_name: str
    grade: str
    credit_hours: int
    semester: str
    attempts: int
    failed: bool
    gain: float             # change in cumulative GPA if the grade became TARGET_GRADE
    repeat_note: str


class AcademicService:
    def __init__(self, db, policy=None):
        self.db = db
        self.policy = policy or gpa.load_policy()

    def semesters(self, reg):
        return self.db.records.semesters(reg)

    def records(self, reg):
        return self.db.records.courses(reg)

    def semester_name(self, reg, semester_id):
        for item in self.semesters(reg):
            if item.semester_id == semester_id:
                return item.semester_name
        year, term = semester_id.split("-")
        return f"{ {'1': 'Spring', '2': 'Summer', '3': 'Fall'}.get(term, 'Term')} {year}"

    def gpa_summary(self, reg):
        """Latest, previous, best and worst semester, and the change in cumulative GPA."""
        history = self.semesters(reg)
        if not history:
            return None
        latest = history[-1]
        previous = history[-2] if len(history) > 1 else None
        return {
            "cumulative": latest.cumulative_gpa,
            "latest": latest,
            "previous": previous,
            "cumulative_change": round(latest.cumulative_gpa - previous.cumulative_gpa, 2) if previous else None,
            "semester_change": round(latest.semester_gpa - previous.semester_gpa, 2) if previous else None,
            "best": max(history, key=lambda s: (s.semester_gpa, s.semester_id)),
            "worst": min(history, key=lambda s: (s.semester_gpa, s.semester_id)),
        }

    def progress(self, reg):
        student = self.db.students.get(reg)
        total = student.total_program_credit_hours
        completed = gpa.earned_credit_hours(self.records(reg))
        in_progress = sum(r.credit_hours for r in self.records(reg) if r.course_status == "in_progress")
        return {"total": total, "completed": completed, "in_progress": in_progress,
                "remaining": max(total - completed, 0),
                "percent": round(100 * completed / total, 1) if total else 0.0}

    def passed_courses(self, reg):
        passed = {r.course_code: r for r in self.records(reg) if r.course_status == "completed"}
        return sorted(passed.values(), key=lambda r: (r.semester_id, r.course_code), reverse=True)

    def current_courses(self, reg):
        return [r for r in self.records(reg) if r.course_status == "in_progress"]

    def improvement_repeats_used(self, reg):
        """Courses that were passed and then taken again."""
        passed, repeated = set(), set()
        for record in self.records(reg):
            if record.course_code in passed:
                repeated.add(record.course_code)
            if record.course_status == "completed":
                passed.add(record.course_code)
        return len(repeated)

    def _repeat_note(self, reg, failed):
        cap = self.policy["failed_repeat_max_grade"]
        if failed:
            return f"Failed: it must be repeated, and the repeat is capped at {cap}."
        cumulative = gpa.cumulative_gpa(self.records(reg), self.policy)
        if cumulative is not None and cumulative < self.policy["probation_below"]:
            return "Passed. On probation, repeats are planned with your academic advisor."
        left = self.policy["max_improvement_repeats"] - self.improvement_repeats_used(reg)
        if left <= 0:
            return "Passed, but your limit of improvement repeats appears to be used."
        return f"Passed. An improvement repeat may be possible ({left} of {self.policy['max_improvement_repeats']} left)."

    def weak_courses(self, reg, limit=5):
        """Weak counted attempts, ranked by how much improving each would move the GPA."""
        records = self.records(reg)
        threshold = gpa.points_for(WEAK_BELOW, self.policy)
        in_progress = {r.course_code for r in records if r.course_status == "in_progress"}
        found = []
        for record in gpa.counted_attempts(records, self.policy):
            if record.grade_points >= threshold:
                continue
            scenario = gpa.what_if(records, {record.course_code: TARGET_GRADE}, self.policy)
            failed = record.course_status == "failed"
            note = ("Being repeated this semester." if record.course_code in in_progress
                    else self._repeat_note(reg, failed))
            found.append(WeakCourse(
                record.course_code, record.course_name, record.grade, record.credit_hours,
                self.semester_name(reg, record.semester_id),
                sum(r.course_code == record.course_code and gpa.is_graded(r) for r in records),
                failed, scenario["difference"], note))
        found.sort(key=lambda c: (not c.failed, -c.gain, gpa.points_for(c.grade, self.policy),
                                  c.course_name))
        return found[:limit] if limit else found

    def best_courses(self, reg, limit=5):
        counted = gpa.counted_attempts(self.records(reg), self.policy)
        return sorted(counted, key=lambda r: (-r.grade_points, -r.credit_hours, r.course_name))[:limit]

    def category_performance(self, reg):
        groups = defaultdict(list)
        for record in gpa.counted_attempts(self.records(reg), self.policy):
            groups[record.category].append((record.credit_hours, record.grade_points))
        return sorted(({"category": name, "gpa": gpa.weighted_gpa(pairs),
                        "credit_hours": sum(h for h, _ in pairs)} for name, pairs in groups.items()),
                      key=lambda row: -row["gpa"])

    def trend(self, reg):
        """Describe the direction of the recorded semester GPAs."""
        history = self.semesters(reg)
        if len(history) < 2:
            return {"direction": "not enough data", "changes": []}
        changes = [(b.semester_name, round(b.semester_gpa - a.semester_gpa, 2))
                   for a, b in zip(history, history[1:])]
        recent = [c for _, c in changes[-2:]]
        if all(c > 0 for c in recent):
            direction = "improving"
        elif all(c < 0 for c in recent):
            direction = "declining"
        else:
            direction = "mixed"
        return {"direction": direction, "changes": changes}

    def recent_activity(self, reg, limit=5):
        history = self.semesters(reg)
        if not history:
            return {"semester": None, "courses": []}
        latest = history[-1]
        courses = [r for r in self.records(reg) if r.semester_id == latest.semester_id]
        return {"semester": latest, "courses": courses[:limit]}
