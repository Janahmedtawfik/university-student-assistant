"""Evaluate FAQ retrieval and routing, and write the tables and figure to results/.

    python scripts/evaluate_nlp.py                    experiments on validation, then test
    python scripts/evaluate_nlp.py --validation-only  never reads a test row (use while tuning)
    python scripts/evaluate_nlp.py --seed             use the seed_*.csv files
    python scripts/evaluate_nlp.py --no-embeddings    skip training word vectors (faster)
"""
import argparse
import itertools
import json
import random
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from src import config
from src.data.models import FAQ
from src.evaluation.error_analysis import confusions, faq_errors, routing_errors
from src.evaluation.metrics import retrieval_metrics, routing_metrics, score_queries
from src.evaluation.threshold_calibration import (
    choose_routing_threshold, choose_threshold, for_faqs, load_questions, sweep)
from src.nlp.baseline import BaselineIndex
from src.nlp.embeddings import EmbeddingIndex, HybridIndex, train_word_vectors
from src.nlp.intent_classifier import (
    ACTION_INTENT, IntentModel, RouterSettings, cross_validated_predictions, load_messages)
from src.nlp.preprocessing import Preprocessor
from src.nlp.retrieval import FAQEngine
from src.nlp.tfidf_engine import Settings, TfidfIndex

PERCENT = ["top1", "top3", "correct_rejection", "false_rejection", "answered_correctly",
           "answered_wrong", "real_answer", "action_accuracy", "intent_accuracy",
           "unsupported_rejected", "supported_rejected", "selection", "typo_top1",
           "cv_action_accuracy", "cv_intent_accuracy"]


def data_files(use_seed):
    real = (config.DATA_DIR / "faq_dataset.csv", config.NLP_DIR / "faq_paraphrases.csv",
            config.NLP_DIR / "faq_oos.csv")
    if not use_seed and all(p.exists() for p in real):
        return "real", real[0], real[1:]
    return "seed", config.NLP_DIR / "seed_faq_50.csv", (
        config.NLP_DIR / "seed_paraphrases.csv", config.NLP_DIR / "seed_oos.csv")


def load_faqs(path):
    frame = pd.read_csv(path, dtype=str, encoding="utf-8-sig").fillna("")
    return [FAQ(r["id"], r["category"], r["question"], r["answer"],
                tuple(k.strip() for k in r.get("keywords", "").split(";") if k.strip()),
                r.get("source", ""), r.get("last_verified", ""), r["status"])
            for r in frame.to_dict("records")]


def add_typos(questions, seed=0):
    """Swap two neighbouring letters in the longest word of every valid question."""
    rng = random.Random(seed)
    changed = questions[questions["faq_id"] != ""].copy()
    texts = []
    for text in changed["question"]:
        words = text.split()
        i = max(range(len(words)), key=lambda n: len(words[n]))
        if len(words[i]) > 4:
            j = rng.randrange(1, len(words[i]) - 2)
            words[i] = words[i][:j] + words[i][j + 1] + words[i][j] + words[i][j + 2:]
        texts.append(" ".join(words))
    changed["question"] = texts
    return changed


def evaluate(faqs, index, validation):
    """Calibrate on validation; return (engine, scored table, metrics)."""
    engine = FAQEngine(faqs, index)
    table = score_queries(engine, validation)
    engine.threshold = choose_threshold(sweep(table))
    return engine, table, retrieval_metrics(table, engine.threshold)


def faq_configurations():
    plain = Preprocessor(variants=False, grades=False, stopwords=False, stemming=False)
    step = Settings(preprocessor=plain, ngrams=1, keywords=False, separate_docs=False,
                    char_weight=0.0, spelling=False, unknown_weight=0.0, answer_word_weight=0.0)
    configs = {"build 1: lowercase, no punctuation": step}
    for name, change in [
            ("build 2: + variants and grades", dict(preprocessor=Preprocessor(stopwords=False, stemming=False))),
            ("build 3: + stop words", dict(preprocessor=Preprocessor(stemming=False))),
            ("build 4: + stemming", dict(preprocessor=Preprocessor())),
            ("build 5: + bigrams", dict(ngrams=2)),
            ("build 6: + keywords", dict(keywords=True)),
            ("build 7: + character n-grams", dict(char_weight=0.3)),
            ("build 8: + spelling correction", dict(spelling=True)),
            ("build 9: + unknown-word penalty (equal)", dict(unknown_weight=1.0, answer_word_weight=1.0)),
            ("build 10: + lighter for answer words", dict(unknown_weight=2.0, answer_word_weight=0.25))]:
        step = replace(step, **change)
        configs[name] = step
    default = Settings()
    configs["default"] = default
    for field, values in [("ngrams", (1, 3)), ("keywords", (False,)), ("answers", (True,)),
                          ("separate_docs", (True,)), ("char_weight", (0.0, 0.15, 0.45, 0.6, 1.0)),
                          ("spelling", (False,)), ("unknown_weight", (0.0, 0.5, 1.0, 4.0)),
                          ("answer_word_weight", (0.0, 0.5, 1.0, 2.0))]:
        for value in values:
            configs[f"default, {field}={value}"] = replace(default, **{field: value})
    configs["default, keep stop words"] = replace(default, preprocessor=Preprocessor(stopwords=False))
    configs["default, no stemming"] = replace(default, preprocessor=Preprocessor(stemming=False))
    configs["default, no grade letters"] = replace(default, preprocessor=Preprocessor(grades=False))
    for unknown, characters in itertools.product((0.5, 1.0, 2.0), (0.45, 0.6)):
        configs[f"grid: unknown={unknown}, char={characters}"] = replace(
            default, unknown_weight=unknown, char_weight=characters)
    return configs


def faq_experiments(faqs, validation):
    rows = []
    typos = add_typos(validation)
    indexes = {"baseline: raw text": BaselineIndex(faqs)}
    indexes.update({name: TfidfIndex(faqs, s) for name, s in faq_configurations().items()})
    for name, index in indexes.items():
        engine, _, metrics = evaluate(faqs, index, validation)
        metrics["selection"] = (metrics["top1"] + metrics["top3"] + metrics["answered_correctly"]) / 3
        metrics["typo_top1"] = score_queries(engine, typos)["top1"].mean()
        rows.append({"configuration": name, **metrics})
    return pd.DataFrame(rows)


def run_faq(args, out):
    source, faq_path, question_files = data_files(args.seed)
    faqs = load_faqs(faq_path)
    validation = for_faqs(load_questions("validation", question_files), faqs)
    print(f"FAQ data: {source} ({len(faqs)} FAQs, {len(validation)} validation questions)")

    experiments = faq_experiments(faqs, validation)
    experiments.to_csv(out / "faq_experiments_validation.csv", index=False)
    show(experiments[["configuration", "threshold", "top1", "top3", "answered_correctly",
                      "answered_wrong", "false_rejection", "correct_rejection",
                      "selection", "typo_top1"]])

    indexes = {"baseline": BaselineIndex(faqs), "improved": TfidfIndex(faqs)}
    if not args.no_embeddings:
        print("\nTraining word vectors on WordNet ...")
        vocabulary, vectors = train_word_vectors(faqs)
        embedding = EmbeddingIndex(faqs, vocabulary, vectors)
        indexes["word vectors"] = embedding
        for weight in (0.2, 0.4):
            indexes[f"hybrid, vectors {weight}"] = HybridIndex(indexes["improved"], embedding, weight)
        neighbours = {w: [n for n, _ in embedding.neighbours(w)]
                      for w in ("exam", "course", "register", "fee", "grade", "advisor")}
        (out / "word_neighbours.json").write_text(json.dumps(neighbours, indent=2), encoding="utf-8")

    test = None
    if not args.validation_only:
        test = for_faqs(load_questions("test", question_files), faqs)
    # Paraphrases written by classmates, if they have been collected (collect_course_data.py).
    classmates = None
    collected = config.NLP_DIR / "faq_classmates.csv"
    if test is not None and source == "real" and collected.exists():
        classmates = for_faqs(load_questions("classmates", (collected, question_files[1])), faqs)
        print(f"Classmate paraphrases: {len(classmates)}")
    rows, thresholds = [], {}
    for name, index in indexes.items():
        engine, table, metrics = evaluate(faqs, index, validation)
        thresholds[name] = engine.threshold
        rows.append({"model": name, "split": "validation", **metrics})
        if test is not None:
            rows.append({"model": name, "split": "test",
                         **retrieval_metrics(score_queries(engine, test), engine.threshold)})
        if classmates is not None and len(classmates):
            rows.append({"model": name, "split": "classmates",
                         **retrieval_metrics(score_queries(engine, classmates), engine.threshold)})
        if name == "improved":
            sweep(table).to_csv(out / "faq_threshold_sweep_validation.csv", index=False)
            faq_errors(table, engine.threshold, index).to_csv(
                out / "faq_errors_validation.csv", index=False)
    comparison = pd.DataFrame(rows)
    comparison.insert(0, "data", source)
    comparison.to_csv(out / "faq_comparison.csv", index=False)
    print()
    show(comparison)
    plot(comparison, out / "faq_comparison.png")
    return thresholds


def routing_table(model, rows):
    predictions = [model.best(t) for t in rows["text"]]
    return rows.assign(predicted=[a for a, _ in predictions], score=[s for _, s in predictions])


def reject(table, threshold):
    keep = (table["score"] > 0) & (table["score"] >= threshold - 1e-12)
    return table.assign(predicted=table["predicted"].where(keep, "unsupported"))


def router_configurations():
    default = RouterSettings()
    configs = {"default": default}
    for field, values in [("neighbour_weight", (0.0, 0.25, 0.75, 1.0)), ("neighbours", (1, 5)),
                          ("char_range", (None, (3, 5))), ("word_ngrams", (1,)),
                          ("regularisation", (1.0, 30.0)), ("spelling", (False,))]:
        for value in values:
            configs[f"default, {field}={value}"] = replace(default, **{field: value})
    return configs


def run_intent(args, out, thresholds):
    train_path, test_path = config.NLP_DIR / "intent_train.csv", config.NLP_DIR / "intent_test.csv"
    train = load_messages(train_path)
    validation = load_messages(test_path, "validation") if test_path.exists() else None
    print(f"\nIntent data: {len(train)} training messages, "
          + (f"{len(validation)} validation messages" if validation is not None
             else "intent_test.csv missing: cross-validation on training data only"))
    rows = []
    for name, settings in router_configurations().items():
        actions, predicted, scores = cross_validated_predictions(
            train["text"], train["action"], settings)
        threshold = choose_routing_threshold(actions, predicted, scores)
        cross = routing_metrics(reject(pd.DataFrame(
            {"action": actions, "predicted": predicted, "score": scores}), threshold), ACTION_INTENT)
        row = {"configuration": name, "cv_threshold": threshold,
               "cv_action_accuracy": cross["action_accuracy"],
               "cv_intent_accuracy": cross["intent_accuracy"]}
        if validation is not None:
            model = IntentModel(list(train["text"]), list(train["action"]), settings)
            table = routing_table(model, validation)
            threshold = choose_routing_threshold(table["action"], table["predicted"], table["score"])
            row.update(threshold=threshold,
                       **routing_metrics(reject(table, threshold), ACTION_INTENT))
        rows.append(row)
    experiments = pd.DataFrame(rows)
    experiments.to_csv(out / "intent_experiments.csv", index=False)
    show(experiments)

    model = IntentModel(list(train["text"]), list(train["action"]))
    if validation is None:
        thresholds["intent"] = float(experiments["cv_threshold"].iloc[0])
        return
    table = routing_table(model, validation)
    threshold = choose_routing_threshold(table["action"], table["predicted"], table["score"])
    thresholds["intent"] = threshold
    splits = {"validation": table}
    if not args.validation_only:
        splits["test"] = routing_table(model, load_messages(test_path, "test"))
    summary, per_intent = [], []
    for split, part in splits.items():
        part = reject(part, threshold)
        summary.append({"split": split, "threshold": threshold,
                        **routing_metrics(part, ACTION_INTENT)})
        for intent, group in part.groupby(part["action"].map(ACTION_INTENT)):
            metrics = routing_metrics(group, ACTION_INTENT)
            per_intent.append({"split": split, "intent": intent, "questions": len(group),
                               "action_accuracy": metrics["action_accuracy"],
                               "intent_accuracy": metrics["intent_accuracy"]})
        if split == "validation":
            routing_errors(part).to_csv(out / "intent_errors_validation.csv", index=False)
            confusions(part).to_csv(out / "intent_confusions_validation.csv", index=False)
    pd.DataFrame(summary).to_csv(out / "intent_metrics.csv", index=False)
    pd.DataFrame(per_intent).to_csv(out / "intent_per_intent.csv", index=False)
    print()
    show(pd.DataFrame(summary))
    show(pd.DataFrame(per_intent))


def show(table):
    shown = table.copy()
    for column in shown.columns:
        if column in PERCENT:
            shown[column] = shown[column].map(lambda v: "" if pd.isna(v) else f"{100 * v:.1f}")
    print(shown.to_string(index=False))


def plot(comparison, path):
    metrics = ["top1", "top3", "answered_correctly", "correct_rejection", "false_rejection"]
    split = "test" if "test" in set(comparison["split"]) else "validation"
    part = comparison[(comparison["split"] == split)
                      & ~comparison["model"].str.startswith("hybrid")]
    values = 100 * part.set_index("model")[metrics].T
    ax = values.plot.bar(figsize=(10, 4.5), rot=0, color=["#2a78d6", "#eb6834", "#1baf7a"])
    for bars in ax.containers:
        ax.bar_label(bars, fmt="%.0f", fontsize=8, padding=2)
    ax.set(ylabel="% of questions", ylim=(0, 115), title=f"FAQ retrieval, {split} split")
    ax.set_xticklabels([m.replace("_", "\n") for m in metrics])
    ax.legend(frameon=False, ncols=3, loc="upper center")
    ax.figure.tight_layout()
    ax.figure.savefig(path, dpi=150)
    plt.close(ax.figure)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validation-only", action="store_true")
    parser.add_argument("--seed", action="store_true")
    parser.add_argument("--no-embeddings", action="store_true")
    parser.add_argument("--out", type=Path, default=config.RESULTS_DIR)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    pd.set_option("display.width", 250)
    thresholds = run_faq(args, args.out)
    run_intent(args, args.out, thresholds)
    (args.out / "thresholds.json").write_text(json.dumps(thresholds, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
