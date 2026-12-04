"""Stretch goal: retrieval with averaged word vectors that we train ourselves.

Training corpus: the definitions and example sentences of WordNet, a free English
dictionary distributed with NLTK (general English), plus the FAQ questions.

Method (count-based word embeddings, no pretrained vectors):
  1. count how often words appear near each other (co-occurrence matrix)
  2. reweight the counts with PPMI, which highlights surprising pairs
  3. compress the matrix to 100 dimensions with truncated SVD
A question vector is the average of its word vectors.
"""
from collections import Counter

import numpy as np
from nltk.corpus import wordnet
from scipy import sparse
from sklearn.decomposition import TruncatedSVD

from src.nlp.preprocessing import Preprocessor

# No stemming here: the vectors are learned for real words.
TOKENIZER = Preprocessor(stemming=False)


def wordnet_texts():
    """Yield one text per dictionary definition (with its words) and per example."""
    for synset in wordnet.all_synsets():
        words = " ".join(name.replace("_", " ") for name in synset.lemma_names())
        yield f"{words} {synset.definition()}"
        yield from synset.examples()


def train_vectors(sentences, dim=100, window=5, min_count=5, seed=0):
    """Return (vocabulary {word: row}, matrix of unit-length word vectors)."""
    counts = Counter(word for sentence in sentences for word in sentence)
    kept = sorted(word for word, count in counts.items() if count >= min_count)
    vocabulary = {word: i for i, word in enumerate(kept)}
    if len(vocabulary) < 2:
        raise ValueError("corpus too small to train word vectors")

    rows, columns = [], []
    for sentence in sentences:
        ids = [vocabulary[w] for w in sentence if w in vocabulary]
        for i, centre in enumerate(ids):
            for context in ids[i + 1:i + 1 + window]:
                rows += (centre, context)
                columns += (context, centre)
    size = len(vocabulary)
    matrix = sparse.coo_matrix((np.ones(len(rows)), (rows, columns)), shape=(size, size)).tocsr()
    matrix.sum_duplicates()

    # PPMI = max(0, log(P(word, context) / (P(word) * P(context))))
    word_totals = np.asarray(matrix.sum(axis=1)).ravel()
    context_probability = word_totals ** 0.75  # smoothing: rare contexts count less
    context_probability /= context_probability.sum()
    pairs = matrix.tocoo()
    pmi = np.log(pairs.data / (word_totals[pairs.row] * context_probability[pairs.col]))
    ppmi = sparse.csr_matrix((np.maximum(pmi, 0), (pairs.row, pairs.col)), shape=matrix.shape)

    svd = TruncatedSVD(n_components=min(dim, size - 1), random_state=seed)
    vectors = svd.fit_transform(ppmi) / np.sqrt(np.maximum(svd.singular_values_, 1e-12))
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vocabulary, vectors / np.maximum(norms, 1e-12)


def train_word_vectors(faqs):
    sentences = [TOKENIZER(text) for text in wordnet_texts()]
    sentences += [TOKENIZER(f.question) for f in faqs]
    return train_vectors(sentences)


class EmbeddingIndex:
    def __init__(self, faqs, vocabulary, vectors, tokenizer=TOKENIZER):
        self.vocabulary, self.vectors, self.tokenizer = vocabulary, vectors, tokenizer
        self.matrix = np.array([self.embed(f.question) for f in faqs])

    def embed(self, text):
        """Average the vectors of known words; all zeros if no word is known."""
        ids = [self.vocabulary[w] for w in self.tokenizer(text) if w in self.vocabulary]
        if not ids:
            return np.zeros(self.vectors.shape[1])
        mean = self.vectors[ids].mean(axis=0)
        norm = np.linalg.norm(mean)
        return mean / norm if norm else mean

    def scores(self, question):
        return np.clip(self.matrix @ self.embed(question), 0.0, 1.0)

    def neighbours(self, word, k=6):
        if word not in self.vocabulary:
            return []
        similarity = self.vectors @ self.vectors[self.vocabulary[word]]
        words = list(self.vocabulary)
        best = np.argsort(-similarity)[1:k + 1]
        return [(words[i], float(similarity[i])) for i in best]


class HybridIndex:
    """Weighted mix of two indexes (here TF-IDF and word vectors)."""

    def __init__(self, first, second, second_weight):
        self.first, self.second, self.weight = first, second, second_weight

    def scores(self, question):
        return ((1 - self.weight) * self.first.scores(question)
                + self.weight * self.second.scores(question))
