"""Pages and JSON endpoints. Every private route reads the student from the session."""
import os
from datetime import datetime
from pathlib import Path

import plotly
from flask import abort, current_app, flash, g, jsonify, redirect, render_template, request, send_file, session, url_for

from src import config
from src.auth.authentication import REGISTRATION_NUMBER, LockedOut, forget_demo_password, password_problem
from src.auth.authorization import check_csrf, current_student, login_required
from src.data.models import DEADLINE_TYPES
from src.services import gpa_service as gpa
from src.services.assistant_service import DEFAULT_SUGGESTIONS

PLOTLY_JS = Path(os.path.dirname(plotly.__file__)) / "package_data" / "plotly.min.js"
HISTORY_LIMIT = 30


def services():
    return current_app.extensions["assistant"]


def first_name():
    return g.student.full_name.split()[0]


def greeting():
    hour = datetime.now().hour
    return "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"


def chart_data(reg):
    history = services().academic.semesters(reg)
    return {"labels": [s.semester_name for s in history],
            "semester": [s.semester_gpa for s in history],
            "cumulative": [s.cumulative_gpa for s in history],
            "hours": [s.semester_credit_hours for s in history],
            "scale": services().academic.policy["scale_max"]}


def login():
    if request.method == "GET":
        if current_student():
            return redirect(url_for("overview"))
        return render_template("login.html")
    check_csrf()
    app = services()
    reg = request.form.get("registration_number", "").strip()[:20]
    password = request.form.get("password", "")[:200]
    shown = reg if REGISTRATION_NUMBER.fullmatch(reg) else ""  # never echo anything else back

    def verify():
        # The password is checked even for unknown numbers, so both take the same work.
        matches = app.provider.authenticate(reg, password)
        return bool(app.db.students.get(reg)) and matches

    try:
        if not app.guard.check(reg, request.remote_addr, verify):
            return render_template("login.html", reg=shown,
                                   error="The registration number or password is incorrect."), 401
    except LockedOut:
        return render_template("login.html", reg=shown,
                               error="Too many failed attempts. Try again in 15 minutes."), 429
    app.sessions.destroy(session.get("token"))
    session.clear()
    session.permanent = True
    session["token"] = app.sessions.create(reg)
    return redirect(url_for("overview"))


@login_required
def logout():
    services().sessions.destroy(session.get("token"))
    session.clear()
    flash("You have been logged out.")
    return redirect(url_for("login"))


@login_required
def overview():
    app, reg = services(), g.student.registration_number
    tasks = app.deadlines.tasks(reg)
    pending = [t for t in tasks if not t.completed]
    reminders = app.deadlines.reminders(reg)
    nearest = next((t for t in reminders if t.days_left >= 0), None)
    return render_template(
        "overview.html", greeting=greeting(), first_name=first_name(),
        summary=app.academic.gpa_summary(reg), progress=app.academic.progress(reg),
        chart=chart_data(reg), nearest=nearest,
        overdue=sum(t.days_left < 0 for t in pending), reminder_count=len(reminders),
        upcoming=pending[:6], completed=[t for t in tasks if t.completed][-3:],
        activity=app.academic.recent_activity(reg),
        added=[t for t in pending if t.days_left >= 0][-3:])


@login_required
def assistant():
    return render_template("assistant.html", history=g.state.get("history", []),
                           first_name=first_name(), suggestions=DEFAULT_SUGGESTIONS + [
                               "Which subjects are hurting my GPA?", "How many credit hours do I have left?"])


@login_required
def ask():
    app, reg = services(), g.student.registration_number
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or not isinstance(body.get("message"), str):
        return jsonify(error="Send a message as text."), 400
    try:
        reply, context, kept = app.assistant.reply(reg, body["message"], g.state.get("context"))
    except Exception:  # never expose internals to the browser
        current_app.logger.exception("assistant failed")
        return jsonify(error="The assistant could not answer that. Please try again."), 500
    history = g.state.get("history", [])
    history += [{"role": "student", "text": kept}, {"role": "assistant", **reply.as_dict()}]
    app.sessions.save_state(session["token"], {"context": context, "history": history[-HISTORY_LIMIT:]})
    return jsonify(reply=reply.as_dict(), message=kept)


@login_required
def reset_chat():
    services().sessions.save_state(session["token"], {})
    return redirect(url_for("assistant"))


@login_required
def records():
    app, reg = services(), g.student.registration_number
    courses = app.academic.records(reg)
    terms = [(s, [c for c in courses if c.semester_id == s.semester_id])
             for s in reversed(app.academic.semesters(reg))]
    return render_template("records.html", terms=terms, current=app.academic.current_courses(reg),
                           progress=app.academic.progress(reg))


@login_required
def analytics():
    app, reg = services(), g.student.registration_number
    academic = app.academic
    options = {r.course_code: r for r in gpa.counted_attempts(academic.records(reg), academic.policy)}
    options.update({r.course_code: r for r in academic.current_courses(reg)})
    categories = academic.category_performance(reg)
    return render_template(
        "analytics.html", chart={**chart_data(reg), "categories": categories},
        summary=academic.gpa_summary(reg), progress=academic.progress(reg),
        weak=academic.weak_courses(reg), best=academic.best_courses(reg),
        trend=academic.trend(reg), advice=app.recommendations.for_student(reg),
        options=sorted(options.values(), key=lambda r: r.course_name),
        grades=list(academic.policy["grade_points"]), policy=academic.policy, categories=categories)


@login_required
def what_if():
    app, reg = services(), g.student.registration_number
    body = request.get_json(silent=True)
    changes = body.get("changes") if isinstance(body, dict) else None
    if not isinstance(changes, dict) or not 1 <= len(changes) <= 8:
        return jsonify(error="Choose between one and eight courses."), 400
    try:
        result = gpa.what_if(app.academic.records(reg), {str(k): str(v) for k, v in changes.items()},
                             app.academic.policy)
    except ValueError:
        return jsonify(error="That course or grade cannot be used in a scenario."), 400
    return jsonify(result)


@login_required
def courses():
    app, reg = services(), g.student.registration_number
    academic = app.academic
    passed = {r.course_code for r in academic.passed_courses(reg)}
    current = academic.current_courses(reg)
    taking = {r.course_code for r in current}
    open_courses = [c for c in app.db.courses.all()
                    if c.course_code not in passed | taking and set(c.prerequisites) <= passed
                    and c.department == g.student.department]
    catalogue = {c.course_code: c for c in app.db.courses.all()}
    return render_template("courses.html", current=current, passed=academic.passed_courses(reg),
                           open_courses=open_courses, catalogue=catalogue,
                           semester_name=lambda sid: academic.semester_name(reg, sid))


@login_required
def deadlines():
    app, reg = services(), g.student.registration_number
    tasks = app.deadlines.tasks(reg)
    view = request.args.get("view", "open")
    course = request.args.get("course", "")
    kind = request.args.get("type", "")
    order = request.args.get("sort", "date")
    shown = [t for t in tasks
             if (not course or t.deadline.course_code == course)
             and (not kind or t.deadline.deadline_type == kind)]
    counts = {name: sum(t.bucket == name for t in shown)
              for name in ("overdue", "today", "soon", "upcoming", "completed")}
    wanted = {"open": ("overdue", "today", "soon", "upcoming"), "overdue": ("overdue",),
              "completed": ("completed",), "all": tuple(counts)}.get(view, ("overdue", "today", "soon", "upcoming"))
    labels = {"overdue": "Overdue", "today": "Due today", "soon": "Due in the next 7 days",
              "upcoming": "Later", "completed": "Completed"}
    if order == "priority":
        rank = {"high": 0, "medium": 1, "low": 2}
        shown.sort(key=lambda t: (rank[t.deadline.priority], t.deadline.due_date))
    groups = [(labels[name], name, [t for t in shown if t.bucket == name]) for name in wanted]
    return render_template(
        "deadlines.html", groups=[g_ for g_ in groups if g_[2]], counts=counts, view=view, course=course,
        kind=kind, order=order, types=DEADLINE_TYPES,
        course_codes=sorted({t.deadline.course_code for t in tasks if t.deadline.course_code}))


@login_required
def set_task(deadline_id):
    app, reg = services(), g.student.registration_number
    try:
        app.deadlines.set_completed(reg, deadline_id, request.form.get("completed") == "1")
    except KeyError:
        abort(404)
    flash("Task updated.")
    target = request.form.get("next", "")
    # Only return to a path on this site.
    safe = (target.startswith("/") and not target.startswith("//") and "\\" not in target
            and not any(c.isspace() or ord(c) < 32 for c in target))
    return redirect(target if safe else url_for("deadlines"))


@login_required
def faq():
    app = services()
    query = request.args.get("q", "").strip()[:200]
    category = request.args.get("category", "")
    categories = app.db.faqs.categories()
    if query:
        entries = [m.faq for m in app.faq_engine.search(query, k=10)]
    else:
        category = category if category in categories else categories[0]
        entries = [f for f in app.db.faqs.all() if f.category == category]
    everything = app.db.faqs.all()
    return render_template("faq.html", query=query, category=category, categories=categories,
                           entries=entries, total=len(everything),
                           answered=sum(f.status != "placeholder" for f in everything))


@login_required
def settings():
    app, reg = services(), g.student.registration_number
    if request.method == "POST":
        if request.form.get("form") == "reminders":
            try:
                app.deadlines.set_reminder_days(reg, int(request.form.get("days", "")))
                flash("Reminder window saved.")
            except ValueError:
                abort(400)
        else:
            change_password(app, reg)
        return redirect(url_for("settings"))
    return render_template("settings.html", reminder_days=app.deadlines.reminder_days(reg),
                           windows=config.REMINDER_DAYS)


def change_password(app, reg):
    current, new = request.form.get("current", "")[:200], request.form.get("new", "")[:200]
    try:
        if not app.guard.check(reg, request.remote_addr, lambda: app.provider.authenticate(reg, current)):
            return flash("The current password is incorrect.")
    except LockedOut:
        return flash("Too many failed attempts. Try again in 15 minutes.")
    problem = password_problem(new) or (None if new == request.form.get("confirm", "")[:200]
                                        else "The two new passwords do not match.")
    if problem:
        return flash(problem)
    app.provider.set_password(reg, new)
    forget_demo_password(app.store.path.parent, reg)
    # Every old token stops working, including the one that made this request.
    state = g.state
    app.sessions.destroy_all(reg)
    session["token"] = app.sessions.create(reg)
    app.sessions.save_state(session["token"], state)
    flash("Password changed. Other sessions were signed out.")


def plotly_js():
    return send_file(PLOTLY_JS, mimetype="text/javascript", max_age=86400)


def register(app):
    app.add_url_rule("/login", view_func=login, methods=["GET", "POST"])
    app.add_url_rule("/logout", view_func=logout, methods=["POST"])
    app.add_url_rule("/", view_func=overview)
    app.add_url_rule("/assistant", view_func=assistant)
    app.add_url_rule("/api/assistant", view_func=ask, methods=["POST"])
    app.add_url_rule("/assistant/reset", view_func=reset_chat, methods=["POST"])
    app.add_url_rule("/records", view_func=records)
    app.add_url_rule("/analytics", view_func=analytics)
    app.add_url_rule("/api/whatif", view_func=what_if, methods=["POST"])
    app.add_url_rule("/courses", view_func=courses)
    app.add_url_rule("/deadlines", view_func=deadlines)
    app.add_url_rule("/deadlines/<deadline_id>/status", view_func=set_task, methods=["POST"])
    app.add_url_rule("/faq", view_func=faq)
    app.add_url_rule("/settings", view_func=settings, methods=["GET", "POST"])
    app.add_url_rule("/vendor/plotly.js", view_func=plotly_js)
