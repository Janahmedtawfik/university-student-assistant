"""Classical intent routing: which action does a student's message ask for?

Pronouns and question words are kept ("What is my GPA?" and "How is GPA
calculated?" differ only in them). Features are TF-IDF word 1-2 grams and
character n-grams. The score of an action mixes logistic regression with the
similarity to the nearest training examples of that action. Below a threshold
(chosen on validation messages) the message is "unsupported".
"""
import re
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold

from src import config
from src.evaluation.threshold_calibration import choose_routing_threshold
from src.nlp.preprocessing import SpellCorrector, mark_grades, normalise_variants
from src.nlp.tfidf_scratch import TfidfModel, char_ngrams, similarities, word_ngrams

INTENT_ACTIONS = {
    "general_faq": "general_faq",
    "personal_info": "current_gpa semester_gpa previous_semester_gpa gpa_history gpa_change "
                     "best_semester worst_semester credits_remaining credits_completed "
                     "program_progress completed_courses current_courses academic_status profile",
    "performance_analysis": "weak_courses best_courses performance_trend",
    "gpa_calculation": "what_if target_gpa",
    "course_info": "course_details course_prerequisites",
    "deadline_query": "deadlines_all deadlines_today deadlines_tomorrow deadlines_week "
                      "deadlines_month deadlines_overdue deadlines_exams deadlines_assignments "
                      "deadline_next_project deadline_priority",
    "recommendation": "improve_gpa study_focus",
    "unsupported": "unsupported",
}
ACTION_INTENT = {action: intent for intent, actions in INTENT_ACTIONS.items()
                 for action in actions.split()}

# Specific values are replaced by a placeholder, so any course or year looks alike.
ENTITIES = [
    (re.compile(r"\b(?:[A-Z]{2,5}[ -]?|[a-z]{2,5}-?)\d{3,4}\b"), " coursecode "),
    (re.compile(r"\b20\d\d(?:\s*/\s*20\d\d)?\b"), " yearvalue "),
    (re.compile(r"\b\d+(?:\.\d+)?\b"), " numvalue "),
]
DEFAULT_THRESHOLD = 0.20


def normalise_message(text):
    text = mark_grades(normalise_variants(text))
    for pattern, placeholder in ENTITIES:
        text = pattern.sub(placeholder, text)
    return " ".join(re.findall(r"[a-z_]+", text.lower()))


@dataclass(frozen=True)
class RouterSettings:
    word_ngrams: int = 2
    char_range: tuple = (2, 5)     # None switches character n-grams off
    neighbour_weight: float = 0.5  # 0 = logistic regression only, 1 = nearest examples only
    neighbours: int = 3
    regularisation: float = 10.0
    spelling: bool = True


@dataclass(frozen=True)
class IntentResult:
    action: str
    intent: str
    score: float
    ranked: list  # [(action, score)]


class IntentModel:
    """Scores every action for a message; no threshold."""

    def __init__(self, texts, actions, settings=RouterSettings()):
        unknown = set(actions) - set(ACTION_INTENT)
        if unknown:
            raise ValueError(f"unknown actions in training data: {sorted(unknown)}")
        self.settings = settings
        self.corrector = SpellCorrector(texts) if settings.spelling else None
        messages = [normalise_message(t) for t in texts]
        analyzers = [word_ngrams(settings.word_ngrams)]  # keeps one-letter words such as "I"
        if settings.char_range:
            analyzers.append(char_ngrams(*settings.char_range))
        self.parts = [TfidfModel(messages, a, sublinear=True) for a in analyzers]
        self.matrix = sparse.hstack(
            [p.vectorizer.matrix(p.vectors) for p in self.parts], format="csr")
        self.labels = np.asarray(actions)
        self.regression = LogisticRegression(C=settings.regularisation, max_iter=2000)
        self.regression.fit(self.matrix, self.labels)
        self.actions = self.regression.classes_

    def scores(self, text):
        """One score in [0, 1] per action, in the order of self.actions."""
        if self.corrector:
            text = self.corrector(text)
        message = normalise_message(text)
        if not message:
            return np.zeros(len(self.actions))
        queries = [p.vectorizer.transform(message) for p in self.parts]
        # The similarity of two messages is the mean cosine over word and letter features.
        similarity = sum(similarities(q, p.vectors)
                         for q, p in zip(queries, self.parts)) / len(self.parts)
        query = sparse.hstack(
            [p.vectorizer.matrix([q]) for q, p in zip(queries, self.parts)], format="csr")
        nearest = np.array([
            np.sort(similarity[self.labels == a])[-self.settings.neighbours:].mean()
            for a in self.actions])
        weight = self.settings.neighbour_weight
        return (1 - weight) * self.regression.predict_proba(query)[0] + weight * nearest

    def best(self, text):
        scores = self.scores(text)
        i = int(np.argmax(scores))
        return str(self.actions[i]), float(scores[i])


def load_messages(path, split=None):
    frame = pd.read_csv(path, dtype=str, encoding="utf-8-sig").fillna("")
    return frame[frame["split"] == split] if split else frame


def cross_validated_predictions(texts, actions, settings=RouterSettings(), folds=5):
    """(actions, predictions, scores) where each message is scored by a model not trained
    on it; None if some action has fewer than two examples."""
    texts, actions = np.asarray(texts), np.asarray(actions)
    folds = min(folds, int(pd.Series(actions).value_counts().min()))
    if folds < 2:
        return None
    predicted, scores = np.empty(len(texts), dtype=object), np.zeros(len(texts))
    for fit, held in StratifiedKFold(folds, shuffle=True, random_state=0).split(texts, actions):
        model = IntentModel(texts[fit], actions[fit], settings)
        for i in held:
            predicted[i], scores[i] = model.best(texts[i])
    return actions, predicted.astype(str), scores


@lru_cache(maxsize=None)
def _cross_validated_threshold(texts, actions, settings):
    result = cross_validated_predictions(texts, actions, settings)
    return choose_routing_threshold(*result) if result else DEFAULT_THRESHOLD


def calibrate_threshold(model, texts, actions, validation_path):
    """From validation messages if they exist, else by cross-validation on training data."""
    if validation_path.exists():
        rows = load_messages(validation_path, "validation")
        if len(rows) >= 20:
            predictions = [model.best(t) for t in rows["text"]]
            return choose_routing_threshold(list(rows["action"]), [p for p, _ in predictions],
                                            [s for _, s in predictions])
    return _cross_validated_threshold(tuple(texts), tuple(actions), model.settings)


class IntentClassifier:
    def __init__(self, model, threshold):
        self.model, self.threshold = model, threshold

    @classmethod
    def train(cls, path=config.NLP_DIR / "intent_train.csv", settings=RouterSettings(),
              threshold=None):
        data = load_messages(path)
        texts, actions = list(data["text"]), list(data["action"])
        model = IntentModel(texts, actions, settings)
        if threshold is None:
            threshold = calibrate_threshold(model, texts, actions,
                                            config.NLP_DIR / "intent_test.csv")
        return cls(model, threshold)

    def predict(self, text):
        scores = self.model.scores(text or "")
        order = np.argsort(-scores, kind="stable")
        ranked = [(str(self.model.actions[i]), float(scores[i])) for i in order]
        action, score = ranked[0]
        if score <= 0 or score < self.threshold - 1e-12:
            action = "unsupported"
        return IntentResult(action, ACTION_INTENT[action], score, ranked)
