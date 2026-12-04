"""Metrics for FAQ retrieval and for routing.

An "answered" question has a best score > 0 and >= the threshold.
  top1 / top3          valid questions whose correct FAQ is ranked 1st / in the top 3
                       (threshold ignored)
  correct_rejection    out-of-scope questions that were rejected
  false_rejection      valid questions that were rejected
  answered_correctly   valid questions answered with the correct FAQ
  answered_wrong       valid questions answered with a wrong FAQ
  real_answer          answered correctly and that FAQ is not a placeholder
"""
import pandas as pd

TOLERANCE = 1e-12


def is_accepted(score, threshold):
    return (score > 0) & (score >= threshold - TOLERANCE)


def score_queries(engine, questions):
    """One row per question. `questions` has columns question, faq_id ("" = out of scope)."""
    rows = []
    for item in questions.to_dict("records"):
        found = engine.search(item["question"], k=3)
        ids = [m.faq.id for m in found]
        best = found[0] if found else None
        rows.append({
            **item,
            "best_id": best.faq.id if best else "",
            "best_question": best.faq.question if best else "",
            "best_score": best.score if best else 0.0,
            "has_answer": bool(best) and best.faq.status != "placeholder",
            "top1": ids[:1] == [item["faq_id"]],
            "top3": item["faq_id"] in ids,
        })
    return pd.DataFrame(rows)


def retrieval_metrics(table, threshold):
    valid = table["faq_id"] != ""
    answered = is_accepted(table["best_score"], threshold)
    correct = answered & table["top1"]
    return {
        "questions": int(valid.sum()),
        "out_of_scope": int((~valid).sum()),
        "threshold": float(threshold),
        "top1": table.loc[valid, "top1"].mean(),
        "top3": table.loc[valid, "top3"].mean(),
        "correct_rejection": (~answered)[~valid].mean(),
        "false_rejection": (~answered)[valid].mean(),
        "answered_correctly": correct[valid].mean(),
        "answered_wrong": (answered & ~correct)[valid].mean(),
        "real_answer": (correct & table["has_answer"])[valid].mean(),
    }


def routing_metrics(table, action_intent):
    """`table` has columns action (expected) and predicted."""
    expected = table["action"].map(action_intent)
    predicted = table["predicted"].map(action_intent)
    unsupported = table["action"] == "unsupported"
    rejected = table["predicted"] == "unsupported"
    return {
        "questions": len(table),
        "action_accuracy": (table["action"] == table["predicted"]).mean(),
        "intent_accuracy": (expected == predicted).mean(),
        "unsupported_rejected": rejected[unsupported].mean(),
        "supported_rejected": rejected[~unsupported].mean(),
    }
