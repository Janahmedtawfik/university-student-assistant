"""Intent routing."""
import pandas as pd
import pytest

from src import config
from src.evaluation.metrics import routing_metrics
from src.evaluation.threshold_calibration import choose_routing_threshold
from src.nlp.intent_classifier import (
    ACTION_INTENT, IntentClassifier, IntentModel, normalise_message)


@pytest.fixture(scope="module")
def classifier():
    return IntentClassifier.train(threshold=0.15)


def test_training_file_covers_every_action():
    data = pd.read_csv(config.NLP_DIR / "intent_train.csv")
    counts = data["action"].value_counts()
    assert set(counts.index) == set(ACTION_INTENT)
    assert counts.min() >= 15
    assert not data["text"].str.lower().duplicated().any()


def test_action_to_intent_map():
    assert len(ACTION_INTENT) == 35
    assert ACTION_INTENT["current_gpa"] == "personal_info"
    assert ACTION_INTENT["what_if"] == "gpa_calculation"
    assert ACTION_INTENT["deadline_priority"] == "deadline_query"


def test_values_become_placeholders():
    assert normalise_message("What about CS301 in Fall 2024?") == \
        "what about coursecode in fall yearvalue"
    assert normalise_message("reach 3.5") == "reach numvalue"
    assert normalise_message("if I get an A") == "if i get an grade_a"


@pytest.mark.parametrize("text, action", [
    ("What is my GPA?", "current_gpa"),
    ("How is GPA calculated?", "general_faq"),
    ("what's due tomorrow", "deadlines_tomorrow"),
    ("prerequisites of CS999", "course_prerequisites"),
    ("how many credit hours do I have left", "credits_remaining"),
    ("wich courses am I taking now", "current_courses"),
    ("how can I improve my GPA", "improve_gpa"),
    ("tell me a joke please", "unsupported"),
])
def test_routing(classifier, text, action):
    result = classifier.predict(text)
    assert result.action == action
    assert result.intent == ACTION_INTENT[action]


def test_result_is_ranked(classifier):
    result = classifier.predict("show my deadlines")
    scores = [score for _, score in result.ranked]
    assert scores == sorted(scores, reverse=True)
    assert len(result.ranked) == 35 and result.score == scores[0]
    assert all(0 <= s <= 1 for s in scores)


@pytest.mark.parametrize("text", ["", "???", "qqqq zzzz xxxx"])
def test_nonsense_is_unsupported(classifier, text):
    assert classifier.predict(text).action == "unsupported"


def test_below_threshold_is_unsupported(classifier):
    strict = IntentClassifier(classifier.model, threshold=1.01)
    result = strict.predict("What is my GPA?")
    assert (result.action, result.intent) == ("unsupported", "unsupported")
    assert result.ranked[0][0] == "current_gpa"


def test_default_threshold_is_calibrated(tmp_path, monkeypatch):
    rows = pd.read_csv(config.NLP_DIR / "intent_train.csv")
    rows = rows[rows["action"].isin(["current_gpa", "unsupported", "deadlines_today"])]
    rows.to_csv(tmp_path / "intent_train.csv", index=False)
    monkeypatch.setattr(config, "NLP_DIR", tmp_path)  # no intent_test.csv: cross-validation
    trained = IntentClassifier.train(tmp_path / "intent_train.csv")
    assert 0 <= trained.threshold < 1


def test_unknown_action_is_rejected():
    with pytest.raises(ValueError):
        IntentModel(["a b", "c d"], ["current_gpa", "made_up"])


def test_routing_threshold_and_metrics():
    threshold = choose_routing_threshold(
        ["current_gpa", "unsupported"], ["current_gpa", "what_if"], [0.8, 0.2])
    assert 0.2 < threshold <= 0.8
    table = pd.DataFrame({"action": ["current_gpa", "profile", "unsupported"],
                          "predicted": ["current_gpa", "current_gpa", "unsupported"]})
    metrics = routing_metrics(table, ACTION_INTENT)
    assert metrics["action_accuracy"] == pytest.approx(2 / 3)
    assert metrics["intent_accuracy"] == 1.0
    assert (metrics["unsupported_rejected"], metrics["supported_rejected"]) == (1.0, 0.0)
