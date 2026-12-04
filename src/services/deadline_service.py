"""Deadlines: imported records plus each student's own completion changes.

In-app reminders only. Email, Telegram or push notifications would be a new
consumer of `reminders()`; none is implemented.
"""
from dataclasses import dataclass
from datetime import timedelta

from src import config
from src.data.models import Deadline

BUCKETS = ("overdue", "today", "soon", "upcoming", "completed")
SOON_DAYS = 7
_RANK = {"high": 0, "medium": 1, "low": 2}


@dataclass(frozen=True)
class Task:
    deadline: Deadline
    completed: bool
    days_left: int
    bucket: str

    @property
    def when(self):
        if self.days_left == 0:
            return "due today"
        if self.days_left == 1:
            return "due tomorrow"
        if self.days_left > 1:
            return f"due in {self.days_left} days"
        return f"{-self.days_left} day{'s' if self.days_left < -1 else ''} overdue"


def bucket_for(days_left, completed):
    if completed:
        return "completed"
    if days_left < 0:
        return "overdue"
    if days_left == 0:
        return "today"
    return "soon" if days_left <= SOON_DAYS else "upcoming"


class DeadlineService:
    def __init__(self, db, store, today=config.today):
        self.db, self.store, self.today = db, store, today

    def tasks(self, reg):
        """All of the student's tasks, by due date then priority."""
        changes = dict(self.store.query(
            "SELECT deadline_id, status FROM task_state WHERE registration_number=?", (reg,)))
        today = self.today()
        tasks = []
        for item in self.db.deadlines.for_student(reg):
            completed = changes.get(item.deadline_id, item.status) == "completed"
            days = (item.due_date - today).days
            tasks.append(Task(item, completed, days, bucket_for(days, completed)))
        return sorted(tasks, key=lambda t: (t.deadline.due_date, _RANK[t.deadline.priority],
                                            t.deadline.title))

    def get(self, reg, deadline_id):
        return next((t for t in self.tasks(reg) if t.deadline.deadline_id == deadline_id), None)

    def set_completed(self, reg, deadline_id, completed):
        if self.db.deadlines.get(reg, deadline_id) is None:
            raise KeyError("No such task for this student")
        self.store.query("INSERT OR REPLACE INTO task_state VALUES (?, ?, ?, ?)",
                         (reg, deadline_id, "completed" if completed else "pending",
                          self.today().isoformat()))

    def pending(self, reg):
        return [t for t in self.tasks(reg) if not t.completed]

    def between(self, reg, first_days, last_days):
        return [t for t in self.pending(reg) if first_days <= t.days_left <= last_days]

    def until_month_end(self, reg):
        today = self.today()
        end = (today.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        return self.between(reg, 0, (end - today).days)

    def prioritised(self, reg, limit=5):
        """What to do first: due today or within three days, then overdue, then the rest."""
        def order(task):
            group = 0 if 0 <= task.days_left <= 3 else 1 if task.days_left < 0 else 2
            return group, _RANK[task.deadline.priority], abs(task.days_left)
        return sorted(self.pending(reg), key=order)[:limit]

    def reminder_days(self, reg):
        rows = self.store.query("SELECT reminder_days FROM settings WHERE registration_number=?", (reg,))
        return rows[0][0] if rows else max(config.REMINDER_DAYS)

    def set_reminder_days(self, reg, days):
        if days not in config.REMINDER_DAYS:
            raise ValueError("Unknown reminder window")
        self.store.query("INSERT OR REPLACE INTO settings VALUES (?, ?)", (reg, days))

    def reminders(self, reg):
        """Pending tasks that are overdue or inside the student's reminder window."""
        window = self.reminder_days(reg)
        return [t for t in self.pending(reg) if t.days_left <= window]
