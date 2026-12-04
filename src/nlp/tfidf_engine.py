"""Model B (improved): preprocessed TF-IDF with a few additions.

score = ((1 - char_weight) * word cosine + char_weight * character cosine) * coverage

* word cosine: stems and word n-grams
* character cosine: character 3-5 grams, which survive typos and word endings
* coverage: plain TF-IDF silently ignores words it has never seen, so "what happens
  if I miss my flight" looks like "... miss a final exam". Unknown words are given
  the highest IDF and added to the length of the question vector, which lowers the
  score: coverage = |known| / sqrt(|known|^2 + weight * |unknown|^2)
  The weight is high for a word found nowhere in the FAQ data (probably off topic)
  and low for a word that at least occurs in an FAQ answer.

Settings were chosen on validation questions only (scripts/evaluate_nlp.py).
"""
import math
from collections import Counter
from dataclasses import dataclass

import numpy as np

from src.nlp.preprocessing import Preprocessor, SpellCorrector
from src.nlp.tfidf_scratch import TfidfModel, char_ngrams, ngrams


@dataclass(frozen=True)
class Settings:
    preprocessor: Preprocessor = Preprocessor()
    ngrams: int = 2             # word n-grams from 1 to this size
    keywords: bool = True       # index FAQ keywords
    answers: bool = False       # index FAQ answers too
    separate_docs: bool = False  # True: also the question alone, and the better one counts
    char_weight: float = 0.3
    spelling: bool = True
    unknown_weight: float = 2.0       # words found nowhere in the FAQ data
    answer_word_weight: float = 0.25  # words found only in FAQ answers


def with_ngrams(preprocessor, size):
    def analyse(text):
        return ngrams(preprocessor(text), 1, size)
    return analyse


def answer_text(faq):
    """The answer without its source links; placeholder answers carry no information."""
    return "" if faq.status == "placeholder" else faq.answer.split("(Source:")[0]


def faq_documents(faq, settings):
    extra = []
    if settings.keywords and faq.keywords:
        extra.append(" . ".join(faq.keywords))
    if settings.answers and answer_text(faq):
        extra.append(answer_text(faq))
    full = " . ".join([faq.question, *extra])
    return [faq.question, full] if settings.separate_docs and extra else [full]


class TfidfIndex:
    def __init__(self, faqs, settings=Settings()):
        self.settings = settings
        documents, owners = [], []
        for position, faq in enumerate(faqs):
            for document in faq_documents(faq, settings):
                documents.append(document)
                owners.append(position)
        self.owners, self.size = np.array(owners), len(faqs)
        self.corrector = SpellCorrector(documents) if settings.spelling else None

        self.words = TfidfModel(documents, with_ngrams(settings.preprocessor, settings.ngrams))
        self.max_idf = math.log(1 + len(documents)) + 1
        self.answer_words = {t for f in faqs for t in settings.preprocessor(answer_text(f))}

        # Characters are taken from whole words, without stop words or stemming.
        self.plain = Preprocessor(stemming=False)
        self.chars = TfidfModel([self._plain_text(d) for d in documents], char_ngrams(3, 5))

    def _plain_text(self, text):
        return " ".join(self.plain(text))

    def correct(self, question):
        return self.corrector(question) if self.corrector else question

    def unknown_words(self, question):
        tokens = self.settings.preprocessor(self.correct(question))
        return [t for t in tokens if t not in self.words.vectorizer.idf]

    def coverage(self, question):
        """Share of the question (by IDF weight) that the index has seen before."""
        counts = Counter(self.settings.preprocessor(question))
        known = unknown = 0.0
        for token, count in counts.items():
            idf = self.words.vectorizer.idf.get(token)
            if idf is None:
                weight = (self.settings.answer_word_weight if token in self.answer_words
                          else self.settings.unknown_weight)
                unknown += weight * (count * self.max_idf) ** 2
            else:
                known += (count * idf) ** 2
        total = known + unknown
        return math.sqrt(known / total) if total else 0.0

    def scores(self, question):
        """One score in [0, 1] per FAQ."""
        question = self.correct(question)
        similarity = self.words.scores(question)
        weight = self.settings.char_weight
        if weight:
            characters = self.chars.scores(self._plain_text(question))
            similarity = (1 - weight) * similarity + weight * characters
        similarity *= self.coverage(question)
        best = np.zeros(self.size)
        np.maximum.at(best, self.owners, similarity)
        return np.clip(best, 0.0, 1.0)
