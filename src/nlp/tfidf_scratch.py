"""TF-IDF and cosine similarity written by hand. The whole project uses this code.

  tf(term, doc)  = number of times the term appears in the document
                   (with sublinear=True: 1 + ln(count))
  idf(term)      = ln((1 + N) / (1 + df)) + 1      N documents, df contain the term
  weight         = tf * idf, then the vector is scaled to length 1 (L2 norm)
  cosine(a, b)   = a . b, because both vectors already have length 1

A vector is a plain dictionary {term: weight}. These are the same formulas as
scikit-learn's defaults; tests compare the numbers with scikit-learn.
"""
import math
import re
from collections import Counter

import numpy as np
from scipy import sparse


def ngrams(tokens, low, high):
    """Runs of low..high neighbouring words, joined with a space."""
    return [" ".join(tokens[i:i + n]) for n in range(low, high + 1)
            for i in range(len(tokens) - n + 1)]


def raw_tokens(text):
    """Raw text: a token is anything between two spaces. Nothing is changed."""
    return text.split()


def char_ngrams(low, high):
    """Analyser: pieces of low..high letters taken inside each word. A space marks
    the start and end of a word; a word shorter than the piece is counted once.
    """
    def analyse(text):
        pieces = []
        for word in text.lower().split():
            word = f" {word} "
            for n in range(low, high + 1):
                pieces.extend(word[i:i + n] for i in range(max(len(word) - n + 1, 1)))
                if len(word) <= n:
                    break
        return pieces
    return analyse


def word_ngrams(size):
    """Analyser: lowercase words (one-letter words included) and runs of up to `size`."""
    def analyse(text):
        return ngrams(re.findall(r"\b\w+\b", text.lower()), 1, size)
    return analyse


class ScratchTfidf:
    """`analyzer` turns a document into a list of terms; by default it already is one."""

    def __init__(self, analyzer=list, sublinear=False):
        self.analyzer, self.sublinear = analyzer, sublinear

    def fit(self, documents):
        token_lists = [self.analyzer(d) for d in documents]
        n = len(token_lists)
        df = Counter(term for tokens in token_lists for term in set(tokens))
        self.idf = {term: math.log((1 + n) / (1 + df[term])) + 1 for term in sorted(df)}
        self.columns = {term: i for i, term in enumerate(self.idf)}
        return self

    def transform(self, document):
        """Return a sparse vector {term: weight}. Unknown terms are ignored."""
        counts = Counter(t for t in self.analyzer(document) if t in self.idf)
        vector = {t: (1 + math.log(c) if self.sublinear else c) * self.idf[t]
                  for t, c in counts.items()}
        norm = math.sqrt(sum(w * w for w in vector.values()))
        return {t: w / norm for t, w in vector.items()} if norm else {}

    def matrix(self, vectors):
        """The same vectors as rows of a sparse matrix, for logistic regression."""
        rows, columns, weights = [], [], []
        for row, vector in enumerate(vectors):
            for term, weight in vector.items():
                rows.append(row)
                columns.append(self.columns[term])
                weights.append(weight)
        return sparse.csr_matrix((weights, (rows, columns)),
                                 shape=(len(vectors), len(self.columns)))


def cosine(a, b):
    """Cosine similarity of two unit-length sparse vectors."""
    if len(a) > len(b):
        a, b = b, a
    return sum(weight * b.get(term, 0.0) for term, weight in a.items())


def similarities(query, documents):
    """Cosine of one vector with each document vector."""
    return np.array([cosine(query, document) for document in documents], dtype=float)


class TfidfModel:
    """A fitted vectoriser together with the vectors of its documents."""

    def __init__(self, documents, analyzer=list, sublinear=False):
        self.vectorizer = ScratchTfidf(analyzer, sublinear).fit(documents)
        self.vectors = [self.vectorizer.transform(d) for d in documents]

    def scores(self, document):
        return similarities(self.vectorizer.transform(document), self.vectors)
