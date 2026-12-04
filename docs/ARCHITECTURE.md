# Architecture and contracts

A server-rendered Flask application. The browser only ever receives the data of the logged-in
student. No language-model APIs and no pretrained embeddings.

```
browser -> Flask routes (src/web) -> auth guard -> services -> repositories -> CSV files
                                                     |                          (later PostgreSQL)
                                                     +-> nlp (routing, FAQ retrieval)
                                                     +-> SQLite instance/app.db (password hashes, task state)
```

| Path | Responsibility |
|---|---|
| `src/data/models.py` | dataclasses (fixed contract) |
| `src/data/loaders.py`, `validators.py`, `repositories.py` | CSV to validated records |
| `src/auth/` | bcrypt password store, login, session guard, authorization |
| `src/nlp/` | preprocessing, TF-IDF, baseline, FAQ retrieval, intent routing, word vectors |
| `src/evaluation/` | metrics, threshold calibration, error analysis |
| `src/services/` | GPA, academic analysis, deadlines, recommendations, assistant |
| `src/web/` | Flask app factory and routes |
| `frontend/templates`, `frontend/static` | HTML, CSS, JavaScript |
| `data/` | synthetic demonstration CSVs; `data/nlp/` NLP training and test files |
| `config/gpa_policy.json` | configurable grading policy |

## CSV files (UTF-8, header row)

- `students.csv`: the fields of `Student`, in that order.
- `student_semesters.csv`: `Semester`. Only completed semesters.
- `student_courses.csv`: `CourseRecord`. Current-semester courses are `in_progress`.
- `student_deadlines.csv`: `Deadline` (`due_date` ISO).
- `courses.csv`: `Course` (`prerequisites` separated by `;`).
- `faq_dataset.csv`: `FAQ` (`keywords` separated by `;`). Placeholder answers start with
  `[PLACEHOLDER - VERIFY]`, have status `placeholder`, empty source and last_verified.

## Repository contract (`src/data/repositories.py`)

```python
class Database:                      # loads and validates once; raises ValueError listing problems
    def __init__(self, data_dir=config.DATA_DIR): ...
    students: StudentRepository      # .get(reg) -> Student | None; .registration_numbers() -> list[str]
    courses: CourseRepository        # .get(code) -> Course | None; .all() -> list[Course]
    records: AcademicRecordRepository  # .semesters(reg) -> list[Semester] oldest first
                                     # .courses(reg) -> list[CourseRecord] oldest first
    deadlines: DeadlineRepository    # .for_student(reg) -> list[Deadline] by due date
                                     # .get(reg, deadline_id) -> Deadline | None (None if not theirs)
    faqs: FAQRepository              # .all() -> list[FAQ]; .get(id) -> FAQ | None; .categories() -> list[str]
```

## NLP contract (`src/nlp/`)

```python
# retrieval.py
@dataclass(frozen=True) class Match: faq: FAQ; score: float
class FAQEngine:
    threshold: float
    def search(self, question, k=3) -> list[Match]      # best first, only scores > 0
    def accepts(self, score) -> bool
def build_engine(faqs, variant="improved", threshold=None) -> FAQEngine
    # variant "baseline" | "improved"; threshold None = calibrated on validation questions

# intent_classifier.py
ACTION_INTENT: dict[str, str]        # action -> intent, see below
@dataclass(frozen=True) class IntentResult: action: str; intent: str; score: float; ranked: list  # [(action, score)]
class IntentClassifier:
    @classmethod
    def train(cls, path=config.NLP_DIR / "intent_train.csv") -> "IntentClassifier"
    def predict(self, text) -> IntentResult   # below its threshold: action "unsupported"
```

Intents and actions:

| intent | actions |
|---|---|
| general_faq | general_faq |
| personal_info | current_gpa, semester_gpa, previous_semester_gpa, gpa_history, gpa_change, best_semester, worst_semester, credits_remaining, credits_completed, program_progress, completed_courses, current_courses, academic_status, profile |
| performance_analysis | weak_courses, best_courses, performance_trend |
| gpa_calculation | what_if, target_gpa |
| course_info | course_details, course_prerequisites |
| deadline_query | deadlines_all, deadlines_today, deadlines_tomorrow, deadlines_week, deadlines_month, deadlines_overdue, deadlines_exams, deadlines_assignments, deadline_next_project, deadline_priority |
| recommendation | improve_gpa, study_focus |
| unsupported | unsupported |

"What is my GPA?" is personal (`current_gpa`); "How is GPA calculated?" is `general_faq`.
Words such as my, I, how therefore matter for routing.

Files in `data/nlp/`: `intent_train.csv` (`text,action`), `intent_test.csv`
(`text,action,split` with split validation|test), `faq_paraphrases.csv`
(`test_id,faq_id,question,author,split`), `faq_oos.csv` (`test_id,question,type,split`).

## Rules

Python 3.12; installed packages only (flask, bcrypt, pandas, numpy, scikit-learn, nltk, plotly,
matplotlib, pytest, python-dotenv). Nothing may be downloaded or installed. No emojis anywhere.
Never invent university policy. Keep code simple and short; no abstraction without a second use.
Run tests with `PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider`.
