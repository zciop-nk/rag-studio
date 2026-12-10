import pytest

from rag_studio.runtime.ocr_metrics import evaluate


def test_ocr_error_rates_and_supplied_groups():
    report = evaluate(
        [
            {"id": "a", "group": "printed", "reference": "한글", "prediction": "한글"},
            {"id": "b", "group": "handwritten_child", "reference": "학교", "prediction": "학고"},
            {"id": "c", "group": "handwritten_adult", "reference": "수치", "prediction": ""},
        ]
    )
    assert report["printed"]["cer"] == 0
    assert report["handwritten_child"]["cer"] == 0.5
    assert report["handwritten_adult"]["cer"] == 1
    assert report["all"]["cer"] == 0.5
    assert report["all"]["empty_predictions"] == 1


def test_ocr_cer_not_clipped_and_nfc():
    assert evaluate([{"id": "a", "group": "mixed", "reference": "가", "prediction": "가나다라"}])["all"]["cer"] == 3
    assert evaluate([{"id": "b", "group": "mixed", "reference": "가", "prediction": "\u1100\u1161"}])["all"]["cer"] == 0
    with pytest.raises(ValueError):
        evaluate([{"id": "a", "group": "guessed_age", "reference": "a", "prediction": "a"}])


def test_ocr_words_and_numeric_tokens():
    report = evaluate(
        [{"id": "a", "group": "printed", "reference": "합계 12,500원 3개", "prediction": "합계 12,050원 3개"}]
    )["all"]
    assert report["reference_words"] == 3 and report["wer"] == pytest.approx(1 / 3)
    assert report["reference_numbers"] == 2 and report["numeric_error_rate"] == 0.5
    no_numbers = evaluate([{"id": "a", "group": "printed", "reference": "한글", "prediction": "한글 42"}])["all"]
    assert no_numbers["numeric_error_rate"] is None and no_numbers["numeric_edits"] == 1
