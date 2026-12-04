"""FAQ retrieval: rank FAQs for a question and decide whether to answer."""
from dataclasses import dataclass

import numpy as np

from src.data.models import FAQ
from src.evaluation import threshold_calibration
from src.evaluation.metrics import is_accepted
from src.nlp.baseline import BaselineIndex
from src.nlp.tfidf_engine import TfidfIndex

VARIANTS = {"baseline": BaselineIndex, "improved": TfidfIndex}


@dataclass(frozen=True)
class Match:
    faq: FAQ
    score: float


class FAQEngine:
    """`index` is anything with scores(question) -> one number per FAQ."""

    def __init__(self, faqs, index, threshold=0.0):
        self.faqs, self.index, self.threshold = list(faqs), index, threshold

    def search(self, question, k=3):
        """Best matches first; only scores above 0."""
        if not question or not question.strip():
            return []
        scores = self.index.scores(question)
        order = np.argsort(-scores, kind="stable")[:k]
        return [Match(self.faqs[i], float(scores[i])) for i in order if scores[i] > 0]

    def accepts(self, score):
        return bool(is_accepted(score, self.threshold))


def build_engine(faqs, variant="improved", threshold=None):
    if variant not in VARIANTS:
        raise ValueError(f"unknown variant {variant!r}; use one of {sorted(VARIANTS)}")
    faqs = list(faqs)
    if not faqs:
        raise ValueError("no FAQs to search")
    engine = FAQEngine(faqs, VARIANTS[variant](faqs))
    engine.threshold = (threshold_calibration.calibrate(engine) if threshold is None
                        else threshold)
    return engine
