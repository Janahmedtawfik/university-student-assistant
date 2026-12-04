# Classical NLP engine

No language-model APIs and no pretrained embeddings. Everything is TF-IDF, cosine similarity,
logistic regression and word vectors that we train ourselves.

## Files

| File | Content |
|---|---|
| `src/nlp/preprocessing.py` | variants, grade letters, stop words, stemming, spelling correction |
| `src/nlp/baseline.py` | raw text + TF-IDF + cosine |
| `src/nlp/tfidf_engine.py` | improved retrieval |
| `src/nlp/tfidf_scratch.py` | TF-IDF and cosine written by hand; used by baseline, retrieval and routing |
| `src/nlp/retrieval.py` | `Match`, `FAQEngine`, `build_engine` |
| `src/nlp/intent_classifier.py` | routing to 35 actions |
| `src/nlp/embeddings.py` | stretch goal: WordNet co-occurrence, PPMI, SVD |
| `src/evaluation/` | metrics, threshold calibration, error analysis |
| `scripts/evaluate_nlp.py` | experiments and the final report, written to `results/` |
| `data/nlp/intent_train.csv` | 734 hand-written routing examples, at least 16 per action |

## Running

    python scripts/evaluate_nlp.py                    # about 4 minutes, includes test
    python scripts/evaluate_nlp.py --validation-only  # while tuning
    python scripts/evaluate_nlp.py --seed             # seed_*.csv instead of the real files

## What is written by hand

TF-IDF weighting, the word and character n-gram splitting, vector normalisation, cosine
similarity, ranking, preprocessing, spelling correction, threshold calibration and the chat
loop are this project's own code. Libraries still used: NLTK (tokeniser, stop word list,
Porter stemmer, WordNet), scikit-learn (logistic regression in routing, truncated SVD for the
word vectors, cross-validation folds) and NumPy/SciPy for arrays. Tests compare the
hand-written TF-IDF with scikit-learn's `TfidfVectorizer`, which is used only there. Replacing
the library vectoriser changed no score by more than 1e-14 on any evaluation question or
routing test message.

## Classmate paraphrases and department review

    python scripts/collect_course_data.py make
    python scripts/collect_course_data.py add collection/filled/*.csv

`make` writes a review sheet of 50 sourced FAQs and five classmate sheets of 10 questions.
`add` builds `data/nlp/faq_classmates.csv`; the evaluation then reports a separate
`classmates` row with the thresholds fixed on validation. **None have been collected yet:**
the validation and test paraphrases below were written by AI for this project.

## FAQ retrieval

Baseline: the raw FAQ question, tokens split on spaces only.

Improved:

1. Spelling variants are unified and grade letters become tokens ("I got a D" keeps `grade_d`,
   the pronoun "I" does not).
2. Stop words are removed (negations are kept), words are stemmed, word 1-2 grams.
3. Question and FAQ keywords are indexed as one document.
4. A character 3-5 gram cosine is mixed in (weight 0.3).
5. A word that is neither in the index vocabulary nor an English word (WordNet) is corrected
   by edit distance.
6. Unknown-word penalty. Plain TF-IDF ignores unseen words. We add them to the length of the
   question vector with the highest IDF: weight 2.0 for a word found nowhere in the FAQ data,
   0.25 for a word that occurs in some FAQ answer.

`score = (0.7 * word cosine + 0.3 * character cosine) * coverage`

The threshold is the one that answers most validation paraphrases correctly while rejecting at
least 90% of validation out-of-scope questions. `build_engine(faqs)` computes it at start-up
(about 3 seconds); with fewer than 10 paraphrases or 5 out-of-scope questions it uses 0.20.

## Experiments (validation only: 105 paraphrases, 31 out-of-scope, 178 FAQs)

Percentages; each row has its own calibrated threshold. "Typo" is Top-1 after swapping two
letters in the longest word of every paraphrase. Full table:
`results/faq_experiments_validation.csv`.

| Cumulative step | Top-1 | Top-3 | Answered correctly | Typo Top-1 |
|---|---|---|---|---|
| baseline: raw text | 17.1 | 30.5 | 2.9 | 17.1 |
| lowercase, no punctuation | 25.7 | 45.7 | 0.0 | 21.9 |
| + variants and grades | 29.5 | 47.6 | 0.0 | 21.9 |
| + stop words | 23.8 | 34.3 | 1.0 | 15.2 |
| + stemming | 31.4 | 49.5 | 6.7 | 21.0 |
| + bigrams | 28.6 | 50.5 | 7.6 | 21.0 |
| + keywords | 68.6 | 85.7 | 28.6 | 43.8 |
| + character n-grams | 72.4 | 86.7 | 43.8 | 51.4 |
| + spelling correction | 72.4 | 86.7 | 44.8 | 71.4 |
| + unknown-word penalty (equal weights) | 72.4 | 86.7 | 60.0 | 71.4 |
| + lighter weight for words from answers (final) | 72.4 | 86.7 | 62.9 | 71.4 |

What the numbers say:

* Keywords make the largest difference to ranking. The unknown-word penalty makes the largest
  difference to confidence (answered correctly 44.8 to 62.9).
* Indexing answers hurt (answered correctly 45.7). Indexing the question separately as a second
  document, the first design, also hurt (Top-1 65.7) and was dropped.
* Removing stop words and bigrams are not clear wins on their own. In the final configuration,
  keeping stop words gives higher Top-1 (76.2) but fewer correct answers (51.4); unigrams only
  gives Top-1 75.2 and 65.7 answered correctly, 3 questions more than bigrams. We kept bigrams
  (the course asks for n-grams, and the gap is within noise).
* Grade-letter handling made no measurable difference on these questions.
* Weights were picked among close values (differences of one or two questions). Settings and
  threshold use the same validation set, so validation figures are optimistic.

Word vectors (validation): averaged vectors alone reach Top-1 28.6 and 18.1 answered correctly,
far below TF-IDF. A hybrid with 20% vector weight raises Top-3 slightly (88.6) but lowers Top-1
and answered correctly, so it is not used. General dictionary text is too small and too far
from university questions; `results/word_neighbours.json` shows the neighbours.

## Results

Real data: 178 FAQs. Validation: 105 paraphrases and 31 out-of-scope questions. Test: 103 and 30.
Settings and thresholds come from validation; test was run once, after they were fixed.

| Model | Split | Threshold | Top-1 | Top-3 | Correct rejection | False rejection | Answered correctly | Answered wrongly | Real answer |
|---|---|---|---|---|---|---|---|---|---|
| baseline | validation | 0.59 | 17.1 | 30.5 | 90.3 | 94.3 | 2.9 | 2.9 | 2.9 |
| baseline | test | 0.59 | 25.2 | 35.9 | 93.3 | 96.1 | 1.0 | 2.9 | 1.0 |
| improved | validation | 0.23 | 72.4 | 86.7 | 96.8 | 20.0 | 62.9 | 17.1 | 58.1 |
| improved | test | 0.23 | 65.0 | 82.5 | 83.3 | 28.2 | 55.3 | 16.5 | 52.4 |
| word vectors | validation | 0.72 | 28.6 | 44.8 | 90.3 | 46.7 | 18.1 | 35.2 | 17.1 |
| word vectors | test | 0.72 | 26.2 | 41.7 | 76.7 | 55.3 | 17.5 | 27.2 | 15.5 |

The 90% rejection target was not held on test (83.3%, 25 of 30), and the other figures were
worse than on validation.

Later change: after that test run, the keyword "how to register for courses" was added to one
FAQ because a manual check of "How do I register for courses?" returned the wrong entry. The
table shows the rerun. Before the edit the improved model's test figures were Top-1 64.1,
answered correctly 54.4, answered wrongly 17.5 and real answer 51.5; the others, and all
validation figures, are unchanged.

The FAQ keywords and the evaluation paraphrases were produced for this project by the same
authoring process, so the large gain from keywords is probably optimistic. Questions collected
from real students are needed to measure it.

Disclosure: 61 of the 133 test questions (45 paraphrases, 16 out-of-scope) are identical to
test rows of the seed files, which were printed on screen while the data format was being
inspected, before any experiment. No setting was chosen from test rows. Reported separately:
on the 72 test questions never displayed (58 paraphrases, 14 out-of-scope) the improved model,
in the first test run, had Top-1 67.2, Top-3 86.2, answered correctly 56.9, answered wrongly 13.8, false rejection
29.3 and correct rejection 71.4; on the displayed ones 60.0, 77.8, 51.1, 22.2, 26.7 and 93.8.
Ranking is not better on the displayed rows; rejection on the unseen ones is clearly weaker,
though 14 questions is very few.

## Routing

Course codes, years and numbers become placeholders. No stop words are removed, and one-letter
words such as "I" are kept. Features: word 1-2 grams and character 2-5 grams. The score of an
action is the mean of the logistic-regression probability and the average similarity of its 3
nearest training examples. Below the threshold the message is `unsupported`.
`IntentClassifier.train()` calibrates the threshold on the validation rows of
`intent_test.csv`, or by 5-fold cross-validation on the training file if that is absent.

Experiments (`results/intent_experiments.csv`; 117 validation messages, and 5-fold
cross-validation on the training file): without character n-grams, cross-validated action
accuracy drops from 65.7 to 55.0; nearest examples alone give 55.7. Other settings are within
about 4 points of the default in cross-validation and within 3 on validation, so the default
was kept. Spelling correction showed no effect on these two measurements. Cross-validation is
much lower than validation because each training message is deliberately worded differently.

| Split | Messages | Action accuracy | Intent accuracy | Unsupported rejected | Supported wrongly rejected |
|---|---|---|---|---|---|
| validation | 117 | 96.6 | 98.3 | 100.0 | 0.0 |
| test | 117 | 94.0 | 97.4 | 100.0 | 1.8 |

Threshold 0.15. Per intent: `results/intent_per_intent.csv`; the weakest on test is
course_info (4 of 6).

`intent_train.csv` was written before `intent_test.csv` existed. Eight examples were added after
the first test run: five "hurting my GPA" wordings and three "prioritise today" wordings, both
found by trying the questions in the project brief. None copies a test message, and the figures
below, from the rerun, are the same as before. Still, 8 test messages (37 validation messages) equal a training message after normalisation,
because short requests have few natural wordings. Without those 8, test action accuracy is
93.6 and intent accuracy 97.2 (109 messages). Only 8 test messages are `unsupported`.

## Known weaknesses

* Synonyms that appear in neither the question nor the keywords are missed ("grievance" for
  complaint is only ranked, not accepted).
* The off-topic penalty depends on the odd word being unknown. "what happens if I miss my
  flight" is rejected by retrieval, but only just (score 0.224, threshold 0.23). Off-topic questions built
  from university words ("add or drop an item from my online shopping cart") can pass.
* The penalty also lowers the score of long, chatty but valid questions: most rejected valid
  validation questions had the right FAQ or an unfamiliar verb in them.
* Near-identical FAQs (several about registration, probation, fees, projects) are confused with
  each other; Top-3 is much higher than Top-1.
* Character n-grams and spelling correction cannot repair very short words ("wat", "hr"), and a
  typo that happens to be an English word is left alone.
* Routing training data was written by one author, so unusual phrasings can be misrouted. The
  routing sets are small; per-intent figures rest on 6 to 42 messages.
* The routing training file contains "what happens if I miss my flight" as an `unsupported`
  example (it was the known failure case), so the router's answer to that sentence is not
  evidence of generalisation.
* Requests for another student's data are not a security matter for the router: access control
  must be enforced by the application, whatever the action is.
