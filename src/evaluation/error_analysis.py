"""List and group the mistakes, so that weaknesses can be described honestly."""
import pandas as pd

from src.evaluation.metrics import is_accepted


def faq_errors(table, threshold, index=None):
    """Mistakes of a scored question table, with the words the index did not know."""
    answered = is_accepted(table["best_score"], threshold)
    valid = table["faq_id"] != ""
    kinds = pd.Series("", index=table.index)
    kinds[~valid & answered] = "accepted out-of-scope"
    kinds[valid & answered & ~table["top1"]] = "wrong answer"
    kinds[valid & ~answered & table["top1"]] = "rejected although ranked first"
    kinds[valid & ~answered & ~table["top1"]] = "rejected and ranked wrong"
    errors = table.assign(error=kinds)[kinds != ""].copy()
    if hasattr(index, "unknown_words"):
        errors["unknown_words"] = [" ".join(index.unknown_words(q)) for q in errors["question"]]
    return errors


def routing_errors(table):
    """Misrouted messages (columns text, action, predicted, score)."""
    return table[table["action"] != table["predicted"]].sort_values(["action", "predicted"])


def confusions(table, top=10):
    counts = routing_errors(table).groupby(["action", "predicted"]).size()
    return counts.reset_index(name="count").sort_values("count", ascending=False).head(top)
