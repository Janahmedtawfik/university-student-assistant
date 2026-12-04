"""Choosing thresholds. Only validation rows are ever used here."""
import numpy as np
import pandas as pd

from src import config
from src.evaluation.metrics import is_accepted, retrieval_metrics, score_queries

THRESHOLDS = np.round(np.arange(0.0, 1.0001, 0.01), 2)
TARGET_REJECTION = 0.90  # operating policy: reject at least 90% of out-of-scope questions
DEFAULT_THRESHOLD = 0.20  # used only when there are too few validation questions
MIN_PARAPHRASES, MIN_OOS = 10, 5
QUESTION_COLUMNS = ["test_id", "question", "faq_id", "split", "kind"]


def question_paths(nlp_dir=None):
    """The real question files if both exist, otherwise the seed files."""
    nlp_dir = nlp_dir or config.NLP_DIR
    real = nlp_dir / "faq_paraphrases.csv", nlp_dir / "faq_oos.csv"
    if all(path.exists() for path in real):
        return real
    return nlp_dir / "seed_paraphrases.csv", nlp_dir / "seed_oos.csv"


def load_questions(split, paths=None):
    """Paraphrases and out-of-scope questions of one split; other rows are discarded."""
    frames = []
    for path, kind_column in zip(paths or question_paths(), ("author", "type")):
        if not path.exists():
            return pd.DataFrame(columns=QUESTION_COLUMNS)
        frame = pd.read_csv(path, dtype=str, encoding="utf-8-sig").fillna("")
        frames.append(frame[frame["split"] == split].rename(columns={kind_column: "kind"}))
    return pd.concat(frames, ignore_index=True).reindex(columns=QUESTION_COLUMNS).fillna("")


def for_faqs(questions, faqs):
    """Drop paraphrases whose FAQ is not loaded."""
    ids = {f.id for f in faqs}
    return questions[(questions["faq_id"] == "") | questions["faq_id"].isin(ids)]


def sweep(table):
    return pd.DataFrame([retrieval_metrics(table, t) for t in THRESHOLDS])


def choose_threshold(sweep_table, target=TARGET_REJECTION):
    """Answer as many valid questions correctly as possible while still rejecting
    at least `target` of the out-of-scope questions. Ties: take the middle one.
    """
    rejection = sweep_table["correct_rejection"]
    allowed = sweep_table[rejection >= target - 1e-12]
    if allowed.empty:  # target unreachable: fall back to the strictest rejection
        allowed = sweep_table[rejection == rejection.max()]
    best = allowed[allowed["answered_correctly"] >= allowed["answered_correctly"].max() - 1e-12]
    return float(best["threshold"].iloc[len(best) // 2])


def calibrate(engine, paths=None):
    """Threshold for a FAQ engine, from the validation questions."""
    questions = for_faqs(load_questions("validation", paths), engine.faqs)
    valid = (questions["faq_id"] != "").sum()
    if valid < MIN_PARAPHRASES or len(questions) - valid < MIN_OOS:
        return DEFAULT_THRESHOLD
    return choose_threshold(sweep(score_queries(engine, questions)))


def choose_routing_threshold(actions, predicted, scores):
    """Threshold with the best action accuracy when low scores become "unsupported".
    Ties: take the middle one.
    """
    actions, predicted, scores = map(np.asarray, (actions, predicted, scores))
    accuracy = np.array([
        np.mean(np.where(is_accepted(scores, t), predicted, "unsupported") == actions)
        for t in THRESHOLDS])
    best = THRESHOLDS[accuracy >= accuracy.max() - 1e-12]
    return float(best[len(best) // 2])
