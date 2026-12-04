"""Model A (baseline): raw question text + TF-IDF + cosine similarity."""
from src.nlp.tfidf_scratch import TfidfModel, raw_tokens


class BaselineIndex:
    def __init__(self, faqs):
        # Really raw: "Exam", "exam" and "exam?" are three different words.
        self.model = TfidfModel([f.question for f in faqs], raw_tokens)

    def scores(self, question):
        """Cosine similarity of the question with every FAQ question."""
        return self.model.scores(question)
