"""Sheets for the two things only people can provide.

    python scripts/collect_course_data.py make
        writes collection/department_review.csv    50 sourced FAQs for the department to confirm
               collection/classmate_sheet_1..5.csv  10 questions each for one classmate

    python scripts/collect_course_data.py add collection/filled/*.csv
        reads filled classmate sheets (name each file with a code such as c01.csv, not a
        name) and writes data/nlp/faq_classmates.csv. evaluate_nlp.py then reports
        baseline and improved results on those questions.
"""
import argparse
import glob
import sys
from itertools import zip_longest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from src import config

COLLECTION = config.DATA_DIR.parent / "collection"
ANSWERS = ["paraphrase_1", "paraphrase_2", "paraphrase_3"]
OUTPUT = ["test_id", "faq_id", "question", "author", "split"]


def read(path):
    return pd.read_csv(path, dtype=str, encoding="utf-8-sig").fillna("")


def choose_faqs(faqs, count=50):
    """Sourced FAQs, taking one category after another so that all are covered."""
    sourced = faqs[faqs["status"] == "sourced"]
    groups = [group.to_dict("records") for _, group in sourced.groupby("category")]
    mixed = [row for round_ in zip_longest(*groups) for row in round_ if row]
    return pd.DataFrame(mixed[:count], columns=faqs.columns)


def make(faqs, out, sheets=5, per_sheet=10):
    """Write the sheets. Existing files are kept, so filled-in work is never lost."""
    chosen = choose_faqs(faqs, sheets * per_sheet)
    review = chosen[["id", "category", "question", "answer", "source"]].assign(
        confirmed_yes_no="", correction="")
    files = {"department_review.csv": review}
    for number in range(sheets):
        part = chosen.iloc[number::sheets]
        files[f"classmate_sheet_{number + 1}.csv"] = pd.DataFrame(
            {"faq_id": part["id"], "question": part["question"], **{a: "" for a in ANSWERS}})
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for name, frame in files.items():
        if not (out / name).exists():
            frame.to_csv(out / name, index=False, encoding="utf-8-sig")
            written.append(name)
    return written


def paraphrases(paths, faqs):
    """Rows for evaluation. Blank cells, copies of the question and repeats are skipped."""
    questions = dict(zip(faqs["id"], faqs["question"]))
    rows, seen = [], set()
    for path in map(Path, paths):
        sheet = read(path)
        missing = {"faq_id", *ANSWERS} - set(sheet.columns)
        if missing:
            raise ValueError(f"{path.name}: missing columns {sorted(missing)}")
        for record in sheet.to_dict("records"):
            number = record["faq_id"].strip()
            if number not in questions:
                raise ValueError(f"{path.name}: there is no FAQ {number!r}")
            for column in ANSWERS:
                text = " ".join(record[column].split())
                key = (number, text.lower())
                if text and key not in seen and text.lower() != questions[number].lower():
                    seen.add(key)
                    rows.append([f"C{len(rows) + 1:03d}", number, text, path.stem, "classmates"])
    return pd.DataFrame(rows, columns=OUTPUT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("make")
    commands.add_parser("add").add_argument("files", nargs="+")
    args = parser.parse_args()
    faqs = read(config.DATA_DIR / "faq_dataset.csv")
    if args.command == "make":
        written = make(faqs, COLLECTION)
        print("Written to collection/:", ", ".join(written) if written else "nothing new")
        return
    # PowerShell does not expand *.csv itself.
    paths = [p for pattern in args.files for p in (sorted(glob.glob(pattern)) or [pattern])]
    rows = paraphrases(paths, faqs)
    if rows.empty:
        sys.exit("No paraphrases found. Fill in the paraphrase columns first.")
    rows.to_csv(config.NLP_DIR / "faq_classmates.csv", index=False, encoding="utf-8")
    print(f"{len(rows)} paraphrases from {rows['author'].nunique()} sheets written to "
          "data/nlp/faq_classmates.csv. Now run: python scripts/evaluate_nlp.py")


if __name__ == "__main__":
    main()
