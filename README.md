# University Student Assistant

Project P05. A student portal, academic advisor, university knowledge base, GPA analytics and
conversational assistant in one local web application, built with classical NLP only
(no LLM APIs, no pretrained embeddings).

**It is an academic prototype. All student records are synthetic. It is not connected to any
university system.**

## Run it

Python 3.11 or newer.

**Windows:** double-click `start.bat`. The first start installs what is missing, which needs the
internet once. After that it runs without any internet connection, and it costs nothing: everything
runs on your own computer. The browser opens at http://127.0.0.1:8600; close the black window to
stop. Only the source links under FAQ answers need the internet.

**Other systems, or by hand:**

```powershell
python scripts/setup_offline.py
```

```powershell
python app.py
```

Open http://127.0.0.1:8600.

The credentials file is the one place where demonstration passwords exist as readable text. It is
for synthetic accounts only: set `DEMO_PASSWORD` to avoid creating it, and delete it before sharing
the folder. A student's line is removed when that student changes their password.

On the first start each demonstration student gets a random password, written to
`instance/demo_credentials.txt` (ignored by git). The main demonstration account is registration
number `123456` (Jana Ahmed). To use one shared password instead, copy `.env.example` to `.env`
and set `DEMO_PASSWORD` before the first start. `python app.py --reset-passwords` issues new ones.

The synthetic deadlines are built around **4 December 2026**. Set `APP_TODAY=2026-12-04` in `.env`
to see the same overdue, today and upcoming tasks on any date, or regenerate the data:

```powershell
python scripts/generate_demo_data.py --today 2027-03-01
```

### Students worth trying

| Registration number | What it shows |
|---|---|
| 123456 | Rising GPA, weak earlier courses, deadlines of every type |
| 201026, 246224 | Academic probation |
| 210857 | A failed course that was repeated |
| 264259 | Only one completed semester |
| 226753 | No deadlines (empty states) |
| 295761 | Near graduation |

### Command line, tests and evaluation

```powershell
python -m pytest -q
```

```powershell
python scripts/evaluate_nlp.py
```

### Classmate paraphrases and department review

```powershell
python scripts/collect_course_data.py make
```

This writes sheets to `collection/`. Each classmate fills in one sheet; save the filled copies
as `collection/filled/c01.csv`, `c02.csv` and so on (codes, not names), then:

```powershell
python scripts/collect_course_data.py add collection/filled/*.csv
```

```powershell
python scripts/evaluate_nlp.py
```

The paraphrases used so far were written by AI, and the department has not confirmed the FAQs.

## Put it online

### PythonAnywhere (free)

[PythonAnywhere's Beginner plan](https://www.pythonanywhere.com/pricing/) costs nothing. It gives
one web app at `your-username.pythonanywhere.com`, and the app has to be extended by hand every
month on the Web tab. The application uses the packages already installed there, so nothing large
has to fit in the 512 MB of storage.

1. Create a Beginner account. The username becomes part of the address.
2. Open a Bash console and run:

       git clone https://github.com/Janahmedtawfik/university-student-assistant.git

3. On the Web tab, add a new web app: **Manual configuration**, **Python 3.13**. Leave the
   virtualenv empty.
4. Back in the console, run this and choose the demonstration password when asked:

       cd university-student-assistant
       python3.13 scripts/setup_pythonanywhere.py

5. On the Web tab, turn on **Force HTTPS** and press **Reload**.

The script stores only the bcrypt hash of the password. Choose one that cannot be guessed:
registration numbers are listed in this file. To update the site later, run `git pull` in the
folder and press Reload. These steps follow PythonAnywhere's help pages; they have not yet been
run on a real account.

### Render

`render.yaml`, `wsgi.py` and `requirements-hosting.txt` prepare the application for
[Render](https://render.com). It has a free plan, but when this was tried on 5 December 2026
Render asked for a payment card (verified with a temporary $1 authorisation) before creating the
service, so it has not been deployed or tested there.

The host must set `DEMO_PASSWORD` (10 to 72 characters; every demonstration account uses it) and
`SECURE_COOKIES=1`. Choose a password that cannot be guessed: registration numbers are listed in
this file. On a free host that does not keep files, completed tasks and changed passwords are lost
at each restart. Use only the synthetic data online. `start.bat` remains the offline way.

## Architecture

```
Browser  ->  Flask pages and JSON  ->  services  ->  repositories  ->  CSV records
                    |                      |
                    |                      +--> NLP: intent classifier, FAQ retrieval
                    +--> authentication, server-side sessions, task state (SQLite)
```

| Folder | Responsibility |
|---|---|
| `src/data` | Typed models, CSV loading, validation, repositories |
| `src/nlp` | Preprocessing, TF-IDF retrieval, baseline, intent classifier, self-trained embeddings |
| `src/services` | GPA engine, academic summaries, recommendations, deadlines, assistant routing |
| `src/auth` | Password hashing, sessions, throttling, route protection, CSRF |
| `src/web`, `frontend` | Routes, templates, stylesheet, small scripts, Plotly charts |
| `src/evaluation` | Metrics, threshold calibration, error analysis |
| `config/gpa_policy.json` | Grade points, repeat rule, probation and load limits |

The contracts between these layers are written down in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
To move to PostgreSQL or a university API, replace the repositories behind `Database`; services and
pages only use their methods.

## Data model

`students.csv`, `student_semesters.csv`, `student_courses.csv`, `student_deadlines.csv`,
`courses.csv` and `faq_dataset.csv` in `data/`. Loading validates foreign keys, duplicates, missing
values and invalid values, and recalculates GPA and credit-hour totals; the application refuses to
start on inconsistent data and lists the problems.

**Semester GPA and cumulative GPA are different numbers.** `current_gpa` is the semester GPA of the
latest completed semester; `cumulative_gpa` covers all counted attempts. Every screen and answer
labels which one it shows.

## How the assistant answers

1. A guard removes messages that contain a password and refuses questions about other students.
2. The **intent classifier** picks an action (general FAQ, current GPA, weak courses, what-if,
   deadlines for a time window, and so on) or "unsupported".
3. A handler registry runs the matching function. General questions go to **FAQ retrieval**;
   personal ones read only the logged-in student's records.
4. Short follow-ups ("How much did it improve?", "How can I improve them?") use the previous action
   and courses as context. Context only decides what is being asked; values always come from records.
5. If confidence is too low it says it does not know and refers to the department.

Details of the NLP pipeline are in [docs/NLP.md](docs/NLP.md).

## Course concepts, briefly

| Concept | Plain explanation | Where |
|---|---|---|
| Normalisation | Make different spellings of text comparable: lower case, punctuation, spacing | `src/nlp/preprocessing.py` |
| Tokenisation | Split text into words | same |
| Stop words | Very common words carry little topic information. Question words and pronouns are kept for intent, because "my GPA" and "GPA" ask different things | same |
| Stemming | Cut words to a common stem so "registering" matches "registration" | same |
| N-grams | Pairs of words keep phrases such as "credit hours"; character n-grams tolerate typos | `tfidf_engine.py`, `intent_classifier.py` |
| TF-IDF | A word weighs more when frequent in one text and rare across all texts. Written by hand | `tfidf_scratch.py`, used by `tfidf_engine.py` |
| Cosine similarity | Compares the direction of two TF-IDF vectors, so length matters little. Written by hand | `tfidf_scratch.py` |
| Ranking | Sort FAQs by similarity and keep the best | `retrieval.py` |
| Threshold and rejection | Below a score chosen on validation questions, decline instead of guessing | `src/evaluation/threshold_calibration.py` |
| Intent classification | Logistic regression plus nearest training examples decides the kind of question | `intent_classifier.py` |
| Embeddings | Word vectors we train ourselves on WordNet dictionary text and the FAQ questions, compared with TF-IDF as a stretch goal | `embeddings.py` |
| Evaluation split | Thresholds are chosen on validation questions and reported on separate test questions | `scripts/evaluate_nlp.py` |

## GPA rules

GPA is the credit-hour weighted mean of grade points. The what-if calculator and the target
calculator use the same engine as the stored records, with `config/gpa_policy.json`. Letter points,
pass mark, the B+ cap on repeating a failed course and the limit of five improvement repeats were
read in published AASTMT regulations ([docs/KNOWLEDGE_SOURCES.md](docs/KNOWLEDGE_SOURCES.md)).
That a repeat replaces the old grade in the cumulative GPA is an assumption, so results are labelled
estimates until a registrar confirms the file and sets `verified` to `true`.

Recommendations are rules over the student's own records: failed courses, how much a better grade
would move the cumulative GPA (which weighs credit hours), weak prerequisites of current courses,
the recent trend and pending work. Each one states its reason.

## Deadlines

Tasks are grouped as overdue, due today, due within 7 days, later and completed. Students filter by
course and type, sort by date or priority, mark tasks completed or reopen them (saved in SQLite),
and choose a reminder window of 7, 3, 1 or 0 days. **Reminders appear inside the application only.**
Email, Telegram, browser and mobile notifications are not implemented; they would be new senders fed
by `DeadlineService.reminders`.

## Authentication and privacy

- Registration number and password; passwords stored only as bcrypt hashes in `instance/app.db`.
- Server-side sessions (the cookie holds a random token; the database holds its hash), 30 minutes
  idle and 8 hours absolute limit, logout destroys the session.
- Five failed attempts from one address lock that account there for 15 minutes (20 from anywhere,
  30 per address across accounts). Attempts are counted before the password is checked. One error
  message for any wrong login.
- CSRF token on every state-changing request, a strict Content Security Policy, no inline script.
- The student is always taken from the session, never from the request, so one student cannot read
  or change another's records. Only the records needed for a page are sent to the browser.
- A chat message that mentions a password is never stored. Passwords are never logged.
- No secrets or real credentials are in the source; `.env` and `instance/` are ignored by git.

`PasswordProvider` is the only part that checks a password. For real deployment, replace it with the
university's single sign-on, serve over HTTPS behind a production WSGI server, and set
`SECURE_COOKIES=1`.

## Evaluation

`python scripts/evaluate_nlp.py` writes the reports to `results/`. See [docs/NLP.md](docs/NLP.md)
for the method and the measured numbers.

On the test questions (percent):

| | Result |
|---|---|
| FAQ retrieval, right entry ranked first (baseline 25.2) | 65.0 |
| FAQ retrieval, right entry in the top three (baseline 35.9) | 82.5 |
| FAQ questions answered correctly / wrongly | 55.3 / 16.5 |
| Valid FAQ questions declined | 28.2 |
| Out-of-scope questions declined (target 90) | 83.3 |
| Message routed to the right action | 94.0 |

So roughly one general question in six gets a wrong FAQ entry; every answer shows the question it
matched so this can be noticed. The evaluation questions were written for this project,
not collected from students, so treat the numbers as indicative.

## Limitations

- Synthetic records and a synthetic course catalogue; Computer Science only.
- Some FAQ entries have no confirmed answer and say so. Sourced answers were read on public AASTMT
  pages, several of which are undated, not specific to Smart Village, or disagree with each other.
  The department has not confirmed them.
- Classical NLP matches words, not meaning: unusual phrasing can be misread or declined.
- One local process; the development server is not for public hosting. Login throttling and sessions
  assume a single server.
- English only. No password reset flow, no administrator interface.

## Future work

University SSO, an authorised records API or PostgreSQL, verified policy and FAQ content owned by
the department, real student questions for evaluation, Arabic support, and notification senders.
