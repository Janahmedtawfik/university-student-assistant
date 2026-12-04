# Knowledge sources

Scope: AASTMT, College of Computing and Information Technology, Computer Science, Smart Village.
Pages read on 2026-12-04 (public pages only). `sourced` means the supporting text was read on an
aast.edu page; it does not mean the department has confirmed it. Check the entry, then set `status`
to `verified`. `placeholder` entries contain only the question to put to the department.

## Counts (`data/faq_dataset.csv`: 178 entries, 129 sourced, 49 placeholder)

| Category | Sourced | Placeholder | Total |
|---|---|---|---|
| Academic advising | 6 | 2 | 8 |
| Academic calendar | 8 | 4 | 12 |
| Academic probation | 7 | 1 | 8 |
| Academic records | 6 | 2 | 8 |
| Add/drop | 5 | 1 | 6 |
| Attendance | 6 | 4 | 10 |
| Course prerequisites | 6 | 1 | 7 |
| Course withdrawal | 7 | 1 | 8 |
| Credit hours | 7 | 1 | 8 |
| Department regulations | 8 | 4 | 12 |
| Examinations | 12 | 3 | 15 |
| GPA and grading | 14 | 1 | 15 |
| Graduation | 7 | 3 | 10 |
| Graduation projects | 4 | 3 | 7 |
| Internship requirements | 4 | 4 | 8 |
| Registration | 5 | 4 | 9 |
| Student services | 7 | 6 | 13 |
| Tuition and administrative procedures | 10 | 4 | 14 |

## Pages used

| Page | Applies to | Used for |
|---|---|---|
| [Education and Study Regulations (BA/BSc)](https://www.aast.edu/en/openfiles/opencmsfiles/pdf_retreive_cms.php?disp_unit=388/Education-Regulations%20(1).pdf) | academy, undated | main source: registration, load, probation, add/drop, withdrawal, repeats, attendance, assessment, grades, graduation, discipline, fees |
| [Summary of Academic Rules](https://aast.edu/getData/pdf_retreive.php?unit=1&filename=2698_1_9_reg.pdf) | academy, undated | registration timing, portal registration, grade tables, appeals, residency |
| [Academic advising regulation](https://aast.edu/en/vice/edu-affairs/contenttemp.php?page_id=39000020) | academy, undated, some figures look old | advisors, exam timetables, project registration |
| [Computer Science program](https://aast.edu/en/colleges/ccit/smart/programtemp.php?program_id=217&unit_id=530) | Smart Village | 132 hours, prerequisites, projects, training courses |
| [Internships page](https://aast.edu/en/colleges/ccit/smart/contenttemp.php?page_id=53000075) | Smart Village | examples of internships |
| [Student Affairs](https://aast.edu/en/student-affairs/smartvillage/), [library](https://aast.edu/en/student-affairs/smartvillage/contenttemp.php?page_id=50700037), [clinic](https://aast.edu/en/student-affairs/smartvillage/contenttemp.php?page_id=50700034) | Smart Village (clinic text is general) | services, clubs, complaints portal link |
| Computing college pages [education system](https://aast.edu/en/colleges/ccit/heliopolis/contenttemp.php?page_id=34500170), [registration](https://aast.edu/en/colleges/ccit/heliopolis/contenttemp.php?page_id=34500054), [attendance](https://aast.edu/en/colleges/ccit/heliopolis/contenttemp.php?page_id=34500172), [assessment](https://aast.edu/en/colleges/ccit/heliopolis/contenttemp.php?page_id=34500171), [graduation](https://aast.edu/en/colleges/ccit/heliopolis/contenttemp.php?page_id=34500169) | **Heliopolis** | mostly repeat the academy regulations; cited only for the training requirement, credit-hour unit and 132-hour split |
| [Admission registration rules](https://aast.edu/en/admission/contenttempsub.php?unit_id=550&page_id=55000001) | academy | late registration |
| [Academic calendar](https://aast.edu/en/admission/calendar.php), [Fall 2026 registration schedule](https://aast.edu/getData/pdf_retreivefileNew.php?unit=1&filename=/mediafiles/1/Document/185324.pdf) | academy / by campus | 2026 dates, payment channels |
| [Student support conditions](https://aast.edu/en/admission/contenttempsub.php?unit_id=551&page_id=55100004) | academy | financial support |
| [Certificates and secured documents](https://www.aast.edu/en/certificates/) | academy, graduates | transcripts, e-badge |
| [Student portal](https://studentportal.aast.edu/) and a [news item on student IDs](https://aast.edu/en/campuses/southValley/news.php?unit_id=450&language=1&event_id=2&get_event_type=1) | see below | **search-result excerpts only**, pages not opened (FAQs on exam schedules, ID card, portal, transcript viewing) |

## Letter grades and repeat policy

Article 19 of the regulations (all colleges except Engineering and Technology) and the matching
Computing table in the rules summary (students enrolled from Fall 2016):

| Grade | Points | Percentage |
|---|---|---|
| A+ | 4.00 | 95 to 100 |
| A | 3.83 | 90 to below 95 |
| A- | 3.66 | 85 to below 90 |
| B+ | 3.33 | 80 to below 85 |
| B | 3.00 | 75 to below 80 |
| B- | 2.66 | 70 to below 75 |
| C+ | 2.33 | 65 to below 70 |
| C | 2.00 | 60 to below 65 |
| C- | 1.66 | 56 to below 60 |
| D+ | 1.33 | 53 to below 56 |
| D | 1.00 | 50 to below 53 |
| F | 0 | below 50 |

The points are printed as thirds (11/3, 8/3, 5/3) cut to two decimals. `config/gpa_policy.json`
uses 3.67, 2.67 and 1.67 (rounded); all other values match.

Repeat policy (Article 12): F counts in the semester and cumulative GPA; a failed core course must
be re-registered and the maximum grade on passing is B+; a second failure of a repeated course is
counted only in the semester average; a passed course may be repeated for improvement, at most five
courses (more in the case of removing probation) and not after more than one complete academic year
unless on probation with the advisor's recommendation.

**Not stated:** whether the new grade replaces the old one in the cumulative GPA. The
`repeat_mode: replace` setting therefore remains an assumption.

## Conflicts between pages: check these first

| Topic | Difference |
|---|---|
| Extra load at high GPA | regulations: GPA 3.00, one additional course; summary: up to 21 hours; advising regulation: GPA 3.4 |
| Online self-registration | summary: GPA 2.2 and more than 34 hours; advising regulation: GPA 2.4 and 12 to 156 hours, and advisor approval required |
| Improvement repeats on probation | regulations: more than five when removing probation; summary: as many as needed |
| Grade appeal | regulations: 30 days from announcement of results; summary: 30 days after the end of semester |
| Registration opening | summary: 1-2 weeks before classes; admission page: one week |
| Project eligibility | Smart Village program page: 90 hours; advising regulation: 102 hours for Computing |
| Postponement | summary: maximum 4 semesters; regulations: more than 4 examined individually |
| Fall 2026 registration date | calendar page: 6 September; schedule: Smart Village from 5 September by completed hours |

## Limits

- The regulations and summary are undated. No Smart Village version of the registration,
  attendance, probation or examination rules was found.
- The 2026 calendar dates expire; the spring 2027 dates were not found and are placeholders.
- Tuition amounts, refunds for current students, summer training length and eligibility, and most
  service procedures (ID card, bus, portal password) are placeholders. A refund rule on the
  undergraduate admission page was not used: it concerns applicants and shows 2022-2023 dates.

## Evaluation files (`data/nlp/`)

| File | Rows | Split (validation / test) |
|---|---|---|
| `faq_paraphrases.csv` | 208 (114 FAQs) | 105 / 103, all paraphrases of one FAQ in one split |
| `faq_oos.csv` | 61 (37 unrelated, 24 near_domain) | 31 / 30 |
| `intent_test.csv` | 234 (35 actions) | 117 / 117 |

Paraphrases P001-P090 are reused from `seed_paraphrases.csv` with their splits; 196 paraphrases
point to sourced FAQs and 12 to placeholders. Seed out-of-scope questions that the larger FAQ set
now covers (gym, clinic, dorms, fees and similar) were removed. The files were written without
reading `intent_train.csv` or the NLP code. All are written by one author, so they are not a
substitute for questions collected from real students.
