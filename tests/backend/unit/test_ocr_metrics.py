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
