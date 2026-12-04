"""Sheets for classmates and the department."""
import pandas as pd
import pytest

from scripts.collect_course_data import ANSWERS, make, paraphrases, read
from src import config

FAQS = read(config.DATA_DIR / "faq_dataset.csv")


def test_sheets_cover_fifty_sourced_faqs_and_never_overwrite(tmp_path):
    assert len(make(FAQS, tmp_path)) == 6
    review = read(tmp_path / "department_review.csv")
    sheets = pd.concat(read(tmp_path / f"classmate_sheet_{n}.csv") for n in range(1, 6))
    assert len(review) == 50 and sorted(sheets["faq_id"]) == sorted(review["id"])
    assert set(FAQS.set_index("id").loc[review["id"], "status"]) == {"sourced"}
    assert make(FAQS, tmp_path) == []


def test_only_real_paraphrases_are_collected(tmp_path):
    first = FAQS.iloc[0]
    sheet = pd.DataFrame([{"faq_id": first["id"], "question": first["question"],
                           ANSWERS[0]: "how  do i sign up", ANSWERS[1]: first["question"],
                           ANSWERS[2]: "How do I sign up"}])
    sheet.to_csv(tmp_path / "c01.csv", index=False)
    rows = paraphrases([tmp_path / "c01.csv"], FAQS)
    assert rows.values.tolist() == [["C001", first["id"], "how do i sign up", "c01", "classmates"]]
    sheet.assign(faq_id="9999").to_csv(tmp_path / "c02.csv", index=False)
    with pytest.raises(ValueError):
        paraphrases([tmp_path / "c02.csv"], FAQS)
