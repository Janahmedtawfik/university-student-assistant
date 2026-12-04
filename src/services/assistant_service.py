"""The conversational assistant: privacy checks, intent routing and one handler per action.

Routing is data driven: the intent classifier names an action and the matching
method (registered with @handles) answers from the logged-in student's records
or from the knowledge base. Nothing is generated; every sentence is a template
filled with retrieved or computed values.
"""
import re
from dataclasses import asdict, dataclass, field

from src.nlp.intent_classifier import ACTION_INTENT
from src.services import gpa_service as gpa
from src.services import text_matching as match
from src.services.academic_service import TARGET_GRADE

UNKNOWN = ("I don't know the answer to that question. "
           "Please contact your department administration.")
NOT_CONFIRMED = ("There is no confirmed answer to this question yet. "
                 "Please contact your department administration.")
OWN_ONLY = "I can only show your own academic records."
MAX_LENGTH = 500

# Any message that talks about a password is never stored, because no pattern can find
# every way of writing one. _SECRET catches the obvious "here it is" forms and warns.
_PASSWORD_WORD = r"(?<![a-z])(?:pass\s?words?|passwd|pwd|passcode|pin(?:\s?code)?)(?![a-z])"
_MENTIONS_PASSWORD = re.compile(_PASSWORD_WORD, re.IGNORECASE)
_SECRET = re.compile(_PASSWORD_WORD + r"\s*(?:(?:is|was)(?![a-z])|['\u2019]s|[:=-])\s*\S+", re.IGNORECASE)
NOT_KEPT = "[a message about passwords: its text was not kept]"
_OTHER_PERSON = re.compile(
    r"\b(another|other|someone else'?s?|my friend'?s?|my classmate'?s?)\s+(student'?s?\s+)?"
    r"(gpa|grades?|records?|marks|courses|deadlines)\b|"
    r"\b(?!(?:what|that|it|there|here|let|semester|term|year|course|class|today|week|month|university|program)\b)"
    r"[a-z]+['’]s\s+(?:(?:current|cumulative|semester|latest|last|previous|overall)\s+)*(gpa|grades|records?|marks|transcript)\b", re.IGNORECASE)
_REFERS_BACK = re.compile(r"\b(them|those|these|it|that|they|ones)\b", re.IGNORECASE)
# (wording, previous actions, action) used only when the classifier is unsure.
FOLLOW_UPS = (
    (r"improve|better|fix|raise", ("weak_courses", "study_focus", "worst_semester"), "improve_gpa"),
    (r"improve|change|more|less|difference|compare", ("current_gpa", "semester_gpa", "gpa_history"), "gpa_change"),
    (r"prerequisite|require", ("course_details",), "course_prerequisites"),
)
SUGGESTIONS = {
    "current_gpa": ["How much did it change this semester?", "What were my worst subjects?"],
    "gpa_change": ["Show my GPA history", "Which was my best semester?"],
    "weak_courses": ["How can I improve them?", "What is my current GPA?"],
    "improve_gpa": ["What should I do today?", "How is GPA calculated?"],
    "credits_remaining": ["Which courses am I taking now?", "What are the graduation requirements?"],
    "deadlines_all": ["What should I prioritise today?", "Which assignments are overdue?"],
}
DEFAULT_SUGGESTIONS = ["What is my current GPA?", "What deadlines do I have this week?",
                       "How do I register for courses at the start of a semester?"]


@dataclass
class Reply:
    text: str
    items: list = field(default_factory=list)
    table: dict | None = None       # {"columns": [...], "rows": [[...]]}
    chart: dict | None = None       # {"labels": [...], "semester": [...], "cumulative": [...]}
    links: list = field(default_factory=list)
    calculation: list = field(default_factory=list)  # shown in an expandable section
    note: str = ""
    suggestions: list = field(default_factory=list)
    action: str = ""
    intent: str = ""
    details: dict = field(default_factory=dict)      # technical routing information

    def as_dict(self):
        return asdict(self)


def handles(*actions):
    def mark(function):
        function.actions = actions
        return function
    return mark


class Assistant:
    def __init__(self, db, academic, deadlines, recommendations, classifier, faq_engine):
        self.db, self.academic, self.deadlines = db, academic, deadlines
        self.recommendations = recommendations
        self.classifier, self.faqs = classifier, faq_engine
        self.handlers = {}
        for name in dir(self):
            for action in getattr(getattr(type(self), name, None), "actions", ()):
                self.handlers[action] = getattr(self, name)

    # -- routing ---------------------------------------------------------

    def reply(self, reg, text, context=None):
        """Answer one message. Returns (Reply, new_context, text safe to keep)."""
        context = dict(context or {})
        text = (text or "").strip()
        # Looked for in the whole message, before any other check can return it.
        if _SECRET.search(text):
            return (Reply("Please never send passwords in chat. I did not keep that message. "
                          "You can change your password under Settings.", suggestions=DEFAULT_SUGGESTIONS),
                    context, NOT_KEPT)
        kept = NOT_KEPT if _MENTIONS_PASSWORD.search(text) else text[:MAX_LENGTH]
        problem = self._input_problem(text)
        if problem:
            return Reply(problem, suggestions=DEFAULT_SUGGESTIONS), context, kept
        numbers = set(re.findall(r"(?<!\d)\d{6}(?!\d)", text))
        if _OTHER_PERSON.search(text) or numbers - {reg} or self._names_another_student(reg, text):
            return Reply(OWN_ONLY, suggestions=DEFAULT_SUGGESTIONS), context, kept

        prediction = self.classifier.predict(text)
        action = self._follow_up(text, prediction, context)
        reply = None
        if action == "unsupported":
            reply = self._from_knowledge(text, strict=True)
        if reply is None:
            handler = self.handlers.get(action, self.handlers["unsupported"])
            reply = handler(reg, text, context, action)
        reply.action = reply.action or action
        reply.intent = ACTION_INTENT.get(reply.action, "unsupported")
        reply.details = {"routed to": reply.intent, "action": reply.action,
                         "routing score": round(float(prediction.score), 2), **reply.details}
        reply.suggestions = reply.suggestions or SUGGESTIONS.get(reply.action, DEFAULT_SUGGESTIONS)
        if reply.action != "unsupported":
            context["action"] = reply.action
        return reply, context, kept

    def _names_another_student(self, reg, text):
        def parts(number):
            return {w for w in re.findall(r"[a-z]+", self._student(number).full_name.lower()) if len(w) > 2}

        words = set(re.findall(r"[a-z]+", text.lower())) - parts(reg)
        return any(words & parts(other) for other in self.db.students.registration_numbers() if other != reg)

    @staticmethod
    def _input_problem(text):
        if not text:
            return "Please type a question."
        if len(text) > MAX_LENGTH:
            return f"Please keep your question under {MAX_LENGTH} characters."
        if not any(c.isalnum() for c in text):
            return "Please type a question that contains words."
        return None

    def _follow_up(self, text, prediction, context):
        previous = context.get("action")
        if previous and (prediction.action == "unsupported" or
                         (prediction.action == "general_faq" and _REFERS_BACK.search(text))):
            for wording, after, action in FOLLOW_UPS:
                if previous in after and _REFERS_BACK.search(text) and re.search(wording, text, re.I):
                    return action
        return prediction.action

    # -- helpers ---------------------------------------------------------

    def _student(self, reg):
        return self.db.students.get(reg)

    def _own_courses(self, reg):
        codes = {r.course_code for r in self.academic.records(reg)}
        return [c for c in self.db.courses.all() if c.course_code in codes]

    @staticmethod
    def _no_history():
        return Reply("There are no completed semesters in your record yet, so this is not available.")

    @staticmethod
    def _task_table(tasks):
        return {"columns": ["Task", "Type", "Course", "Due", "Status"],
                "rows": [[t.deadline.title, t.deadline.deadline_type, t.deadline.course_code or "-",
                          t.deadline.due_date.strftime("%d %b %Y"), t.when] for t in tasks]}

    def _from_knowledge(self, text, strict=False):
        matches = self.faqs.search(text, k=3)
        accepted = bool(matches) and self.faqs.accepts(matches[0].score)
        if strict and not accepted:
            return None
        details = {"closest FAQ": matches[0].faq.question,
                   "similarity": round(float(matches[0].score), 2)} if matches else {}
        if not accepted:
            return Reply(UNKNOWN, action="unsupported", details=details,
                         suggestions=[m.faq.question for m in matches] or DEFAULT_SUGGESTIONS)
        faq = matches[0].faq
        details["matched"] = "knowledge base"
        if faq.status == "placeholder":
            return Reply(NOT_CONFIRMED, note=f"Closest question: {faq.question}",
                         action="general_faq", details=details)
        note = ("Verified answer." if faq.status == "verified"
                else "Read on aast.edu; not confirmed by the department.")
        return Reply(faq.answer, note=f"{note} Matched question: {faq.question}",
                     links=[s for s in faq.source.split(" ; ") if s.startswith("https://")],
                     action="general_faq", details=details,
                     suggestions=[m.faq.question for m in matches[1:]])

    # -- general and unsupported -----------------------------------------

    @handles("general_faq")
    def general_faq(self, reg, text, context, action):
        return self._from_knowledge(text)

    @handles("unsupported")
    def unsupported(self, reg, text, context, action):
        return Reply(UNKNOWN, action="unsupported")

    # -- personal records ------------------------------------------------

    @handles("current_gpa", "semester_gpa", "previous_semester_gpa", "gpa_history", "gpa_change",
             "best_semester", "worst_semester")
    def gpa_questions(self, reg, text, context, action):
        summary = self.academic.gpa_summary(reg)
        if not summary:
            return self._no_history()
        history = self.academic.semesters(reg)
        latest, previous = summary["latest"], summary["previous"]
        named = match.semester_mentioned(text)
        if named and action in ("semester_gpa", "current_gpa", "previous_semester_gpa"):
            for item in history:
                if item.semester_name == named:
                    return Reply(f"In {named} your semester GPA was {item.semester_gpa:.2f} and your "
                                 f"cumulative GPA at the end of it was {item.cumulative_gpa:.2f}.",
                                 action="semester_gpa")
            return Reply(f"I have no completed results for {named} in your record.", action="semester_gpa")
        if action == "current_gpa":
            return Reply(f"Your current cumulative GPA is {summary['cumulative']:.2f}. In your latest "
                         f"completed semester, {latest.semester_name}, your semester GPA was "
                         f"{latest.semester_gpa:.2f}.")
        if action == "semester_gpa":
            return Reply(f"Your latest semester GPA ({latest.semester_name}) is {latest.semester_gpa:.2f}.")
        if action in ("previous_semester_gpa", "gpa_change") and not previous:
            return Reply(f"Only {latest.semester_name} is recorded, so there is nothing to compare it with.")
        if action == "previous_semester_gpa":
            return Reply(f"In {previous.semester_name}, the semester before your latest one, your semester "
                         f"GPA was {previous.semester_gpa:.2f}.")
        if action == "gpa_change":
            def moved(value):
                return "stayed the same" if value == 0 else f"{'rose' if value > 0 else 'fell'} by {abs(value):.2f}"
            return Reply(
                f"Between {previous.semester_name} and {latest.semester_name} your cumulative GPA "
                f"{moved(summary['cumulative_change'])} and your semester GPA {moved(summary['semester_change'])}.",
                calculation=[f"Cumulative: {previous.cumulative_gpa:.2f} to {latest.cumulative_gpa:.2f}",
                             f"Semester: {previous.semester_gpa:.2f} to {latest.semester_gpa:.2f}"])
        if action in ("best_semester", "worst_semester"):
            item = summary["best" if action == "best_semester" else "worst"]
            word = "highest" if action == "best_semester" else "lowest"
            return Reply(f"Your {word} semester GPA was {item.semester_gpa:.2f} in {item.semester_name}.")
        return Reply(
            "Here is your GPA progression.",
            table={"columns": ["Semester", "Semester GPA", "Cumulative GPA"],
                   "rows": [[s.semester_name, f"{s.semester_gpa:.2f}", f"{s.cumulative_gpa:.2f}"]
                            for s in history]},
            chart={"labels": [s.semester_name for s in history],
                   "semester": [s.semester_gpa for s in history],
                   "cumulative": [s.cumulative_gpa for s in history]})

    @handles("credits_remaining", "credits_completed", "program_progress")
    def credit_questions(self, reg, text, context, action):
        p = self.academic.progress(reg)
        lead = {"credits_remaining": f"You have {p['remaining']} credit hours remaining.",
                "credits_completed": f"You have completed {p['completed']} credit hours.",
                "program_progress": f"You have completed {p['percent']}% of your program."}[action]
        extra = f" You are taking {p['in_progress']} more this semester." if p["in_progress"] else ""
        return Reply(f"{lead} That is {p['completed']} of {p['total']} completed, "
                     f"{p['remaining']} to go.{extra}",
                     calculation=[f"{p['total']} required - {p['completed']} passed = {p['remaining']} remaining",
                                  "Credit hours in progress are not counted until passed."],
                     note="Finishing the credit hours alone may not satisfy every graduation requirement.")

    @handles("completed_courses", "current_courses")
    def course_lists(self, reg, text, context, action):
        current = action == "current_courses"
        courses = self.academic.current_courses(reg) if current else self.academic.passed_courses(reg)
        if not courses:
            return Reply("No courses of that kind are recorded for you.")
        rows = [[r.course_code, r.course_name, str(r.credit_hours),
                 self.academic.semester_name(reg, r.semester_id), r.grade or "in progress"] for r in courses]
        lead = (f"You are taking {len(courses)} courses this semester." if current
                else f"You have passed {len(courses)} courses.")
        return Reply(lead, table={"columns": ["Code", "Course", "Hours", "Semester", "Grade"], "rows": rows})

    @handles("academic_status", "profile")
    def profile_questions(self, reg, text, context, action):
        s = self._student(reg)
        if action == "academic_status":
            return Reply(f"Your recorded academic status is: {s.academic_status}. "
                         f"Registration: {s.registration_status}.")
        return Reply(f"You are {s.full_name}, {s.major}, {s.department}, academic year {s.academic_year}.",
                     items=[f"Enrolled: {s.enrollment_year}", f"Status: {s.academic_status}",
                            f"Registration: {s.registration_status}", f"Email: {s.email}"])

    # -- analysis and recommendations ------------------------------------

    @handles("weak_courses", "best_courses", "performance_trend")
    def analysis(self, reg, text, context, action):
        if not self.academic.semesters(reg):
            return self._no_history()
        if action == "best_courses":
            rows = [[r.course_name, r.grade, str(r.credit_hours)] for r in self.academic.best_courses(reg)]
            return Reply("These are your strongest recorded courses.",
                         table={"columns": ["Course", "Grade", "Hours"], "rows": rows})
        if action == "performance_trend":
            trend = self.academic.trend(reg)
            return Reply(f"Your recent semester results are {trend['direction']}.",
                         items=[f"{name}: {change:+.2f} semester GPA" for name, change in trend["changes"]])
        weak = self.academic.weak_courses(reg)
        if not weak:
            context.pop("courses", None)
            return Reply(f"No counted course in your record is below B-, so nothing stands out as weak.")
        context["courses"] = [c.course_code for c in weak]
        return Reply(
            "These recorded courses are the ones holding your GPA down most, failed courses first, "
            "then by how much a better grade would help.",
            table={"columns": ["Course", "Grade", "Hours", "Semester", f"GPA change with {TARGET_GRADE}"],
                   "rows": [[c.course_name, c.grade, str(c.credit_hours), c.semester, f"{c.gain:+.2f}"]
                            for c in weak]},
            items=[f"{c.course_name}: {c.repeat_note}" for c in weak],
            note="The lowest grade is not always the best course to repeat: credit hours and repeat rules matter.")

    @handles("improve_gpa", "study_focus")
    def improvement(self, reg, text, context, action):
        if not self.academic.semesters(reg):
            return self._no_history()
        weak = self.academic.weak_courses(reg, limit=0)
        chosen = [c for c in weak if c.course_code in context.get("courses", [])]
        weak = (chosen if chosen and _REFERS_BACK.search(text) else weak)[:3]
        advice = self.recommendations.for_student(reg)
        calculation, extra = [], {}
        if weak:
            context["courses"] = [c.course_code for c in weak]
            extra = gpa.what_if(self.academic.records(reg), {c.course_code: TARGET_GRADE for c in weak},
                                self.academic.policy)
            calculation = [f"Scenario: {TARGET_GRADE} in " + ", ".join(c.course_name for c in weak),
                           f"Cumulative GPA {extra['before']:.2f} to about {extra['after']:.2f} "
                           f"({extra['difference']:+.2f})", *extra["assumptions"]]
        if not advice:
            return Reply("Your records show no specific weak point to act on.")
        lead = "Based on your records, this is where effort is most likely to count."
        if weak:
            lead += (f" Reaching {TARGET_GRADE} in {len(weak)} of your weakest courses would take your "
                     f"cumulative GPA to about {extra['after']:.2f}, if repeats are allowed.")
        return Reply(lead, items=[f"{a.title}. {a.reason}" for a in advice], calculation=calculation,
                     note="These are estimates, not a promise. Check repeat rules with your advisor.")

    # -- GPA calculations -------------------------------------------------

    @handles("what_if")
    def what_if(self, reg, text, context, action):
        records = self.academic.records(reg)
        mentioned = match.find_courses(text, self._own_courses(reg))
        if not mentioned and len(context.get("courses", [])) >= 1:
            mentioned = [self.db.courses.get(context["courses"][0])]
        if not mentioned:
            return Reply("Name one of your courses and a grade, for example: "
                         "\"What if I got a B+ in " + self._example_course(reg) + "?\"")
        grades = match.target_grades(text, self.academic.policy["grade_points"])
        if not grades:
            course = mentioned[0]
            rows = []
            for grade in ("B", "B+", "A-", "A"):
                try:
                    result = gpa.what_if(records, {course.course_code: grade}, self.academic.policy)
                except ValueError:
                    return Reply(f"{course.course_name} has no graded or current attempt to change.")
                rows.append([grade, f"{result['after']:.2f}", f"{result['difference'] or 0:+.2f}"])
            context["courses"] = [course.course_code]
            return Reply(f"Which grade? Here is the effect of a few on {course.course_name}.",
                         table={"columns": ["Grade", "Cumulative GPA", "Change"], "rows": rows})
        changes = {c.course_code: grades[min(i, len(grades) - 1)] for i, c in enumerate(mentioned)}
        try:
            result = gpa.what_if(records, changes, self.academic.policy)
        except ValueError:
            return Reply("One of those courses has no graded or current attempt in your record.")
        context["courses"] = list(changes)
        wanted = ", ".join(f"{grades[min(i, len(grades) - 1)]} in {c.course_name}" for i, c in enumerate(mentioned))
        if result["before"] is None:
            return Reply(f"With {wanted}, your cumulative GPA would be about {result['after']:.2f}.",
                         calculation=result["assumptions"])
        return Reply(f"With {wanted}, your cumulative GPA would go from {result['before']:.2f} to about "
                     f"{result['after']:.2f} ({result['difference']:+.2f}).",
                     calculation=result["assumptions"], note="An estimate under the assumptions listed.")

    def _example_course(self, reg):
        weak = self.academic.weak_courses(reg, limit=1)
        own = self._own_courses(reg)
        return weak[0].course_name if weak else own[0].course_name if own else "one of your courses"

    @handles("target_gpa")
    def target_gpa(self, reg, text, context, action):
        policy = self.academic.policy
        target = match.target_number(text, policy["scale_max"])
        if target is None:
            return Reply("Tell me the cumulative GPA you want to reach, for example 3.50.")
        records = self.academic.records(reg)
        current = self.academic.current_courses(reg)
        hours = sum(r.credit_hours for r in current) or self.academic.progress(reg)["remaining"]
        if not hours:
            return Reply("There are no current or remaining credit hours to plan with.")
        result = gpa.required_average(records, target, hours, policy)
        period = "this semester's" if current else "your remaining"
        if not result["possible"]:
            text_out = (f"A cumulative GPA of {target:.2f} cannot be reached with {period} {hours} credit "
                        f"hours alone: it would need an average of {result['needed']:.2f}.")
        elif result["needed"] <= 0:
            text_out = f"You would stay at or above {target:.2f} whatever you score in {period} {hours} credit hours."
        else:
            letters = [g for g, p in sorted(policy["grade_points"].items(), key=lambda i: i[1])
                       if p >= result["needed"] - 1e-9]
            text_out = (f"To reach {target:.2f} you need an average of {result['needed']:.2f} grade points "
                        f"(about {letters[0]}) across {period} {hours} credit hours.")
        return Reply(text_out, calculation=[f"Future credit hours assumed: {hours}", "Repeated courses are not included."],
                     note="" if policy["verified"] else "Estimate: the grading rules are not confirmed by the registrar.")

    # -- courses ----------------------------------------------------------

    @handles("course_details", "course_prerequisites")
    def course_questions(self, reg, text, context, action):
        mentioned = match.find_courses(text, self.db.courses.all())
        if not mentioned and context.get("courses"):
            mentioned = [self.db.courses.get(context["courses"][0])]
        if not mentioned:
            return self._from_knowledge(text)
        course = mentioned[0]
        context["courses"] = [course.course_code]
        mine = [r for r in self.academic.records(reg) if r.course_code == course.course_code]
        state = "You have not taken it."
        if mine:
            last = mine[-1]
            state = ("You are taking it now." if last.course_status == "in_progress"
                     else f"Your latest recorded result is {last.grade}.")
        passed = {r.course_code for r in self.academic.passed_courses(reg)}
        needed = [f"{self.db.courses.get(c).course_name} ({c}): {'passed' if c in passed else 'not passed yet'}"
                  for c in course.prerequisites]
        if action == "course_prerequisites":
            lead = (f"{course.course_name} has these prerequisites." if needed
                    else f"{course.course_name} has no recorded prerequisite.")
        else:
            lead = f"{course.course_name} ({course.course_code}), {course.credit_hours} credit hours. {course.course_description}"
        return Reply(f"{lead} {state}", items=needed,
                     note="Course catalogue entries are synthetic demonstration data.")

    # -- deadlines --------------------------------------------------------

    @handles("deadlines_all", "deadlines_today", "deadlines_tomorrow", "deadlines_week", "deadlines_month",
             "deadlines_overdue", "deadlines_exams", "deadlines_assignments", "deadline_next_project",
             "deadline_priority")
    def deadline_questions(self, reg, text, context, action):
        service = self.deadlines
        pending = service.pending(reg)
        selections = {
            "deadlines_all": (lambda: pending, "pending tasks"),
            "deadlines_today": (lambda: service.between(reg, 0, 0), "tasks due today"),
            "deadlines_tomorrow": (lambda: service.between(reg, 1, 1), "tasks due tomorrow"),
            "deadlines_week": (lambda: service.between(reg, 0, 7), "tasks due in the next 7 days"),
            "deadlines_month": (lambda: service.until_month_end(reg), "tasks due before the end of the month"),
            "deadlines_overdue": (lambda: [t for t in pending if t.days_left < 0], "overdue tasks"),
            "deadlines_exams": (lambda: [t for t in pending if t.deadline.deadline_type == "exam"
                                         and t.days_left >= 0], "upcoming exams"),
            "deadlines_assignments": (lambda: [t for t in pending if t.deadline.deadline_type
                                               in ("assignment", "project")], "unfinished assignments and projects"),
            "deadline_next_project": (lambda: [t for t in pending if t.deadline.deadline_type == "project"
                                               and t.days_left >= 0], "upcoming project deadlines"),
            "deadline_priority": (lambda: service.prioritised(reg), "tasks to tackle, in suggested order"),
        }
        select, label = selections[action]
        tasks = select()
        # "What exams do I have this month?" asks for one type inside a time window.
        words = match.normalise(text).split()
        if action in ("deadlines_today", "deadlines_tomorrow", "deadlines_week",
                      "deadlines_month", "deadlines_overdue"):
            kinds = [kind for kind in ("exam", "assignment", "project")
                     if kind in words or kind + "s" in words]
            if kinds:
                tasks = [t for t in tasks if t.deadline.deadline_type in kinds]
                label = label.replace("tasks", " and ".join(kind + "s" for kind in kinds), 1)
        mentioned = {c.course_code for c in match.find_courses(text, self._own_courses(reg))}
        if mentioned:
            tasks = [t for t in tasks if t.deadline.course_code in mentioned]
            label += " for " + ", ".join(sorted(mentioned))
        if action == "deadline_next_project":
            tasks = tasks[:1]
        if not tasks:
            return Reply(f"Your records show no {label}.")
        if action == "deadline_next_project":
            task = tasks[0]
            return Reply(f"Your next project deadline is {task.deadline.title} on "
                         f"{task.deadline.due_date:%d %B %Y}, {task.when}.", table=self._task_table(tasks))
        overdue = sum(t.days_left < 0 for t in tasks)
        if len(tasks) == 1:
            for plural, single in (("tasks", "task"), ("exams", "exam"), ("assignments", "assignment"),
                                   ("projects", "project")):
                label = label.replace(plural, single)
        lead = f"You have {len(tasks)} {label}."
        if overdue and action != "deadlines_overdue":
            lead += f" {overdue} of them {'is' if overdue == 1 else 'are'} overdue."
        return Reply(lead, table=self._task_table(tasks))
