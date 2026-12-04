"""FAQ retrieval and evaluation. Uses small inline fixtures, so it is fast."""
import numpy as np
import pandas as pd
import pytest
from sklearn.feature_extraction.text import TfidfVectorizer

from src import config
from src.data.models import FAQ
from src.evaluation.error_analysis import faq_errors
from src.evaluation.metrics import retrieval_metrics, score_queries
from src.evaluation.threshold_calibration import (
    DEFAULT_THRESHOLD, calibrate, choose_threshold, load_questions, sweep)
from src.nlp.embeddings import EmbeddingIndex, train_vectors
from src.nlp.preprocessing import Preprocessor, SpellCorrector, edit_distance
from src.nlp.retrieval import FAQEngine, build_engine
from src.nlp.tfidf_engine import Settings, TfidfIndex
from src.nlp.tfidf_scratch import ScratchTfidf, char_ngrams, cosine, raw_tokens, word_ngrams


def faq(number, question, keywords=(), answer="An answer.", status="sourced"):
    return FAQ(str(number), "General", question, answer, tuple(keywords), "", "", status)


FAQS = [
    faq(1, "How do I register for courses?", ("enrolment", "sign up for classes")),
    faq(2, "What happens if I miss a final exam?", answer="The exam is postponed with an excuse."),
    faq(3, "How is my GPA calculated?", ("grade point average",)),
    faq(4, "Can I change my academic advisor?",
        answer="[PLACEHOLDER - VERIFY] Ask the office.", status="placeholder"),
    faq(5, "How do I apply for graduation?"),
]


@pytest.fixture(scope="module")
def engine():
    return build_engine(FAQS, threshold=0.2)


@pytest.mark.parametrize("text, expected", [
    ("I got a D", ["got", "grade_d"]),
    ("What does an incomplete grade (I) mean?", ["incomplet", "grade", "grade_i", "mean"]),
    ("Can I get an I?", ["get", "grade_i"]),
    ("a B+ or a C-", ["grade_bplu", "grade_cminu"]),
    ("Can I register?", ["regist"]),
    ("what grade do I need", ["grade", "need"]),
])
def test_grades_are_kept_but_the_pronoun_is_not(text, expected):
    assert Preprocessor()(text) == expected


def test_negations_are_kept():
    assert "not" in Preprocessor()("I can't attend")
    assert "no" in Preprocessor()("there is no seat")


def test_variants_are_unified():
    process = Preprocessor()
    assert process("mid-term pre-requisite") == process("midterm prerequisite")
    assert process("grade point average") == process("CGPA")


def test_spelling_is_corrected_but_real_words_are_left_alone():
    corrector = SpellCorrector(["how do I register for courses", "I fight for graduation"])
    assert corrector("how do I regsiter for coruses") == "how do I register for courses"
    assert corrector("graduaton flight") == "graduation flight"
    assert edit_distance("abcd", "abdc") == 1


def test_scratch_tfidf_matches_scikit_learn():
    documents = [Preprocessor()(f.question) for f in FAQS]
    question = Preprocessor()("how can I register for a final exam")
    scratch = ScratchTfidf().fit(documents)
    ours = [cosine(scratch.transform(question), scratch.transform(d)) for d in documents]
    library = TfidfVectorizer(analyzer=lambda tokens: tokens)
    theirs = (library.fit_transform(documents) @ library.transform([question]).T).toarray().ravel()
    assert np.allclose(ours, theirs)


@pytest.mark.parametrize("ours, options", [
    (raw_tokens, dict(lowercase=False, token_pattern=r"\S+")),
    (char_ngrams(3, 5), dict(analyzer="char_wb", ngram_range=(3, 5))),
    (char_ngrams(2, 5), dict(analyzer="char_wb", ngram_range=(2, 5))),
    (word_ngrams(2), dict(ngram_range=(1, 2), token_pattern=r"\b\w+\b")),
])
@pytest.mark.parametrize("sublinear", [False, True])
def test_every_analyser_matches_scikit_learn(ours, options, sublinear):
    documents = [f.question for f in FAQS] + ["I got a D  in an exam exam exam", "a"]
    question = "Can I register for the final exam a an"
    scratch = ScratchTfidf(ours, sublinear).fit(documents)
    library = TfidfVectorizer(sublinear_tf=sublinear, **options)
    matrix = library.fit_transform(documents)
    assert list(scratch.idf) == sorted(library.vocabulary_)
    mine = scratch.matrix([scratch.transform(d) for d in documents])
    assert np.allclose(mine.toarray(), matrix.toarray())
    expected = (matrix @ library.transform([question]).T).toarray().ravel()
    got = [cosine(scratch.transform(question), scratch.transform(d)) for d in documents]
    assert np.allclose(got, expected)


def test_search_is_sorted_and_only_positive(engine):
    matches = engine.search("how do I register for classes", k=3)
    assert matches[0].faq.id == "1"
    assert [m.score for m in matches] == sorted((m.score for m in matches), reverse=True)
    assert all(0 < m.score <= 1 for m in matches)
    assert engine.search("") == [] and engine.search("   ") == []
    assert engine.search("zzzz qqqq") == []


@pytest.mark.parametrize("question", ["zzzz qqqq", "???", "is it the", "12 مرحبا"])
def test_a_question_with_nothing_known_scores_zero(engine, question):
    for variant in ("baseline", "improved"):
        scores = build_engine(FAQS, variant, threshold=0.2).index.scores(question)
        assert scores.dtype == float and len(scores) == len(FAQS)
    assert not any(engine.accepts(m.score) for m in engine.search(question))


def test_accepts_uses_the_threshold(engine):
    assert engine.accepts(0.2) and not engine.accepts(0.19)
    assert not FAQEngine(FAQS, engine.index, threshold=0.0).accepts(0.0)


def test_typos_still_find_the_faq(engine):
    assert engine.search("how do I aply for gradution")[0].faq.id == "5"


def test_keywords_are_indexed(engine):
    assert engine.search("enrolment")[0].faq.id == "1"


def test_unknown_words_lower_the_score(engine):
    exam = engine.search("what happens if I miss a final exam")[0]
    flight = engine.search("what happens if I miss my flight")[0]
    unpenalised = TfidfIndex(FAQS, Settings(unknown_weight=0.0, answer_word_weight=0.0))
    assert flight.score < 0.5 * exam.score
    assert flight.score < unpenalised.scores("what happens if I miss my flight").max()
    assert engine.index.unknown_words("miss my flight") == ["flight"]


def test_words_found_in_answers_are_penalised_less():
    index = TfidfIndex(FAQS)
    assert index.coverage("miss exam excuse") > index.coverage("miss exam netflix")


def test_baseline_uses_raw_text():
    baseline = build_engine(FAQS, "baseline", threshold=0.2)
    assert baseline.search("How do I register for courses?")[0].score == pytest.approx(1.0)
    assert baseline.search("HOW DO REGISTER") == []


def test_build_engine_rejects_bad_input():
    with pytest.raises(ValueError):
        build_engine(FAQS, "magic")
    with pytest.raises(ValueError):
        build_engine([])


def test_default_threshold_without_validation_files(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "NLP_DIR", tmp_path)
    assert build_engine(FAQS).threshold == DEFAULT_THRESHOLD


def write_questions(folder):
    paraphrases = [("how do I register for courses", "1"), ("sign up for classes", "1"),
                   ("what if I miss the final exam", "2"), ("missing a final exam", "2"),
                   ("how is the GPA calculated", "3"), ("grade point average calculation", "3"),
                   ("change my advisor", "4"), ("switch academic advisor", "4"),
                   ("apply for graduation", "5"), ("how can I graduate", "5"),
                   ("unknown faq", "99")]
    pd.DataFrame(
        [{"test_id": i, "faq_id": f, "question": q, "author": "a", "split": "validation"}
         for i, (q, f) in enumerate(paraphrases)]
        + [{"test_id": "t", "faq_id": "1", "question": "TEST ROW", "author": "a", "split": "test"}]
    ).to_csv(folder / "p.csv", index=False)
    oos = ["tell me a joke", "weather today", "miss my flight", "cook pasta", "football score"]
    pd.DataFrame(
        [{"test_id": i, "question": q, "type": "unrelated", "split": "validation"}
         for i, q in enumerate(oos)]
        + [{"test_id": "t", "question": "TEST OOS", "type": "unrelated", "split": "test"}]
    ).to_csv(folder / "o.csv", index=False)
    return folder / "p.csv", folder / "o.csv"


def test_calibration_reads_validation_rows_only(tmp_path):
    paths = write_questions(tmp_path)
    questions = load_questions("validation", paths)
    assert len(questions) == 16
    assert not questions["question"].str.startswith("TEST").any()
    engine = FAQEngine(FAQS, TfidfIndex(FAQS))
    engine.threshold = calibrate(engine, paths)
    table = score_queries(engine, questions[questions["faq_id"] != "99"])
    metrics = retrieval_metrics(table, engine.threshold)
    assert metrics["correct_rejection"] >= 0.9
    assert metrics["top1"] >= 0.8


def test_threshold_choice_and_metrics():
    table = pd.DataFrame({
        "question": list("abcd"), "faq_id": ["1", "2", "", ""],
        "best_id": ["1", "3", "1", "2"], "best_score": [0.8, 0.5, 0.6, 0.1],
        "has_answer": [False, True, True, True],
        "top1": [True, False, False, False], "top3": [True, True, False, False]})
    threshold = choose_threshold(sweep(table))
    assert 0.6 < threshold <= 0.8
    metrics = retrieval_metrics(table, threshold)
    assert (metrics["answered_correctly"], metrics["real_answer"]) == (0.5, 0.0)
    assert (metrics["correct_rejection"], metrics["false_rejection"]) == (1.0, 0.5)
    assert retrieval_metrics(table, 0.0)["answered_wrong"] == 0.5
    assert list(faq_errors(table, 0.0)["error"]) == [
        "wrong answer", "accepted out-of-scope", "accepted out-of-scope"]


def test_word_vectors_on_a_tiny_corpus():
    corpus = [["exam", "test", "paper"], ["fee", "money", "pay"]] * 20
    vocabulary, vectors = train_vectors(corpus, dim=4, min_count=1)
    assert vectors[vocabulary["exam"]] @ vectors[vocabulary["test"]] > \
        vectors[vocabulary["exam"]] @ vectors[vocabulary["money"]]
    index = EmbeddingIndex([faq(1, "exam paper"), faq(2, "pay fee")], vocabulary, vectors,
                           tokenizer=str.split)
    assert index.scores("test").argmax() == 0
    assert not index.scores("unknown").any()
